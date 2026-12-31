"""✍️ 제목·글쓰기 모드 화면.

┌ 글감(왼쪽) ─┬ 글 작업 공간(가운데, 핵심) ─────────────┬ 글 파일·조사 참고(오른쪽) ┐
│ 조사 자료    │ 시작 화면: 고른 조사 자료 + [단계별로 쓰기]   │ 결과 파일 · 최종본 열기     │
│ 대화 기록    │ 작업 화면: 단계 표시 · 대화 · 다음 행동 · 입력 │ 이 글의 조사 자료 (읽기 전용) │
└────────────┴──────────────────────────────────┴──────────────────────┘
조사는 하지 않는다. 오래된 자료는 [재조사 요청] 으로 조사 모드 대기열에 넘긴다.
대화별 화면(ChatSession.page)은 메인 창이 workspace.pages 에 넣고 바꿔 끼운다.
"""
from __future__ import annotations

import os
from pathlib import Path

from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QLineEdit, QListWidget,
                             QListWidgetItem, QMessageBox, QSplitter, QStackedWidget, QTextBrowser,
                             QVBoxLayout, QWidget)

from core.blog_output import FINAL_FILE, find_final, list_files, list_post_folders
from core.paths import OUTPUT_DIR, PROJECT_ROOT
from core.research_store import POST_DONE, STATUS_RERESEARCH, ResearchRecord, StoreError, sheet_name
from core.writing import research_path, stale_reason

from .input_bar import InputBar
from .research_view import record_html
from .widgets import Badge, Banner, Card, EmptyState, SegmentedControl, button, divider, text

FILTERS = [("새 자료", "new"), ("작성됨", "written"), ("재조사", "reresearch"), ("전체", "all")]
VOL_TONES = {"높음": "red", "중간": "amber", "낮음": "green"}
# 결과 파일을 사람이 읽기 쉬운 이름으로 보여 준다
FILE_LABELS = {
    "00-blog.md": "블로그·형식",
    "01-research.md": "① 조사",
    "02-titles.md": "② 제목 후보",
    "03-plan.md": "③ 목차",
    "02-plan.md": "목차 (예전 순서)",
    "03-titles.md": "제목 후보 (예전 순서)",
    "04-draft.md": "④ 본문 초안",
    "05-review.md": "⑤ 검토 결과",
    FINAL_FILE: "⭐ 최종본 (네이버 복사용)",
    "error-log.md": "⚠️ 오류 기록",
}


def open_path(parent: QWidget, path) -> None:
    try:
        os.startfile(str(path))  # Windows 기본 프로그램으로 열기
    except OSError as e:
        QMessageBox.warning(parent, "열기 실패", str(e))


def post_badge(rec: ResearchRecord) -> tuple[str, str]:
    if rec.status == STATUS_RERESEARCH:
        return "🔁 재조사 요청", "amber"
    post = rec.post_status or ("작성 중" if rec.post_folder else "")
    if post == POST_DONE:
        return "✅ 완성", "green"
    return ("✍️ " + post, "blue") if post else ("", "gray")


# ====================================================================== 왼쪽: 글감
class _RecordRow(QWidget):
    """조사 자료 목록 한 줄: 주제 + 글 상태 / 조사일 · 형식 · 변동성."""
    HEIGHT = 62

    def __init__(self, rec: ResearchRecord, width: int, parent=None):
        super().__init__(parent)
        label, tone = post_badge(rec)
        topic = text("", "h3")
        full = rec.topic or rec.core_keyword
        room = max(100, width - (92 if label else 8))
        topic.setText(topic.fontMetrics().elidedText(full, Qt.TextElideMode.ElideRight, room))
        self.setToolTip(f"{full}\n핵심 키워드: {rec.core_keyword}")
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(topic, 1)
        if label:
            top.addWidget(Badge(label, tone))
        meta = QHBoxLayout()
        meta.setSpacing(4)
        meta.addWidget(text((rec.researched_at or rec.as_of)[:10], "caption"))
        kind = rec.kind.split(" (")[0].strip()
        if kind:
            meta.addWidget(Badge(kind, "gray"))
        vol = rec.volatility.strip()
        if vol:
            stale = stale_reason(rec)
            meta.addWidget(Badge(("⚠️ " if stale else "") + f"변동 {vol}", "red" if stale else VOL_TONES.get(vol, "gray")))
        meta.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)
        lay.addLayout(top)
        lay.addLayout(meta)


