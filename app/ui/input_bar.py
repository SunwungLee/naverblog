"""입력창: 텍스트 입력, 파일 첨부(버튼·드래그 앤 드롭), 전송·중지."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QListWidget, QListWidgetItem,
                             QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from core.attachments import FILE_DIALOG_FILTER, is_supported

from .widgets import set_role


class _PromptEdit(QPlainTextEdit):
    """Enter = 전송, Shift+Enter = 줄바꿈."""
    submit = pyqtSignal()

    def keyPressEvent(self, e: QKeyEvent) -> None:
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.submit.emit()
            return
        super().keyPressEvent(e)

    # 드롭은 상위 InputBar 가 처리한다
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.ignore()
        else:
            super().dragEnterEvent(e)


class InputBar(QWidget):
    send_requested = pyqtSignal(str, list)   # text, 첨부 경로 목록
    stop_requested = pyqtSignal()
    rejected_files = pyqtSignal(list)                # 지원하지 않는 파일 이름

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)

        self.attach_list = QListWidget()
        self.attach_list.setObjectName("plain")
        self.attach_list.setFlow(QListWidget.Flow.LeftToRight)
        self.attach_list.setMaximumHeight(38)
        self.attach_list.setToolTip("더블클릭하면 첨부가 빠집니다")
        self.attach_list.itemDoubleClicked.connect(lambda it: self.attach_list.takeItem(self.attach_list.row(it)))
        self.attach_list.hide()

        self.edit = _PromptEdit()
        self.edit.setObjectName("composer")
        self.edit.setPlaceholderText("메시지 입력 (Enter 전송, Shift+Enter 줄바꿈) — 파일은 끌어다 놓아도 됩니다")
        self.edit.setFixedHeight(64)
        self.edit.submit.connect(self._submit)

        self.attach_btn = QPushButton("📎 첨부")
        self.attach_btn.setObjectName("ghost")
        self.attach_btn.setToolTip("txt · md · csv · pdf · docx · png · jpg (끌어다 놓아도 됩니다)")
        self.attach_btn.clicked.connect(self._pick_files)
        self.send_btn = QPushButton("보내기  ↵")
        self.send_btn.clicked.connect(self._submit)
        self.stop_btn = QPushButton("■ 중지")
        self.stop_btn.setObjectName("danger")
        self.stop_btn.clicked.connect(self.stop_requested)
        self.stop_btn.hide()                    # 실행 중에만 보인다
        self.edit.textChanged.connect(self._emphasize)

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self.attach_btn)
        row.addStretch()
        row.addWidget(self.stop_btn)
        row.addWidget(self.send_btn)

        box = QFrame()
        box.setObjectName("composerBox")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(10, 8, 10, 8)
        bl.setSpacing(4)
        bl.addWidget(self.attach_list)
        bl.addWidget(self.edit)
        bl.addLayout(row)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(box)

    # ---- 외부에서 쓰는 메서드 -------------------------------------
    def set_placeholder(self, text: str) -> None:
        self.edit.setPlaceholderText(text)

    def set_running(self, running: bool) -> None:
        self.send_btn.setEnabled(not running)
        self.stop_btn.setVisible(running)
        self._emphasize()

    def add_files(self, paths: list[str]) -> None:
        rejected = []
        existing = {self.attach_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.attach_list.count())}
        for p in paths:
            if not is_supported(p):
                rejected.append(Path(p).name)
                continue
            if p in existing:
                continue
            item = QListWidgetItem(f"📎 {Path(p).name}")
            item.setData(Qt.ItemDataRole.UserRole, p)
            item.setToolTip(p)
            self.attach_list.addItem(item)
        self.attach_list.setVisible(self.attach_list.count() > 0)
        self._emphasize()
        if rejected:
            self.rejected_files.emit(rejected)

    def clear(self) -> None:
        self.edit.clear()
        self.attach_list.clear()
        self.attach_list.hide()
        self._emphasize()

    # ---- 내부 -----------------------------------------------------
    def _emphasize(self) -> None:
        """보낼 것이 있을 때만 [보내기] 를 강조한다."""
        ready = bool(self.edit.toPlainText().strip() or self.attach_list.count())
        set_role(self.send_btn, "primary" if ready else "")

    def _attachments(self) -> list[str]:
        return [self.attach_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.attach_list.count())]

    def _submit(self) -> None:
        if not self.send_btn.isEnabled():
            return
        text = self.edit.toPlainText().strip()
        files = self._attachments()
        if not text and not files:
            return
        self.send_requested.emit(text, files)

    def _pick_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "첨부 파일 선택", "", FILE_DIALOG_FILTER)
        if files:
            self.add_files(files)

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        self.add_files([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
        e.acceptProposedAction()
