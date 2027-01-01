"""글감 추가: 형식·키워드·메모만 적으면 시트에 '쓰기' 로 들어가고, 글은 클라우드가 쓴다."""
from __future__ import annotations

from PyQt6.QtWidgets import QComboBox, QDialog, QFormLayout, QHBoxLayout, QLineEdit, QPlainTextEdit, QVBoxLayout

from core.sheet import ADDABLE, SheetData, SheetRow

from .widgets import Banner, button, text


def _squash(s: str) -> str:
    return "".join(s.split()).lower()


class AddDialog(QDialog):
    def __init__(self, data: SheetData, row: SheetRow, parent=None):
        super().__init__(parent)
        self.data = data
        self.setWindowTitle("글감 추가")
        self.setMinimumSize(560, 520)
        self.kind = QComboBox()
        self.kind.addItems(ADDABLE)
        self.kind.setCurrentText(row.kind)
        self.keyword = QLineEdit(row.keyword)
        self.keyword.setPlaceholderText("검색어 그대로. 예) 유아 카시트 후기")
        self.memo = QPlainTextEdit(row.memo)
        self.memo.setPlaceholderText("비워도 됩니다. 한 줄만 적어도 글이 좋아져요.\n[양식 넣기] 를 누르면 적을 항목이 나옵니다.")
        self.dup = Banner("amber")
        form = QFormLayout()
        form.addRow("형식", self.kind)
        form.addRow("키워드", self.keyword)
        head = QHBoxLayout()
        head.addWidget(text("내 메모", "h3"))
        head.addStretch()
        self.form_btn = button("양식 넣기", slot=lambda: self.memo.setPlainText(self.data.forms.get(self.kind.currentText(), "")))
        head.addWidget(self.form_btn)
        self.ok_btn = button("쓰기로 추가", "primary", slot=self.accept)
        self.ok_btn.setDefault(True)
        foot = QHBoxLayout()
        foot.addStretch()
        foot.addWidget(button("취소", slot=self.reject))
        foot.addWidget(self.ok_btn)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.dup)
        lay.addLayout(head)
        lay.addWidget(self.memo, 1)
        lay.addWidget(text("추가하면 예약 실행이 글을 써서 '발행 대기' 에 올립니다.", "muted", wrap=True))
        lay.addLayout(foot)
        self.keyword.textChanged.connect(self._sync)
        self.memo.textChanged.connect(self._sync)
        self.kind.currentTextChanged.connect(self._sync)
        self.keyword.setFocus()
        self._sync()

    def row(self) -> SheetRow:
        return SheetRow(keyword=self.keyword.text().strip(), status="쓰기", kind=self.kind.currentText(),
                        memo=self.memo.toPlainText().strip())

    def _sync(self, *_a) -> None:
        word = self.keyword.text().strip()
        same = next((r for r in self.data.rows if r.kind in ADDABLE and word and _squash(r.keyword) == _squash(word)), None)
        self.dup.show_text(f"같은 키워드가 이미 있어요: {same.keyword} ({same.kind} · {same.status or '상태 없음'})" if same else "")
        self.ok_btn.setEnabled(bool(word) and not same)
        self.form_btn.setEnabled(not self.memo.toPlainText().strip() and self.kind.currentText() in self.data.forms)