class LibraryPanel(Card):
    record_selected = pyqtSignal(object)     # ResearchRecord | None
    record_activated = pyqtSignal(object)    # 더블클릭 = 단계별로 쓰기
    go_research = pyqtSignal()

    def __init__(self, store_provider, blog_provider, parent=None):
        super().__init__("글감", "", parent, margins=14)
        self._store = store_provider
        self._blog = blog_provider
        self._records: list[ResearchRecord] = []
        self._load_error = ""
        self.setMinimumWidth(290)

        self.tabs = SegmentedControl([("📚 조사 자료", "research"), ("💬 대화 기록", "chats")])
        self.tabs.changed.connect(self._on_tab)
        self.stack = QStackedWidget()

        # ---- 조사 자료 ----
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍  주제·키워드 검색")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self._fill_records())
        self.filter = SegmentedControl(FILTERS, compact=True)
        self.filter.changed.connect(lambda _k: self._fill_records())
        self.records = QListWidget()
        self.records.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.records.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.records.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.records.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.records.currentItemChanged.connect(lambda *_: self.record_selected.emit(self.selected_record()))
        self.records.itemDoubleClicked.connect(lambda _it: self.record_activated.emit(self.selected_record()))
        self.records_empty = EmptyState("📭", "조사 자료가 없어요", "")
        self.records_empty.add_button(button("🔎 조사하러 가기", "primary", slot=self.go_research.emit))
        self.records_empty.finish()
        self.records_stack = QStackedWidget()
        self.records_stack.addWidget(self.records_empty)
        self.records_stack.addWidget(self.records)
        self.list_note = text("", "caption")
        reload_btn = button("↻", "ghost", tip="엑셀 다시 읽기", slot=self.refresh_records)
        foot = QHBoxLayout()
        foot.addWidget(self.list_note, 1)
        foot.addWidget(reload_btn)
        research = QWidget()
        rl = QVBoxLayout(research)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)
        rl.addWidget(self.search)
        rl.addWidget(self.filter)
        rl.addWidget(self.records_stack, 1)
        rl.addLayout(foot)

        # ---- 대화 기록 (메인 창이 채운다) ----
        self.new_chat_btn = button("＋  새 자유 대화", tip="글과 상관없이 Claude 에게 물어봅니다. 실행 중인 작업이 있어도 시작할 수 있어요.")
        self.chat_list = QListWidget()
        self.chat_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chat_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.chat_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        chats = QWidget()
        cl = QVBoxLayout(chats)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(8)
        cl.addWidget(self.new_chat_btn)
        cl.addWidget(self.chat_list, 1)
        cl.addWidget(text("📝 글 · 💬 자유 대화 · ⏳ 실행 중 · 🔔 새 결과 — 오른쪽 클릭: 내보내기·삭제", "caption", wrap=True))

        self.stack.addWidget(research)
        self.stack.addWidget(chats)
        self.body.addWidget(self.tabs)
        self.body.addWidget(self.stack, 1)

        self._resize_timer = QTimer(self, singleShot=True, interval=150)
        self._resize_timer.timeout.connect(self._fill_records)
        self.records.viewport().installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:
        if obj is self.records.viewport() and event.type() == event.Type.Resize:
            self._resize_timer.start()  # 너비가 바뀌면 긴 주제를 다시 줄인다
        return super().eventFilter(obj, event)

    def _on_tab(self, key: str) -> None:
        self.stack.setCurrentIndex(0 if key == "research" else 1)

    def show_tab(self, key: str) -> None:
        self.tabs.set_current(key)
        self._on_tab(key)

    # ---- 조사 자료 ----
    def refresh_records(self) -> None:
        try:
            self._records, self._load_error = self._store().list_records(self._blog()), ""
        except StoreError as e:
            self._records, self._load_error = [], str(e)
        self._fill_records()

    def _visible(self, rec: ResearchRecord) -> bool:
        key = self.filter.current()
        if key == "new" and (rec.post_folder or rec.status == STATUS_RERESEARCH):
            return False
        if key == "written" and not rec.post_folder:
            return False
        if key == "reresearch" and rec.status != STATUS_RERESEARCH:
            return False
        q = "".join(self.search.text().split()).lower()
        if q:
            return q in "".join(f"{rec.topic}{rec.core_keyword}{rec.related_keywords}".split()).lower()
        return True

    def _fill_records(self) -> None:
        sel = self.selected_record()
        sel_id = sel.id if sel else ""
        shown = [r for r in reversed(self._records) if self._visible(r)]  # 최근 조사가 위로
        width = self.records.viewport().width() - 24
        self.records.blockSignals(True)
        self.records.clear()
        for rec in shown:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, rec.id)
            row = _RecordRow(rec, width)
            item.setSizeHint(QSize(0, _RecordRow.HEIGHT))  # 너비는 목록 너비를 따른다
            self.records.addItem(item)
            self.records.setItemWidget(item, row)
            if rec.id == sel_id:
                self.records.setCurrentItem(item)
        self.records.blockSignals(False)
        sheet = sheet_name(self._blog())
        if self._load_error:
            self.records_empty.set_text("엑셀을 읽지 못했어요", self._load_error)
        elif not self._records:
            self.records_empty.set_text("조사 자료가 없어요", f"'{sheet}' 시트가 비어 있어요. 🔎 조사·키워드 모드에서 먼저 조사하세요.")
        else:
            self.records_empty.set_text("조건에 맞는 자료가 없어요", "검색어를 지우거나 다른 필터를 골라 보세요.")
        self.records_stack.setCurrentWidget(self.records if shown else self.records_empty)
        self.list_note.setText(f"'{sheet}' 시트 · {len(shown)} / {len(self._records)}건" if self._records else "")
        if sel_id and not self.selected_record():
            self.record_selected.emit(None)

    def selected_record(self) -> ResearchRecord | None:
        item = self.records.currentItem()
        rid = item.data(Qt.ItemDataRole.UserRole) if item else ""
        return next((r for r in self._records if r.id == rid), None) if rid else None

    def find(self, record_id: str) -> ResearchRecord | None:
        return next((r for r in self._records if r.id == record_id), None)

    def select_record(self, record_id: str) -> bool:
        """조사 모드의 [이 자료로 글쓰기]: 필터를 '전체'로 풀고 그 자료를 고른다."""
        self.show_tab("research")
        if self.find(record_id) is None:
            self.refresh_records()
        self.search.clear()
        self.filter.set_current("all")
        self._fill_records()
        for i in range(self.records.count()):
            if self.records.item(i).data(Qt.ItemDataRole.UserRole) == record_id:
                self.records.setCurrentRow(i)
                self.records.scrollToItem(self.records.item(i))
                return True
        return False


