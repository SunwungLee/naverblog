"""🔎 조사·키워드 모드 화면.

① 주제 추가(왼쪽): 입력하는 즉시 확인 목록이 만들어진다 (빈 줄·중복 정리, 이미 조사한 주제 표시).
② 조사 대기열(가운데, 핵심): 시작·일시정지·중지와 진행 상태. 아래에 고른 항목의 조사 결과.
글쓰기는 하지 않는다. 결과는 조사 엑셀(블로그별 시트)에만 쌓이고, 글쓰기 모드가 그것을 읽는다.
블로그·엑셀 선택은 창 맨 위 공통 헤더에서 한다.
"""
from __future__ import annotations

import os
from html import escape

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                             QHBoxLayout, QHeaderView, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                             QPlainTextEdit, QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem,
                             QTextBrowser, QToolButton, QVBoxLayout, QWidget)

from core.blogs import list_types
from core.paths import PROJECT_ROOT
from core.research_input import DUP_INPUT, DUP_QUEUE, DUP_SHEET, InputRow, mark_duplicates, parse_lines, read_topics_file
from core.research_queue import Q_DONE, Q_FAIL, Q_RUN, Q_SAVE_FAIL, Q_WAIT, QueueItem
from core.research_runner import MAX_RESEARCH_PARALLEL, ResearchController
from core.research_store import StoreError, normalize_topic, sheet_name

from .research_view import record_html
from .widgets import Badge, Banner, Card, EmptyState, button, divider, text

STATE_LABELS = {Q_WAIT: "⏸ 대기", Q_RUN: "⏳ 조사 중", Q_DONE: "✅ 완료", Q_FAIL: "❌ 실패", Q_SAVE_FAIL: "💾 저장 실패"}
STATE_COLORS = {Q_WAIT: "#8a8f98", Q_RUN: "#10a37f", Q_DONE: "#16a34a", Q_FAIL: "#dc2626", Q_SAVE_FAIL: "#d97706"}
DUP_LABELS = {"": ("새 주제", "#16a34a"), DUP_SHEET: ("이미 조사함 · 체크하면 재조사", "#d97706"),
              DUP_INPUT: ("입력 안에서 중복", "#8a8f98"), DUP_QUEUE: ("이미 대기열에 있음", "#8a8f98")}
P_CHECK, P_TOPIC, P_KIND, P_MEMO, P_DUP = range(5)
Q_STATE, Q_TOPIC, Q_BLOG, Q_KIND, Q_TRY, Q_NOW = range(6)
PREVIEW_DELAY_MS = 350
SUGGEST_COUNTS = (5, 10, 15, 20)


def blog_label(blog: str) -> str:
    return blog or "(블로그 없음)"


class SuggestDialog(QDialog):
    """소재 추천 결과에서 조사할 것을 고른다."""

    def __init__(self, topics: list[dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle("소재 추천")
        self.resize(600, 520)
        self.list = QListWidget()
        for t in topics:
            kind = str(t.get("format", "") or "").strip()
            reason = str(t.get("reason", "") or "").strip()
            label = str(t["topic"]).strip() + (f"   · {kind}" if kind else "")
            item = QListWidgetItem(label + (f"\n{reason}" if reason else ""))
            item.setData(Qt.ItemDataRole.UserRole, (str(t["topic"]).strip(), kind))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.list.addItem(item)
        self.list.itemChanged.connect(lambda _i: self._update())
        self.toggle_all = QCheckBox("전체 선택")
        self.toggle_all.setChecked(True)
        self.toggle_all.clicked.connect(self._set_all)
        buttons = QDialogButtonBox()
        self.ok = buttons.addButton("주제 목록에 넣기", QDialogButtonBox.ButtonRole.AcceptRole)
        self.ok.setObjectName("primary")
        buttons.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        lay.addWidget(text("조사할 주제를 고르세요", "h2"))
        lay.addWidget(text("체크한 주제가 왼쪽 주제 목록에 들어갑니다. 대기열에 넣기 전에 한 번 더 확인할 수 있어요.",
                           "caption", wrap=True))
        lay.addWidget(self.toggle_all)
        lay.addWidget(self.list, 1)
        lay.addWidget(buttons)
        self._update()

    def _set_all(self, on: bool) -> None:
        state = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)

    def _update(self) -> None:
        n = len(self.chosen())
        self.ok.setEnabled(n > 0)
        self.ok.setText(f"주제 목록에 넣기 ({n}개)" if n else "주제 목록에 넣기")

    def chosen(self) -> list[tuple[str, str]]:
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.CheckState.Checked]


