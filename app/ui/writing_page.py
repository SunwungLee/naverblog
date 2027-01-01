"""✍️ 글쓰기 화면: 글감 고르기 → AI 와 대화로 완성 → 마지막에 점수 확인 → 드라이브·시트에 저장."""
from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QSplitter, QTextBrowser, QWidget

from core import post
from core.sheet import PICKED, READY, WAIT, WRITING, SheetData, SheetRow

from .chat_pane import ChatPane
from .row_list import RowList
from .session import ChatSession
from .widgets import Banner, Badge, Card, EmptyState, button

START = (WAIT, PICKED, WRITING, "")


class WritingPage(QWidget):
    row_opened = pyqtSignal(object)         # SheetRow
    start_requested = pyqtSignal(object)    # SheetRow
    quick_send = pyqtSignal(object, str)    # ChatSession, 글
    score_requested = pyqtSignal(object)    # ChatSession
    save_requested = pyqtSignal(object, object)   # ChatSession, SheetRow
    link_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.row: SheetRow | None = None
        self.saving: set[str] = set()       # 저장 중인 대화 id

        self.rows = RowList("글감", [("쓸 글", "todo", START), ("발행 대기", "ready", (READY,)), ("전체", "all", None)])
        self.rows.picked.connect(self.open_row)

        self.empty = EmptyState("✍️", "글감을 골라 주세요", "왼쪽 목록에서 고르면 여기서 글쓰기를 시작합니다.")
        self.start_btn = self.empty.add_button(button("글쓰기 시작", "primary", slot=lambda: self.start_requested.emit(self.row)))
        self.link_btn = self.empty.add_button(button("드라이브에서 완성본 열기", slot=lambda: self.link_requested.emit(self.row.link)))
        self.empty.finish()
        self.pane = ChatPane(self.empty, "예) 도입부가 길어요 / 수영장은 물이 차가웠어요 / 사진 순서를 바꿔 줘")
        quick = QHBoxLayout()
        self.draft_btn = button("📝 초안 써줘", tip="질문에 답하지 않고 바로 초안을 씁니다",
                                slot=lambda: self.quick_send.emit(self.pane.session, "초안 써줘"))
        quick.addWidget(self.draft_btn)
        quick.addStretch()
        self.pane.quick.addLayout(quick)

        self.preview_card = Card("초안", " ")
        self.score = Badge()
        self.preview_card.actions.addWidget(self.score)
        self.note = Banner("amber")
        self.preview = QTextBrowser()
        self.preview.setOpenExternalLinks(True)
        self.preview.setPlaceholderText("AI 가 초안을 쓰면 여기에 보입니다.\n올라갈 글과 같은 줄 나눔으로 보여 줍니다.")
        self.score_btn = button("🔍 검토 점수 보기", tip="다 썼을 때 한 번만 누르세요. 검토는 토큰을 많이 씁니다.",
                                slot=lambda: self.score_requested.emit(self.pane.session))
        self.save_btn = button("✅ 저장하기 (드라이브 + 시트)", "primary",
                               slot=lambda: self.save_requested.emit(self.pane.session, self.row))
        foot = QHBoxLayout()
        foot.addWidget(self.score_btn)
        foot.addWidget(self.save_btn, 1)
        self.preview_card.body.addWidget(self.note)
        self.preview_card.body.addWidget(self.preview, 1)
        self.preview_card.body.addLayout(foot)

        split = QSplitter()
        for w in (self.rows, self.pane, self.preview_card):
            split.addWidget(w)
        split.setSizes([310, 560, 500])
        split.setChildrenCollapsible(False)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.addWidget(split)
        self.refresh()

    def set_data(self, data: SheetData) -> None:
        self.rows.set_rows(data.rows)
        if self.row:
            self.row = next((r for r in data.rows if r.key == self.row.key), None)
            self.row_opened.emit(self.row)
        self.refresh()

    def open_row(self, row: SheetRow) -> None:
        self.row = row
        self.rows.reveal(row)
        self.row_opened.emit(row)
        self.refresh()

    def show_session(self, session: ChatSession | None) -> None:
        self.pane.show_session(session)
        self.refresh()

    def refresh(self) -> None:
        r, s = self.row, self.pane.session
        folder = s.folder if s else None
        busy = bool(s and s.busy)
        saving = bool(s and s.conv.id in self.saving)
        # 시작 화면
        can_start = bool(r and r.status in START)
        self.start_btn.setVisible(can_start)
        self.start_btn.setEnabled(bool(r and r.title and r.kind))
        self.link_btn.setVisible(bool(r and r.link.startswith("https://")))
        if not r:
            self.empty.set_text("글감을 골라 주세요", "왼쪽 목록에서 고르면 여기서 글쓰기를 시작합니다.")
        elif can_start:
            body = f"{r.kind or '형식 없음'} · {r.keyword}"
            if not r.title or not r.kind:
                body += "\n[글감·제목] 화면에서 제목과 형식을 먼저 정해 주세요."
            elif r.status == WRITING:
                body += "\n시트에는 '작성 중' 인데 이 PC 에 대화가 없습니다. 시작하면 처음부터 씁니다."
            self.empty.set_text(r.title or r.keyword, body)
        else:
            self.empty.set_text(r.title or r.keyword, f"상태: {r.status}\n이 PC 에 작업한 대화가 없습니다.")
        # 초안
        draft, length = post.draft_preview(folder) if folder else ("", 0)
        bar = self.preview.verticalScrollBar()
        at = bar.value()
        self.preview.setHtml(draft)
        bar.setValue(at)
        self.preview_card.set_title("초안", f"{length:,}자 (공백 포함)" if draft else "")
        score, changed = post.review_score(folder) if folder else (None, False)
        self.score.set(f"{score}점" + (" (고치기 전)" if changed else "") if score is not None else "",
                       "green" if (score or 0) >= 80 else "amber")
        self.note.show_text("작업 폴더를 찾을 수 없습니다. 이 대화로는 더 쓸 수 없어요." if s and not folder else "")
        self.draft_btn.setVisible(bool(folder and not draft))
        self.draft_btn.setEnabled(not busy)
        self.score_btn.setEnabled(bool(draft) and not busy and not saving)
        self.save_btn.setEnabled(bool(draft and r) and not busy and not saving)
        self.save_btn.setText("저장하는 중…" if saving else "✅ 저장하기 (드라이브 + 시트)")
        self.pane.sync()