# ====================================================================== 가운데: 시작 화면
class StartView(QWidget):
    """고른 조사 자료를 보여 주고 글쓰기를 시작한다. 고른 게 없으면 안내 화면."""
    start = pyqtSignal(object, bool)       # ResearchRecord, auto(끝까지)
    reresearch = pyqtSignal(object)
    back = pyqtSignal()
    go_research = pyqtSignal()
    new_chat = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rec: ResearchRecord | None = None
        self._can_start = True

        self.back_btn = button("← 작업 중인 글로 돌아가기", "ghost", slot=self.back.emit)
        self.back_btn.hide()
        back_row = QHBoxLayout()
        back_row.addWidget(self.back_btn)
        back_row.addStretch(1)

        self.empty = EmptyState("✍️", "어떤 글을 쓸까요?",
                                "왼쪽 [📚 조사 자료]에서 글감을 고르면 여기서 바로 시작할 수 있어요.\n"
                                "조사 자료가 없으면 🔎 조사·키워드 모드에서 먼저 주제를 조사하세요.")
        self.empty.add_button(button("🔎 조사하러 가기", slot=self.go_research.emit))
        self.empty.add_button(button("💬 자유 대화 시작", "ghost", slot=self.new_chat.emit))
        self.empty.finish()

        # ---- 자료가 있을 때 ----
        self.title = text("", "h1", wrap=True)
        self.meta = QHBoxLayout()
        self.meta.setSpacing(6)
        self.keywords = text("", "muted", wrap=True)
        self.notes = Banner("amber")
        self.limit = Banner("red")
        self.step_btn = button("✍️   단계별로 쓰기\n제목 후보 TOP 3을 보고 고른 뒤 → 목차 → 본문 → 검토", "choice",
                               slot=lambda: self.request_start(False))
        self.step_btn.setProperty("primary", "true")
        self.auto_btn = button("⏩   끝까지 자동으로\n추천 1위 제목으로 검토까지 한 번에 진행해요", "choice",
                               slot=lambda: self.request_start(True))
        for b in (self.step_btn, self.auto_btn):
            b.setMinimumHeight(70)
        choices = QHBoxLayout()
        choices.setSpacing(10)
        choices.addWidget(self.step_btn, 1)
        choices.addWidget(self.auto_btn, 1)
        self.reresearch_btn = button("🔁 재조사 요청", "ghost",
                                     tip="조사 모드 대기열에 다시 넣습니다 (여기서는 조사하지 않습니다)",
                                     slot=lambda: self._rec and self.reresearch.emit(self._rec))
        self.file_btn = button("📄 조사 파일 열기", "ghost", slot=self._open_research_file)
        ref_head = QHBoxLayout()
        ref_head.addWidget(text("조사 내용", "h3"))
        ref_head.addWidget(text("읽기 전용 · 글은 이 내용만 보고 씁니다", "caption"))
        ref_head.addStretch(1)
        ref_head.addWidget(self.reresearch_btn)
        ref_head.addWidget(self.file_btn)
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(True)
        self.detail.setMinimumHeight(220)

        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(10)
        cl.addWidget(self.title)
        cl.addLayout(self.meta)
        cl.addWidget(self.keywords)
        cl.addWidget(self.notes)
        cl.addSpacing(4)
        cl.addLayout(choices)
        cl.addWidget(self.limit)
        cl.addSpacing(6)
        cl.addWidget(divider())
        cl.addLayout(ref_head)
        cl.addWidget(self.detail, 1)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.empty)
        self.stack.addWidget(content)
        card = Card(margins=22)
        card.body.addLayout(back_row)
        card.body.addWidget(self.stack, 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(card)

    def set_back(self, title: str) -> None:
        self.back_btn.setText(f"← 작업 중인 글로 돌아가기 · {title}" if title else "")
        self.back_btn.setVisible(bool(title))

    def set_record(self, rec: ResearchRecord | None) -> None:
        self._rec = rec
        if not rec:
            self.stack.setCurrentWidget(self.empty)
            return
        self.stack.setCurrentIndex(1)
        stale = stale_reason(rec)
        self.title.setText(rec.topic or rec.core_keyword)
        while self.meta.count():
            w = self.meta.takeAt(0).widget()
            if w:
                w.deleteLater()
        kind = rec.kind.split(" (")[0].strip() or "형식 자동"
        self.meta.addWidget(Badge(kind, "gray"))
        self.meta.addWidget(Badge(f"조사 {(rec.researched_at or rec.as_of or '-')[:10]}", "gray"))
        vol = rec.volatility.strip()
        if vol:
            self.meta.addWidget(Badge(("⚠️ " if stale else "") + f"변동성 {vol}", "red" if stale else VOL_TONES.get(vol, "gray")))
        label, tone = post_badge(rec)
        if label:
            self.meta.addWidget(Badge(label, tone))
        self.meta.addStretch(1)
        kw = f"핵심 키워드  {rec.core_keyword or '-'}"
        if rec.related_keywords:
            kw += f"   ·   연관  {rec.related_keywords}"
        self.keywords.setText(kw)
        notes = []
        if stale:
            notes.append(f"⚠️ {stale}. 재조사를 권하지만 그대로 써도 됩니다.")
        if rec.status == STATUS_RERESEARCH:
            notes.append("🔁 재조사 요청 중인 자료예요. 조사 모드에서 끝나면 새 내용으로 바뀝니다.")
        if rec.post_folder:
            notes.append(f"이 자료로 쓴 글이 이미 있어요 ({rec.post_folder}). 새로 쓰면 새 글 폴더가 만들어집니다.")
        self.notes.show_text("\n".join(notes))
        self.detail.setHtml(record_html(rec, stale))
        self._update_buttons()

    def set_can_start(self, can: bool, note: str = "") -> None:
        """새 글은 다른 작업이 돌아가는 중에도 시작할 수 있다. 동시 실행 한도에 닿으면 막는다."""
        self._can_start = can
        self.limit.show_text(note)
        self._update_buttons()

    def _update_buttons(self) -> None:
        ok = self._rec is not None and self._can_start
        self.step_btn.setEnabled(ok)
        self.auto_btn.setEnabled(ok)

    def request_start(self, auto: bool) -> None:
        if self._rec and self._can_start:
            self.start.emit(self._rec, auto)

    def _open_research_file(self) -> None:
        if not self._rec:
            return
        path = research_path(self._rec) / "01-research.md"
        open_path(self, path if path.exists() else research_path(self._rec))


# ====================================================================== 가운데: 작업 화면
class Workspace(QWidget):
    """글(대화) 하나의 작업 화면: 머리글 · 대화별 화면(단계 표시+대화+진행) · 다음 행동 · 입력창."""
    followup = pyqtSignal(str, int)   # 보낼 말("다음"·"나머지는 알아서"), 고른 제목 번호(0 = 그대로)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.title = text("", "h2")
        self.state = text("", "caption")
        self.kind_badge = Badge("", "green")
        head = QHBoxLayout()
        head.setSpacing(8)
        tl = QVBoxLayout()
        tl.setSpacing(1)
        tl.addWidget(self.title)
        tl.addWidget(self.state)
        head.addWidget(self.kind_badge, 0, Qt.AlignmentFlag.AlignTop)
        head.addLayout(tl, 1)

        self.pages = QStackedWidget()

        # ---- 다음 행동 ----
        self.title_pick = SegmentedControl([("추천 1위", "0")] + [(f"{n}번", str(n)) for n in range(1, 6)], compact=True)
        self.title_pick.setToolTip("제목 후보가 나온 뒤 쓸 제목 번호. 이미 골랐으면 '추천 1위' 를 그대로 두세요.")
        self.next_btn = button("다음 단계  ▶", "primary", tip="다음 멈춤 지점까지 진행합니다 (제목 → 목차 → 본문 → 검토)",
                               slot=lambda: self._emit("다음"))
        self.rest_btn = button("끝까지  ⏩", tip="남은 단계를 묻지 않고 끝까지 진행합니다",
                               slot=lambda: self._emit("나머지는 알아서"))
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(text("제목", "h3"))
        row.addWidget(self.title_pick)
        row.addStretch(1)
        row.addWidget(self.rest_btn)
        row.addWidget(self.next_btn)
        self.followup_bar = QFrame()
        self.followup_bar.setObjectName("card")
        fl = QVBoxLayout(self.followup_bar)
        fl.setContentsMargins(14, 10, 14, 10)
        fl.setSpacing(4)
        fl.addLayout(row)
        fl.addWidget(text("고칠 점은 아래 입력창에 평소 말투로 적으면 그 단계부터 다시 해요. 예) 제목 더 짧게 · 도입부 줄여줘", "caption"))

        self.input = InputBar()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addLayout(head)
        lay.addWidget(self.pages, 1)
        lay.addWidget(self.followup_bar)
        lay.addWidget(self.input)

    def _emit(self, text_: str) -> None:
        self.followup.emit(text_, int(self.title_pick.current() or 0))

    def reset_title_pick(self) -> None:
        self.title_pick.set_current("0")

    def set_followup(self, visible: bool, enabled: bool) -> None:
        self.followup_bar.setVisible(visible)
        for w in (self.next_btn, self.rest_btn, self.title_pick):
            w.setEnabled(enabled)

    def set_header(self, title: str, state: str, kind: str) -> None:
        self.title.setText(title)
        self.state.setText(state)
        self.kind_badge.set(("📝 " if kind == "글" else "💬 ") + kind, "green" if kind == "글" else "blue")


# ====================================================================== 오른쪽: 글 파일·조사 참고
class SidePanel(Card):
    def __init__(self, parent=None):
        super().__init__("", "", parent, margins=14)
        self.setMinimumWidth(260)
        self.tabs = SegmentedControl([("📁 글 파일", "files"), ("📖 조사 참고", "ref")])
        self.tabs.changed.connect(lambda k: self.stack.setCurrentIndex(0 if k == "files" else 1))
        self.stack = QStackedWidget()

        # ---- 글 파일 ----
        self.folder_combo = QComboBox()
        self.folder_combo.setToolTip("output/ 의 글 폴더 (최근 순) · ✅ 최종본 있음 · ✍️ 작성 중")
        self.folder_combo.currentIndexChanged.connect(lambda _i: self._show_files())
        refresh = button("↻", "ghost", tip="목록 새로고침", slot=self.refresh_outputs)
        fr = QHBoxLayout()
        fr.addWidget(self.folder_combo, 1)
        fr.addWidget(refresh)
        self.files = QListWidget()
        self.files.setToolTip("두 번 누르면 파일을 엽니다")
        self.files.itemDoubleClicked.connect(lambda it: open_path(self, it.data(Qt.ItemDataRole.UserRole)))
        self.files_empty = EmptyState("📂", "아직 글 파일이 없어요", "글을 시작하면 단계마다 파일이 여기에 생겨요.")
        self.files_stack = QStackedWidget()
        self.files_stack.addWidget(self.files_empty)
        self.files_stack.addWidget(self.files)
        self.final_btn = button("⭐  최종본 열기", "primary", slot=self._open_final)
        self.final_btn.setMinimumHeight(38)
        folder_btn = button("폴더 열기", "ghost", slot=lambda: self.current_folder() and open_path(self, self.current_folder()))
        br = QHBoxLayout()
        br.addWidget(self.final_btn, 1)
        br.addWidget(folder_btn)
        files = QWidget()
        fl = QVBoxLayout(files)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(8)
        fl.addLayout(fr)
        fl.addWidget(self.files_stack, 1)
        fl.addLayout(br)
        fl.addWidget(text("발행은 직접 해요: 최종본의 [소제목 복사]·[본문 복사] → 네이버 에디터에 Ctrl+V", "caption", wrap=True))

        # ---- 조사 참고 ----
        self.ref = QTextBrowser()
        self.ref.setOpenExternalLinks(True)
        self.ref_empty = EmptyState("📖", "참고할 조사 자료가 없어요", "조사 자료로 시작한 글을 열면 그 자료가 여기에 보여요.")
        self.ref_stack = QStackedWidget()
        self.ref_stack.addWidget(self.ref_empty)
        self.ref_stack.addWidget(self.ref)

        self.stack.addWidget(files)
        self.stack.addWidget(self.ref_stack)
        self.body.addWidget(self.tabs)
        self.body.addWidget(self.stack, 1)
        self.refresh_outputs()

    # ---- 글 파일 ----
    def current_folder(self) -> Path | None:
        data = self.folder_combo.currentData()
        return Path(data) if data else None

    def refresh_outputs(self) -> None:
        current = self.current_folder()
        self.folder_combo.blockSignals(True)
        self.folder_combo.clear()
        for folder in list_post_folders():
            done = find_final(folder) is not None
            self.folder_combo.addItem(f"{'✅' if done else '✍️'}  {folder.name}", str(folder))
            if current and folder == current:
                self.folder_combo.setCurrentIndex(self.folder_combo.count() - 1)
        self.folder_combo.blockSignals(False)
        self._show_files()

    def select_folder(self, folder: Path | None) -> None:
        if not folder:
            return
        idx = self.folder_combo.findData(str(folder))
        if idx < 0:
            self.refresh_outputs()
            idx = self.folder_combo.findData(str(folder))
        if idx >= 0:
            self.folder_combo.setCurrentIndex(idx)
        self._show_files()

    def select_folder_of(self, file_path: str) -> None:
        """Claude 가 파일을 저장하면 그 글 폴더를 골라 새 파일이 바로 보이게 한다."""
        path = Path(file_path)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        try:
            rel = path.resolve().relative_to(OUTPUT_DIR.resolve())
        except ValueError:
            return
        if len(rel.parts) >= 2:
            self.refresh_outputs()
            self.select_folder(OUTPUT_DIR / rel.parts[0])

    def _show_files(self) -> None:
        self.files.clear()
        folder = self.current_folder()
        self.final_btn.setEnabled(bool(folder and folder.is_dir() and find_final(folder)))
        if folder and folder.is_dir():
            for f in list_files(folder):
                label = FILE_LABELS.get(FINAL_FILE if f.suffix == ".html" else f.name)
                item = QListWidgetItem(f"{label}\n{f.name}" if label else f.name)
                item.setData(Qt.ItemDataRole.UserRole, str(f))
                item.setToolTip(str(f))
                self.files.addItem(item)
        self.files_stack.setCurrentWidget(self.files if self.files.count() else self.files_empty)

    def _open_final(self) -> None:
        folder = self.current_folder()
        final = find_final(folder) if folder and folder.is_dir() else None
        if final:
            open_path(self, final)
        elif folder:
            QMessageBox.information(self, "최종본 없음", f"{folder.name} 에 아직 최종본이 없습니다.\n검토(5단계)를 통과하면 만들어집니다.")

    # ---- 조사 참고 ----
    def show_reference(self, rec: ResearchRecord | None, error: str = "") -> None:
        if rec:
            self.ref.setHtml(record_html(rec, stale_reason(rec)))
            self.ref_stack.setCurrentWidget(self.ref)
        elif error:
            self.ref.setHtml(f"<p>조사 자료를 읽지 못했습니다: {error}</p>")
            self.ref_stack.setCurrentWidget(self.ref)
        else:
            self.ref_stack.setCurrentWidget(self.ref_empty)


# ====================================================================== 전체
class WritingPage(QWidget):
    def __init__(self, store_provider, blog_provider, parent=None):
        super().__init__(parent)
        self.library = LibraryPanel(store_provider, blog_provider)
        self.start_view = StartView()
        self.workspace = Workspace()
        self.side = SidePanel()
        self.center = QStackedWidget()
        self.center.addWidget(self.start_view)
        self.center.addWidget(self.workspace)

        self.splitter = QSplitter()
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.library)
        self.splitter.addWidget(self.center)
        self.splitter.addWidget(self.side)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([320, 820, 300])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.addWidget(self.splitter)

        self.library.record_selected.connect(self._on_record_selected)
        self.library.record_activated.connect(lambda rec: rec and self.start_view.request_start(False))
        self.start_view.back.connect(self.show_workspace)

    def _on_record_selected(self, rec) -> None:
        self.start_view.set_record(rec)
        if rec:
            self.show_start()

    def show_start(self) -> None:
        self.center.setCurrentWidget(self.start_view)

    def show_workspace(self) -> None:
        self.center.setCurrentWidget(self.workspace)

    def in_workspace(self) -> bool:
        return self.center.currentWidget() is self.workspace