class ResearchPage(QWidget):
    go_writing = pyqtSignal(str, str)   # 블로그, 조사 ID — 이 자료로 글쓰기 모드 열기

    def __init__(self, controller: ResearchController, store_provider, blog_provider, parallel: int = 1,
                 parent=None):
        super().__init__(parent)
        self.ctl = controller
        self._store = store_provider
        self._blog = blog_provider
        self._preview: list[InputRow] = []
        self._overrides: dict[str, dict] = {}       # 확인 목록에서 고친 체크·형식·메모 (주제별)
        self._records_cache: dict[str, list] = {}   # 블로그별 엑셀 행 (입력할 때마다 엑셀을 다시 읽지 않게)
        self._preview_timer = QTimer(self, singleShot=True, interval=PREVIEW_DELAY_MS)
        self._preview_timer.timeout.connect(self._make_preview)

        intro = QHBoxLayout()
        intro.setSpacing(10)
        it = QVBoxLayout()
        it.setSpacing(2)
        it.addWidget(text("글감 조사", "h1"))
        self.intro_note = text("", "muted", wrap=True)
        it.addWidget(self.intro_note)
        intro.addLayout(it, 1)
        steps = QHBoxLayout()
        steps.setSpacing(6)
        for i, label in enumerate(("① 주제 적기", "② 대기열에 추가", "③ 조사 시작", "✍️ 글쓰기 모드에서 쓰기")):
            if i:
                steps.addWidget(text("→", "caption"))
            steps.addWidget(Badge(label, "green" if i < 3 else "blue"))
        intro.addLayout(steps)

        body = QSplitter()
        body.setChildrenCollapsible(False)
        body.addWidget(self._build_input_card())
        right = QSplitter(Qt.Orientation.Vertical)
        right.setChildrenCollapsible(False)
        right.addWidget(self._build_queue_card())
        right.addWidget(self._build_detail_card())
        right.setSizes([440, 300])
        body.addWidget(right)
        body.setStretchFactor(0, 0)
        body.setStretchFactor(1, 1)
        body.setSizes([470, 830])

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 12)
        lay.setSpacing(14)
        lay.addLayout(intro)
        lay.addWidget(body, 1)

        self.parallel_combo.setCurrentIndex(max(0, min(parallel, MAX_RESEARCH_PARALLEL) - 1))
        self.ctl.set_parallel(self.parallel_combo.currentData())
        self.ctl.changed.connect(self.refresh_queue)
        self.ctl.item_updated.connect(self._update_item_row)
        self.ctl.saved.connect(self._on_saved)
        self.on_blog_changed()
        self.refresh_queue()

    # ================================================================ ① 주제 추가
    def _build_input_card(self) -> Card:
        card = Card("① 조사할 주제", "한 줄에 주제 하나. 적는 즉시 아래에서 확인할 수 있어요.")
        card.setMinimumWidth(400)

        self.suggest_btn = button("✨ 소재 추천받기", tip="고른 블로그에 맞는 소재 후보를 받아 골라 넣습니다 (Claude 실행 1회)")
        menu = QMenu(self.suggest_btn)
        for n in SUGGEST_COUNTS:
            menu.addAction(f"{n}개 추천받기", lambda n=n: self._suggest(n))
        self.suggest_btn.setMenu(menu)
        load_btn = button("📂 파일에서 불러오기", tip="txt · csv · xlsx — 첫 열 주제, 둘째 열 형식, 셋째 열 메모", slot=self._load_file)
        quick = QHBoxLayout()
        quick.setSpacing(6)
        quick.addWidget(self.suggest_btn)
        quick.addWidget(load_btn)
        quick.addStretch(1)

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("아기 통잠 시기\n이유식 시작 시기\n아기 칫솔 추천 | 리뷰형 | 2세용 위주로")
        self.input.setMinimumHeight(110)
        self.input.setMaximumHeight(200)
        self.input.textChanged.connect(lambda: self._preview_timer.start())
        types = " · ".join(list_types()) or "없음"
        fmt = text(f"형식·메모는 | 로 구분해 덧붙여요 (선택). 형식: {types} — 비우면 자동으로 정해요. "
                   "엑셀에서 복사한 열도 그대로 붙여넣을 수 있어요.", "caption", wrap=True)

        self.preview_summary = text("", "caption")
        ph = QHBoxLayout()
        ph.addWidget(text("확인", "h3"))
        ph.addStretch(1)
        ph.addWidget(self.preview_summary)

        self.preview = QTableWidget(0, 5)
        self.preview.setHorizontalHeaderLabels(["", "주제", "형식", "메모", "상태"])
        self.preview.verticalHeader().hide()
        self.preview.verticalHeader().setDefaultSectionSize(34)
        self.preview.setShowGrid(False)
        self.preview.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.preview.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                     | QAbstractItemView.EditTrigger.EditKeyPressed)
        h = self.preview.horizontalHeader()
        h.setSectionResizeMode(P_CHECK, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(P_TOPIC, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(P_KIND, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(P_MEMO, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(P_DUP, QHeaderView.ResizeMode.ResizeToContents)
        self.preview.setColumnWidth(P_MEMO, 110)
        self.preview.itemChanged.connect(self._on_preview_edited)
        self.preview.setToolTip("체크한 주제만 추가합니다. 메모는 두 번 눌러 고칠 수 있어요. 주제는 위 입력칸에서 고치세요.")
        self.preview_empty = EmptyState("📝", "주제를 적어 보세요", "적은 주제가 여기에 정리돼요. 이미 조사한 주제는 따로 표시해 드려요.")
        self.preview_stack = QStackedWidget()
        self.preview_stack.addWidget(self.preview_empty)
        self.preview_stack.addWidget(self.preview)

        self.autostart = QCheckBox("추가하면 바로 조사 시작")
        self.autostart.setChecked(True)
        self.add_btn = button("대기열에 추가", "primary", slot=self._add_to_queue)
        self.add_btn.setMinimumHeight(38)
        self.add_note = Banner("green")
        foot = QHBoxLayout()
        foot.addWidget(self.autostart)
        foot.addStretch(1)
        foot.addWidget(self.add_btn)

        b = card.body
        b.addLayout(quick)
        b.addWidget(self.input)
        b.addWidget(fmt)
        b.addWidget(divider())
        b.addLayout(ph)
        b.addWidget(self.preview_stack, 1)
        b.addWidget(self.add_note)
        b.addLayout(foot)
        self._update_add_btn()
        return card

    # ================================================================ ② 대기열
    def _build_queue_card(self) -> Card:
        card = Card("② 조사 대기열", "주제 하나에 몇 분 걸려요. 창을 닫아도 대기열은 남아 다음에 이어서 할 수 있어요.")
        self.badge_wait = Badge("", "gray")
        self.badge_run = Badge("", "green")
        self.badge_done = Badge("", "blue")
        self.badge_fail = Badge("", "red")
        for bd in (self.badge_wait, self.badge_run, self.badge_done, self.badge_fail):
            card.actions.addWidget(bd)

        self.start_btn = button("▶  조사 시작", "primary", slot=self.ctl.start)
        self.start_btn.setMinimumHeight(36)
        self.pause_btn = button("⏸ 일시정지", tip="조사 중인 주제는 끝까지 하고, 새 주제는 시작하지 않습니다", slot=self.ctl.pause)
        self.stop_btn = button("■ 중지", "danger", tip="조사 중인 것도 멈추고 '대기'로 돌립니다", slot=self.ctl.stop)
        self.parallel_combo = QComboBox()
        for n in range(1, MAX_RESEARCH_PARALLEL + 1):
            self.parallel_combo.addItem(f"한 번에 {n}개씩", n)
        self.parallel_combo.setToolTip("동시에 조사할 주제 수. 글쓰기 모드와 합쳐 앱 전체 3개까지입니다.")
        self.parallel_combo.currentIndexChanged.connect(lambda _: self.ctl.set_parallel(self.parallel_combo.currentData()))
        more = QToolButton()
        more.setObjectName("tool")
        more.setText("⋯  정리")
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        m = QMenu(more)
        self.retry_act = m.addAction("실패한 것 다시 하기", self.ctl.retry_failed)
        self.retry_act.setToolTip("❌ 실패: 처음부터 다시 조사 · 💾 저장 실패: 엑셀 저장만 다시")
        self.remove_act = m.addAction("고른 항목 빼기", self._remove_selected)
        m.addSeparator()
        self.clear_act = m.addAction("완료 항목 목록에서 지우기", self.ctl.clear_done)
        m.setToolTipsVisible(True)
        more.setMenu(m)
        ctl_row = QHBoxLayout()
        ctl_row.setSpacing(6)
        ctl_row.addWidget(self.start_btn)
        ctl_row.addWidget(self.pause_btn)
        ctl_row.addWidget(self.stop_btn)
        ctl_row.addStretch(1)
        ctl_row.addWidget(self.parallel_combo)
        ctl_row.addWidget(more)

        self.queue = QTableWidget(0, 6)
        self.queue.setHorizontalHeaderLabels(["상태", "주제", "블로그", "형식", "시도", "지금 하는 일"])
        self.queue.verticalHeader().hide()
        self.queue.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.queue.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.queue.setShowGrid(False)
        self.queue.verticalHeader().setDefaultSectionSize(34)
        qh = self.queue.horizontalHeader()
        for c in (Q_STATE, Q_BLOG, Q_KIND, Q_TRY):
            qh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        qh.setSectionResizeMode(Q_TOPIC, QHeaderView.ResizeMode.Interactive)
        qh.setSectionResizeMode(Q_NOW, QHeaderView.ResizeMode.Stretch)
        self.queue.setColumnWidth(Q_TOPIC, 220)
        self.queue.itemSelectionChanged.connect(self._show_detail)
        self.queue_empty = EmptyState("📭", "대기열이 비어 있어요",
                                      "왼쪽에 주제를 적고 [대기열에 추가]를 누르면 여기에 쌓이고 차례로 조사돼요.")
        self.queue_stack = QStackedWidget()
        self.queue_stack.addWidget(self.queue_empty)
        self.queue_stack.addWidget(self.queue)

        card.body.addLayout(ctl_row)
        card.body.addWidget(self.queue_stack, 1)
        return card

    def _build_detail_card(self) -> Card:
        card = Card("조사 결과")
        self.write_btn = button("✍️ 이 자료로 글쓰기", "primary", tip="글쓰기 모드로 가서 이 조사 자료를 고릅니다",
                                slot=self._go_writing)
        self.open_folder_btn = button("조사 폴더", "ghost", slot=self._open_item_folder)
        card.actions.addWidget(self.open_folder_btn)
        card.actions.addWidget(self.write_btn)
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(True)
        self.detail_empty = EmptyState("🔍", "대기열에서 항목을 고르세요", "조사가 끝난 항목은 엑셀에 저장된 내용이, 실패한 항목은 이유가 보여요.")
        self.detail_stack = QStackedWidget()
        self.detail_stack.addWidget(self.detail_empty)
        self.detail_stack.addWidget(self.detail)
        card.body.addWidget(self.detail_stack, 1)
        self.write_btn.setEnabled(False)
        self.open_folder_btn.setEnabled(False)
        return card

    # ================================================================ 블로그·엑셀 (공통 헤더에서 바뀜)
    def current_blog(self) -> str:
        return self._blog() or ""

    def on_blog_changed(self) -> None:
        self._records_cache.clear()
        self.set_workbook(self._store().location)
        if self.input.toPlainText().strip():
            self._make_preview()

    def set_workbook(self, path: str) -> None:
        self._records_cache.clear()
        sheet = sheet_name(self.current_blog())
        self.intro_note.setText(f"글은 쓰지 않고 자료만 모아요. 끝난 조사는 엑셀의 '{sheet}' 시트에 쌓이고, "
                                "✍️ 글쓰기 모드에서 골라 씁니다.")
        self.intro_note.setToolTip(path)

    def _records(self, blog: str) -> list:
        if blog not in self._records_cache:
            self._records_cache[blog] = self._store().list_records(blog)
        return self._records_cache[blog]

    def _on_saved(self, blog: str) -> None:
        self._records_cache.pop(blog, None)
        self._show_detail()

    # ================================================================ 입력
    def _append_lines(self, lines: str) -> None:
        cur = self.input.toPlainText().rstrip()
        self.input.setPlainText((cur + "\n" if cur else "") + lines)
        self._make_preview()

    def _load_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "주제 목록 불러오기", "", "주제 목록 (*.txt *.csv *.xlsx);;모든 파일 (*)")
        if not path:
            return
        try:
            lines = read_topics_file(path)
        except Exception as e:  # 형식이 다른 파일
            QMessageBox.warning(self, "불러오기 실패", f"파일을 읽지 못했습니다.\n{e}")
            return
        self._append_lines(lines)

    def _existing_topics(self) -> list[str]:
        try:
            recs = self._records(self.current_blog())
        except StoreError:
            recs = []
        return [r.topic for r in recs] + self.ctl.queued_topics(self.current_blog())

    def _suggest(self, count: int) -> None:
        def done(topics: list[dict], err: str) -> None:
            self.suggest_btn.setEnabled(True)
            self.suggest_btn.setText("✨ 소재 추천받기")
            if err or not topics:
                QMessageBox.warning(self, "소재 추천 실패", err or "추천 결과가 비어 있습니다.")
                return
            dlg = SuggestDialog(topics, self)
            if dlg.exec():
                self._append_lines("\n".join(f"{t} | {k}" if k else t for t, k in dlg.chosen()))

        err = self.ctl.suggest(self.current_blog(), count, self._existing_topics(), done)
        if err:
            QMessageBox.information(self, "소재 추천", err)
        else:
            self.suggest_btn.setEnabled(False)
            self.suggest_btn.setText("✨ 추천 받는 중…")

    # ================================================================ 확인 목록
    def _make_preview(self) -> None:
        types = list_types()
        rows = parse_lines(self.input.toPlainText(), types)
        warn = ""
        try:
            records = self._records(self.current_blog())
        except StoreError as e:
            records, warn = [], f"엑셀을 읽지 못해 중복 확인 없이 보여 줍니다: {str(e).splitlines()[0]}"
        self._preview = mark_duplicates(rows, records, self.ctl.queued_topics(self.current_blog()))
        self.preview.blockSignals(True)
        self.preview.setRowCount(len(self._preview))
        for r, row in enumerate(self._preview):
            ov = self._overrides.get(normalize_topic(row.topic), {})
            locked = row.dup in (DUP_INPUT, DUP_QUEUE)
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsEnabled | (Qt.ItemFlag.NoItemFlags if locked else Qt.ItemFlag.ItemIsUserCheckable))
            checked = False if locked else ov.get("check", row.include)
            check.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            self.preview.setItem(r, P_CHECK, check)
            topic = QTableWidgetItem(row.topic)
            topic.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.preview.setItem(r, P_TOPIC, topic)
            combo = QComboBox()
            combo.addItem("자동", "")
            for t in types:
                combo.addItem(t, t)
            kind = ov.get("kind", row.kind)
            if kind and combo.findData(kind) < 0:
                combo.addItem(kind, kind)
            combo.setCurrentIndex(max(0, combo.findData(kind)))
            combo.currentIndexChanged.connect(lambda _i, key=normalize_topic(row.topic), c=combo:
                                              self._overrides.setdefault(key, {}).update(kind=c.currentData()))
            combo.setEnabled(not locked)
            self.preview.setCellWidget(r, P_KIND, combo)
            self.preview.setItem(r, P_MEMO, QTableWidgetItem(ov.get("memo", row.memo)))
            label, color = DUP_LABELS.get(row.dup, (row.dup, "#8a8f98"))
            dup = QTableWidgetItem(label)
            dup.setFlags(Qt.ItemFlag.ItemIsEnabled)
            dup.setForeground(QColor(color))
            if row.dup_id:
                dup.setToolTip(f"엑셀 행 ID {row.dup_id} — 체크하면 같은 행을 새 조사로 덮어씁니다")
            self.preview.setItem(r, P_DUP, dup)
        self.preview.blockSignals(False)
        self.preview_stack.setCurrentWidget(self.preview if self._preview else self.preview_empty)
        self.add_note.show_text(warn, "amber")
        self._update_add_btn()

    def _on_preview_edited(self, item: QTableWidgetItem) -> None:
        r = item.row()
        if r >= len(self._preview):
            return
        key = normalize_topic(self._preview[r].topic)
        if item.column() == P_CHECK:
            self._overrides.setdefault(key, {})["check"] = item.checkState() == Qt.CheckState.Checked
        elif item.column() == P_MEMO:
            self._overrides.setdefault(key, {})["memo"] = item.text().strip()
        self._update_add_btn()

    def _checked_rows(self) -> list[InputRow]:
        out = []
        for r, row in enumerate(self._preview):
            item = self.preview.item(r, P_CHECK)
            if item and item.checkState() == Qt.CheckState.Checked:
                combo = self.preview.cellWidget(r, P_KIND)
                memo = self.preview.item(r, P_MEMO).text().strip() if self.preview.item(r, P_MEMO) else ""
                out.append(InputRow(topic=row.topic, kind=combo.currentData() if combo else "", memo=memo,
                                    dup=row.dup, dup_id=row.dup_id))
        return out

    def _update_add_btn(self) -> None:
        checked = self._checked_rows()
        n = len(checked)
        self.add_btn.setEnabled(n > 0)
        self.add_btn.setText(f"대기열에 추가  ({n}개)" if n else "대기열에 추가")
        if not self._preview:
            self.preview_summary.setText("")
            return
        new = sum(1 for r in self._preview if not r.dup)
        again = sum(1 for r in checked if r.dup == DUP_SHEET)
        skip = len(self._preview) - n
        parts = [f"새 주제 {new}"] + ([f"재조사 {again}"] if again else []) + ([f"빼 둔 것 {skip}"] if skip else [])
        self.preview_summary.setText(" · ".join(parts))

    def _add_to_queue(self) -> None:
        rows = self._checked_rows()
        if not rows:
            return
        blog = self.current_blog()
        # 등록 직전에 엑셀을 다시 읽어 중복을 판단한다 (그사이 다른 조사가 저장됐을 수 있다)
        self._records_cache.pop(blog, None)
        try:
            records = self._records(blog)
        except StoreError as e:
            QMessageBox.warning(self, "엑셀 읽기 실패", f"{e}\n\n엑셀을 확인한 뒤 다시 추가하세요.")
            return
        rows = mark_duplicates(rows, records, self.ctl.queued_topics(blog))
        skipped = [r.topic for r in rows if r.dup in (DUP_INPUT, DUP_QUEUE)]
        added = 0
        for row in rows:
            if row.dup in (DUP_INPUT, DUP_QUEUE):
                continue
            self.ctl.add(blog, row.topic, row.kind, row.memo, replace_id=row.dup_id if row.dup == DUP_SHEET else "")
            added += 1
        self.input.blockSignals(True)
        self.input.clear()
        self.input.blockSignals(False)
        self._preview, self._overrides = [], {}
        self.preview.setRowCount(0)
        self.preview_stack.setCurrentWidget(self.preview_empty)
        self._update_add_btn()
        self.refresh_queue()
        started = bool(added and self.autostart.isChecked() and not self.ctl.active)
        if started:
            self.ctl.start()
        msg = f"✅ {added}개를 대기열에 넣었어요." + (" 조사를 시작합니다." if started else "")
        if skipped:
            msg += f"\n이미 대기열에 있거나 겹쳐서 뺀 주제: {', '.join(skipped[:10])}"
        self.add_note.show_text(msg, "green" if added else "amber")
        QTimer.singleShot(8000, lambda: self.add_note.show_text(""))

    # ================================================================ 대기열 표
    def refresh_queue(self) -> None:
        selected = self._selected_ids()
        items = self.ctl.items
        self.queue.setRowCount(len(items))
        for r, it in enumerate(items):
            vals = [STATE_LABELS.get(it.state, it.state), it.topic + (" (재조사)" if it.is_reresearch else ""),
                    blog_label(it.blog), it.kind or "자동", str(it.attempts), self._now_text(it)]
            for c, v in enumerate(vals):
                cell = QTableWidgetItem(v)
                cell.setData(Qt.ItemDataRole.UserRole, it.id)
                if c == Q_STATE:
                    cell.setForeground(QColor(STATE_COLORS.get(it.state, "#8a8f98")))
                if c == Q_NOW and it.error:
                    cell.setToolTip(it.error)
                    cell.setForeground(QColor(STATE_COLORS[Q_FAIL]))
                self.queue.setItem(r, c, cell)
            if it.id in selected:
                self.queue.selectRow(r)
        self.queue_stack.setCurrentWidget(self.queue if items else self.queue_empty)
        c = self.ctl.counts()
        fails = c[Q_FAIL] + c[Q_SAVE_FAIL]
        self.badge_wait.set(f"대기 {c[Q_WAIT]}" if c[Q_WAIT] else "", "gray")
        self.badge_run.set(f"조사 중 {c[Q_RUN]}" if c[Q_RUN] else "", "green")
        self.badge_done.set(f"완료 {c[Q_DONE]}" if c[Q_DONE] else "", "blue")
        self.badge_fail.set(f"실패 {fails}" if fails else "", "red")
        running = self.ctl.active
        self.start_btn.setEnabled(not running and c[Q_WAIT] > 0)
        self.start_btn.setText("⏳  조사 진행 중…" if running else (f"▶  조사 시작 ({c[Q_WAIT]}개)" if c[Q_WAIT] else "▶  조사 시작"))
        self.pause_btn.setEnabled(running)
        self.stop_btn.setEnabled(c[Q_RUN] > 0 or running)
        self.retry_act.setEnabled(fails > 0)
        self.clear_act.setEnabled(c[Q_DONE] > 0)

    @staticmethod
    def _now_text(it: QueueItem) -> str:
        if it.state == Q_RUN:
            return it.activity or "조사 중…"
        if it.error:
            return it.error
        if it.state == Q_DONE:
            return f"엑셀에 저장됨 · {it.finished_at.replace('T', ' ')[:16]}"
        return it.activity

    def _update_item_row(self, item_id: str) -> None:
        it = self.ctl.get(item_id)
        if not it:
            return
        for r in range(self.queue.rowCount()):
            cell = self.queue.item(r, Q_NOW)
            if cell and cell.data(Qt.ItemDataRole.UserRole) == item_id:
                cell.setText(self._now_text(it))
                break

    def _selected_ids(self) -> list[str]:
        rows = {i.row() for i in self.queue.selectedIndexes()}
        out = []
        for r in sorted(rows):
            cell = self.queue.item(r, Q_STATE)
            if cell:
                out.append(cell.data(Qt.ItemDataRole.UserRole))
        return out

    def _remove_selected(self) -> None:
        ids = self._selected_ids()
        if not ids:
            QMessageBox.information(self, "고른 항목 빼기", "대기열 표에서 뺄 항목을 먼저 고르세요.")
            return
        n = self.ctl.remove(ids)
        if n < len(ids):
            QMessageBox.information(self, "고른 항목 빼기", "조사 중인 항목은 뺄 수 없습니다. 먼저 중지하세요.")

    def _selected_item(self) -> QueueItem | None:
        ids = self._selected_ids()
        return self.ctl.get(ids[0]) if ids else None

    def _show_detail(self) -> None:
        it = self._selected_item()
        self.open_folder_btn.setEnabled(bool(it))
        self.write_btn.setEnabled(bool(it and it.state == Q_DONE))
        if not it:
            self.detail_stack.setCurrentWidget(self.detail_empty)
            return
        self.detail_stack.setCurrentWidget(self.detail)
        if it.state == Q_DONE:
            try:
                rec = self._store(it.store).find(it.blog, it.record_id or it.id)
            except StoreError as e:
                self.detail.setHtml(f"<p>엑셀을 읽지 못했습니다: {escape(str(e))}</p>")
                return
            self.detail.setHtml(record_html(rec) if rec else
                                "<p>엑셀에서 이 행을 찾지 못했습니다. (엑셀 파일이 바뀌었거나 행이 지워짐)</p>")
            return
        lines = [f"<h3>{escape(it.topic)}</h3>", f"<p>{escape(STATE_LABELS.get(it.state, it.state))} · 시도 {it.attempts}회 "
                 f"· {escape(blog_label(it.blog))} · 형식 {escape(it.kind or '자동')}</p>"]
        if it.memo:
            lines.append(f"<p>메모: {escape(it.memo)}</p>")
        if it.state == Q_RUN and it.activity:
            lines.append(f"<p>지금: {escape(it.activity)}</p>")
        if it.error:
            lines.append(f"<p style='color:#dc2626'>{escape(it.error)}</p>")
        if it.state == Q_FAIL:
            lines.append("<p>자세한 기록은 조사 폴더의 error-log.md 에 있습니다. [⋯ 정리 → 실패한 것 다시 하기] 로 다시 조사할 수 있어요.</p>")
        self.detail.setHtml("".join(lines))

    def _go_writing(self) -> None:
        it = self._selected_item()
        if it and it.state == Q_DONE:
            self.go_writing.emit(it.blog, it.record_id or it.id)

    def _open_item_folder(self) -> None:
        it = self._selected_item()
        if not it:
            return
        folder = PROJECT_ROOT / it.folder
        if folder.exists():
            os.startfile(str(folder))
        else:
            QMessageBox.information(self, "폴더 없음", "아직 조사 폴더가 만들어지지 않았습니다.\n" + str(folder))
