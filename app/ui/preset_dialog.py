"""프리셋 관리 창 (추가·수정·삭제)."""
from __future__ import annotations

from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QPlainTextEdit, QPushButton, QVBoxLayout)

from core.presets import PLACEHOLDER, Preset


class PresetDialog(QDialog):
    def __init__(self, presets: list[Preset], parent=None):
        super().__init__(parent)
        self.setWindowTitle("프롬프트 프리셋")
        self.resize(640, 420)
        self.presets = [Preset(p.name, p.template) for p in presets]

        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._load_row)
        add = QPushButton("추가")
        add.clicked.connect(self._add)
        delete = QPushButton("삭제")
        delete.clicked.connect(self._delete)

        self.name = QLineEdit()
        self.name.textEdited.connect(self._sync)
        self.template = QPlainTextEdit()
        self.template.textChanged.connect(self._sync)
        hint = QLabel(f"{PLACEHOLDER} 자리에 입력창 내용이 들어갑니다. 없으면 맨 뒤에 붙습니다.")
        hint.setObjectName("muted")

        left = QVBoxLayout()
        left.addWidget(self.list)
        btns = QHBoxLayout()
        btns.addWidget(add)
        btns.addWidget(delete)
        left.addLayout(btns)
        right = QVBoxLayout()
        right.addWidget(QLabel("이름"))
        right.addWidget(self.name)
        right.addWidget(QLabel("내용"))
        right.addWidget(self.template)
        right.addWidget(hint)
        body = QHBoxLayout()
        body.addLayout(left, 1)
        body.addLayout(right, 2)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(body)
        lay.addWidget(buttons)

        self._loading = False
        for p in self.presets:
            self.list.addItem(p.name)
        if self.presets:
            self.list.setCurrentRow(0)

    def _load_row(self, row: int) -> None:
        self._loading = True
        valid = 0 <= row < len(self.presets)
        self.name.setText(self.presets[row].name if valid else "")
        self.template.setPlainText(self.presets[row].template if valid else "")
        self.name.setEnabled(valid)
        self.template.setEnabled(valid)
        self._loading = False

    def _sync(self) -> None:
        row = self.list.currentRow()
        if self._loading or not (0 <= row < len(self.presets)):
            return
        self.presets[row] = Preset(self.name.text().strip() or "이름 없음", self.template.toPlainText())
        self.list.item(row).setText(self.presets[row].name)

    def _add(self) -> None:
        self.presets.append(Preset("새 프리셋", PLACEHOLDER))
        self.list.addItem("새 프리셋")
        self.list.setCurrentRow(len(self.presets) - 1)

    def _delete(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.presets):
            self.presets.pop(row)
            self.list.takeItem(row)
