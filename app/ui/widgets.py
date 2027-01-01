"""두 모드가 함께 쓰는 화면 부품. 모양은 themes.py 의 objectName·속성으로 정한다."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
                             QWidget)


def repolish(w: QWidget) -> None:
    """동적 속성을 바꾼 뒤 스타일을 다시 적용한다."""
    w.style().unpolish(w)
    w.style().polish(w)


def text(content: str = "", role: str = "", wrap: bool = False) -> QLabel:
    lbl = QLabel(content)
    if role:
        lbl.setObjectName(role)
    lbl.setWordWrap(wrap)
    return lbl


def button(label: str, role: str = "", tip: str = "", slot=None) -> QPushButton:
    b = QPushButton(label)
    if role:
        b.setObjectName(role)
    if tip:
        b.setToolTip(tip)
    if slot:
        b.clicked.connect(slot)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def set_role(b: QPushButton, role: str) -> None:
    """버튼 강조를 바꾼다. 다음에 누를 버튼만 "primary" 로 둔다."""
    if b.objectName() != role:
        b.setObjectName(role)
        repolish(b)


def divider() -> QFrame:
    line = QFrame()
    line.setObjectName("divider")
    return line


class Card(QFrame):
    """제목 줄(제목·설명·오른쪽 버튼) + 본문. body 에 내용을 넣는다."""

    def __init__(self, title: str = "", subtitle: str = "", parent=None, margins: int = 16):
        super().__init__(parent)
        self.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(margins, margins - 2, margins, margins)
        outer.setSpacing(10)
        self.title_label = text(title, "h2")
        self.subtitle_label = text(subtitle, "caption", wrap=True)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        tl = QVBoxLayout()
        tl.setSpacing(2)
        tl.addWidget(self.title_label)
        tl.addWidget(self.subtitle_label)
        head.addLayout(tl, 1)
        head.addLayout(self.actions)
        self.head = QWidget()
        self.head.setLayout(head)
        head.setContentsMargins(0, 0, 0, 0)
        self.head.setVisible(bool(title))
        self.subtitle_label.setVisible(bool(subtitle))
        outer.addWidget(self.head)
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        outer.addLayout(self.body, 1)

    def set_title(self, title: str, subtitle: str | None = None) -> None:
        self.title_label.setText(title)
        self.head.setVisible(bool(title))
        if subtitle is not None:
            self.subtitle_label.setText(subtitle)
            self.subtitle_label.setVisible(bool(subtitle))


class Badge(QLabel):
    """작은 상태 표시. tone: green · amber · red · blue · gray"""

    def __init__(self, content: str = "", tone: str = "gray", parent=None):
        super().__init__(content, parent)
        self.setObjectName("badge")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.set(content, tone)

    def set(self, content: str, tone: str = "gray") -> None:
        self.setText(content)
        self.setProperty("tone", tone)
        self.setVisible(bool(content))
        repolish(self)


class Banner(QFrame):
    """카드 안의 안내 띠 (경고·정보). 내용이 없으면 숨는다."""

    def __init__(self, tone: str = "amber", parent=None):
        super().__init__(parent)
        self.setObjectName("banner")
        self.setProperty("tone", tone)
        self.label = text("", wrap=True)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 9, 12, 9)
        lay.addWidget(self.label, 1)
        self.hide()

    def show_text(self, content: str, tone: str | None = None) -> None:
        if tone:
            self.setProperty("tone", tone)
            repolish(self)
        self.label.setText(content)
        self.setVisible(bool(content))


class SegmentedControl(QFrame):
    """여러 선택지 중 하나를 고르는 버튼 묶음. changed(key) 를 보낸다."""
    changed = pyqtSignal(str)

    def __init__(self, options: list[tuple[str, str]], parent=None, compact: bool = False):
        super().__init__(parent)
        self.setObjectName("segmented")
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, QPushButton] = {}
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        for label, key in options:
            b = QPushButton(label)
            b.setObjectName("segment")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            if compact:
                b.setStyleSheet("padding: 4px 9px;")
            b.clicked.connect(lambda _c, k=key: self.changed.emit(k))
            self._group.addButton(b)
            self._buttons[key] = b
            lay.addWidget(b)
        if options:
            self._buttons[options[0][1]].setChecked(True)

    def current(self) -> str:
        for key, b in self._buttons.items():
            if b.isChecked():
                return key
        return ""

    def set_current(self, key: str) -> None:
        if key in self._buttons:
            self._buttons[key].setChecked(True)

    def set_label(self, key: str, label: str) -> None:
        if key in self._buttons:
            self._buttons[key].setText(label)

    def button(self, key: str) -> QPushButton | None:
        return self._buttons.get(key)


class EmptyState(QWidget):
    """목록·화면이 비었을 때 보여 주는 안내 (아이콘 · 제목 · 설명 · 버튼)."""

    def __init__(self, icon: str, title: str, body: str = "", parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(8)
        lay.addStretch(1)
        self.icon = text(icon, "emptyIcon")
        self.title = text(title, "h2")
        self.body = text(body, "muted", wrap=True)
        for w in (self.icon, self.title, self.body):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(w)
        self.body.setVisible(bool(body))
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        self.buttons.addStretch(1)
        lay.addSpacing(6)
        lay.addLayout(self.buttons)
        lay.addStretch(2)

    def add_button(self, b: QPushButton) -> QPushButton:
        self.buttons.addWidget(b)
        return b

    def finish(self) -> "EmptyState":
        self.buttons.addStretch(1)
        return self

    def set_text(self, title: str, body: str = "") -> None:
        self.title.setText(title)
        self.body.setText(body)
        self.body.setVisible(bool(body))
