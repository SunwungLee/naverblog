"""글 화면: 형식별 발행 대기 글을 보고, 고치고, 발행 완료로 바꾼다."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QHBoxLayout, QListWidget, QListWidgetItem, QMenu, QSplitter, QTextBrowser,
                             QVBoxLayout, QWidget)

from core import post
from core.sheet import KINDS, PICKED, READY, WRITING, SheetData, SheetRow

from .chat_pane import ChatPane
from .post_list import PostDelegate, subtitle
from .session import ChatSession
from .widgets import Banner, Card, EmptyState, SegmentedControl, button, set_role, text

FILTERS = {"ready": (READY,), "todo": (PICKED, WRITING)}


class PostsPage(QWidget):
    selected = pyqtSignal(object)       # SheetRow 또는 None
    add_requested = pyqtSignal()
    fix_requested = pyqtSignal()
    open_requested = pyqtSignal()
    images_requested = pyqtSignal()
    save_requested = pyqtSignal()
    done_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = SheetData([], {})
        self.row: SheetRow | None = None
        self.folder: Path | None = None
        self.edited = False
        self.loading = False
        self.saving = False
        self.error = ""

        self.kinds = SegmentedControl([(k, k) for k in KINDS])
        self.kinds.changed.connect(lambda _k: self._fill())
        self.add_btn = button("＋ 글감 추가", tip="키워드를 적으면 '쓰기' 로 들어갑니다", slot=self.add_requested.emit)
        top = QHBoxLayout()
        top.addWidget(self.kinds)
        top.addStretch()
        top.addWidget(self.add_btn)

        # ---- 목록
        self.list_card = Card(margins=12)
        self.filter = SegmentedControl([("발행 대기", "ready"), ("쓰기·작성 중", "todo")], compact=True)
        self.filter.changed.connect(lambda _k: self._fill())
        bar = QHBoxLayout()
        bar.addWidget(self.filter)
        bar.addStretch()
        self.list = QListWidget()
        self.list.setObjectName("plain")
        self.list.setItemDelegate(PostDelegate(self.list))
        self.list.setMouseTracking(True)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemSelectionChanged.connect(self._picked)
        self.none = text("", "muted", wrap=True)
        self.none.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.list_card.body.addLayout(bar)
        self.list_card.body.addWidget(self.none)
        self.list_card.body.addWidget(self.list, 1)

        # ---- 대화 (고치기를 눌렀을 때만)
        empty = EmptyState("✏️", "고칠 점을 말해 주세요").finish()
        self.pane = ChatPane(empty, "예) 도입부를 짧게 / 아이가 처음엔 싫어했다는 얘기를 넣어 줘")
        self.pane.hide()

        # ---- 고른 글: 제목과 버튼을 목록 위 얇은 줄 하나에 모은다
        self.card = Card("글을 골라 주세요", " ", margins=12)
        self.card.title_label.setWordWrap(True)
        self.close_btn = button("대화 닫기", "ghost", slot=lambda: self.show_chat(False))
        self.fix_btn = button("✏️ 고치기", tip="AI 와 대화하며 고칩니다", slot=self.fix_requested.emit)
        self.open_btn = button("🌐 글 열기", "primary", "브라우저에서 열어 복사해 네이버에 붙여 넣습니다", self.open_requested.emit)
        self.images_btn = button("🖼 글 이미지", slot=self.images_requested.emit)
        self.save_btn = button("💾 다시 저장", "primary", "고친 글을 드라이브와 시트에 올립니다", self.save_requested.emit)
        # 발행 완료는 실수로 누르지 않게 메뉴 안에 둔다
        self.more_btn = button("더보기 ▾", "ghost", "발행 완료로 바꾸기")
        menu = QMenu(self.more_btn)
        menu.setToolTipsVisible(True)
        self.done_act = menu.addAction("✅ 발행 완료로 바꾸기", self.done_requested.emit)
        self.more_btn.setMenu(menu)
        for b in (self.close_btn, self.fix_btn, self.images_btn, self.open_btn, self.save_btn, self.more_btn):
            self.card.actions.addWidget(b)
        self.note = Banner("amber")
        self.card.body.addWidget(self.note)

        # ---- 미리보기 (고칠 때만)
        self.preview = QTextBrowser()
        self.preview.setOpenExternalLinks(True)
        self.preview.hide()

        self.split = QSplitter()
        for w in (self.list_card, self.pane, self.preview):
            self.split.addWidget(w)
        self.split.setStretchFactor(0, 1)
        self.split.setChildrenCollapsible(False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)
        lay.addLayout(top)
        lay.addWidget(self.card)
        lay.addWidget(self.split, 1)
        self._fill()

    # ---- 목록 -----------------------------------------------------
    def set_data(self, data: SheetData) -> None:
        self.data = data
        for kind in KINDS:
            n = sum(1 for r in data.rows if r.kind == kind and r.status == READY)
            self.kinds.set_label(kind, f"{kind} {n}")
        self._fill()

    def _shown(self) -> list[SheetRow]:
        statuses = FILTERS[self.filter.current()]
        return [r for r in self.data.rows if r.kind == self.kinds.current() and r.status in statuses]

    def _fill(self) -> None:
        kind = self.kinds.current()
        for key, name in (("ready", "발행 대기"), ("todo", "쓰기·작성 중")):
            n = sum(1 for r in self.data.rows if r.kind == kind and r.status in FILTERS[key])
            self.filter.set_label(key, f"{name} {n}")
        self.add_btn.setVisible(kind != "정보형")
        keep = self.row.id if self.row else ""
        self.list.blockSignals(True)
        self.list.clear()
        current = None
        for r in self._shown():
            head = r.title or r.keyword
            item = QListWidgetItem(head)        # 모양은 PostDelegate 가 그린다
            item.setToolTip("\n".join(x for x in (head, subtitle(r)) if x))
            item.setData(Qt.ItemDataRole.UserRole, r)
            self.list.addItem(item)
            if r.id == keep:
                current = item
        if current:
            self.list.setCurrentItem(current)
        self.list.blockSignals(False)
        empty = "발행 대기 글이 없습니다." if self.filter.current() == "ready" else "쓰기로 기다리는 글이 없습니다."
        self.none.setText("" if self.list.count() else empty)
        self.none.setVisible(not self.list.count())
        self._picked()

    def _picked(self) -> None:
        items = self.list.selectedItems()
        row = items[0].data(Qt.ItemDataRole.UserRole) if items else None
        changed = (row.id if row else "") != (self.row.id if self.row else "")
        moved = bool(row and self.row) and row.link != self.row.link
        self.row = row
        if changed or moved:
            self.folder, self.edited, self.loading, self.error = None, False, False, ""
            if changed:
                self.show_chat(False)
            self.selected.emit(row)
        self.refresh()

    # ---- 미리보기 ---------------------------------------------------
    def show_chat(self, on: bool) -> None:
        if on == (not self.pane.isHidden()):
            return
        self.pane.setVisible(on)
        self.preview.setVisible(on)
        self.split.setStretchFactor(0, 0 if on else 1)
        for i in (1, 2):                     # 창을 줄이면 대화와 미리보기가 같이 줄어든다
            self.split.setStretchFactor(i, 1 if on else 0)
        self.split.setSizes([320, 560, 520] if on else [1400, 0, 0])
        self.refresh()

    def show_session(self, session: ChatSession | None) -> None:
        self.pane.show_session(session)
        self.refresh()

    def refresh(self) -> None:
        r, folder = self.row, self.folder
        ready = bool(r and r.status == READY)
        busy = bool(self.pane.session and self.pane.session.busy)
        editing = not self.pane.isHidden()
        draft, length = post.draft_preview(folder) if folder and editing else ("", 0)
        if editing:
            bar = self.preview.verticalScrollBar()
            at = bar.value()
            self.preview.setHtml(draft)
            bar.setValue(at)
        if not r:
            self.card.set_title("글을 골라 주세요", "")
        else:
            info = [r.kind, r.keyword] + ([f"{length:,}자"] if draft else []) + ([f"검토 {r.score}점"] if r.score else [])
            if not ready:
                info.append("예약 실행이 글을 쓰면 '발행 대기' 에 올라옵니다.")
            self.card.set_title(r.title or r.keyword, " · ".join(info))
        self.note.show_text(self.error or ("고친 내용이 아직 드라이브에 없습니다. [다시 저장] 을 눌러 주세요." if self.edited else ""))
        idle = not self.loading and not self.saving and not busy
        # 정보형은 버튼 3개(고치기·글 열기·글 이미지)가 늘 보인다. 없는 것은 붉게 — 누르면 다시 만든다
        info_kind = self.kinds.current() == "정보형"
        no_post = ready and info_kind and not r.link
        no_images = ready and info_kind and not r.images
        self.fix_btn.setEnabled(ready and idle and not editing and bool(r.link))
        self.fix_btn.setText("받는 중…" if self.loading else "✏️ 고치기")
        self.fix_btn.setToolTip("" if not no_post else "글이 없습니다. 먼저 [글 열기] 를 눌러 다시 만드세요")
        self.open_btn.setEnabled(ready and idle and bool(r.link or info_kind))
        self.open_btn.setToolTip("글이 없습니다. 누르면 다시 만듭니다" if no_post else
                                 "브라우저에서 열어 복사해 네이버에 붙여 넣습니다")
        self.images_btn.setVisible(info_kind)
        self.images_btn.setEnabled(ready and idle)
        self.images_btn.setToolTip("이미지가 없습니다. 누르면 다시 만듭니다" if no_images else "이미지 묶음을 다운로드 폴더에 받습니다")
        self.more_btn.setVisible(ready)
        set_role(self.open_btn, "missingButton" if no_post else "" if self.edited else "primary")
        set_role(self.images_btn, "missingButton" if no_images else "")
        self.save_btn.setVisible(ready and (self.edited or self.saving))
        self.save_btn.setEnabled(idle)
        self.save_btn.setText("저장하는 중…" if self.saving else "💾 다시 저장")
        self.done_act.setEnabled(idle and not self.edited and not no_post)
        self.done_act.setToolTip("먼저 [다시 저장] 을 눌러 주세요" if self.edited else "네이버에 올린 뒤 누릅니다")
        self.close_btn.setVisible(editing)
        self.pane.sync()
