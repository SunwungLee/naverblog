"""대화 영역: 선택한 대화의 화면 + 빠른 버튼 + 입력창. 글감·제목 화면과 글쓰기 화면이 함께 쓴다."""
from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QMessageBox, QStackedWidget, QVBoxLayout, QWidget

from .input_bar import InputBar
from .session import ChatSession


class ChatPane(QWidget):
    send = pyqtSignal(object, str, list)     # ChatSession, 글, 첨부 경로

    def __init__(self, empty: QWidget, placeholder: str, parent=None):
        super().__init__(parent)
        self.session: ChatSession | None = None
        self.empty = empty
        self.stack = QStackedWidget()
        self.stack.addWidget(empty)
        self.quick = QVBoxLayout()           # 화면마다 다른 빠른 버튼 자리
        self.quick.setSpacing(6)
        self.input = InputBar()
        self.input.set_placeholder(placeholder)
        self.input.send_requested.connect(self._on_send)
        self.input.stop_requested.connect(lambda: self.session and self.session.stop())
        self.input.rejected_files.connect(lambda names: QMessageBox.information(
            self, "첨부할 수 없는 파일", "지원하지 않는 형식입니다: " + ", ".join(names)))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(self.stack, 1)
        lay.addLayout(self.quick)
        lay.addWidget(self.input)
        self.show_session(None)

    def show_session(self, session: ChatSession | None) -> None:
        if session is not self.session:
            self.input.clear()
        self.session = session
        if session is None:
            self.stack.setCurrentWidget(self.empty)
        else:
            if self.stack.indexOf(session.page) < 0:
                self.stack.addWidget(session.page)
            self.stack.setCurrentWidget(session.page)
        self.sync()

    def sync(self) -> None:
        self.input.setVisible(self.session is not None)
        self.input.set_running(bool(self.session and self.session.busy))

    def _on_send(self, text: str, files: list) -> None:
        if self.session and not self.session.busy:
            self.send.emit(self.session, text, files)
