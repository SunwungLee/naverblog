"""🔑 글감·제목 화면: 시트의 글감 확인 → 키워드·메모 적기 → AI 와 제목 정하기 → 시트에 저장."""
from __future__ import annotations

from dataclasses import replace

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (QComboBox, QFormLayout, QHBoxLayout, QLineEdit, QMessageBox, QPlainTextEdit,
                             QSplitter, QWidget)

from core.blogs import KINDS, parse_titles
from core.sheet import PICKED, READY, WAIT, WRITING, SheetData, SheetRow

from .chat_pane import ChatPane
from .row_list import RowList
from .session import ChatSession
from .widgets import Banner, Card, EmptyState, button, set_role, text

FIELDS = ("kind", "keyword", "memo", "title")


def _squash(s: str) -> str:
    return "".join(s.split()).lower()


class KeywordsPage(QWidget):
    save_requested = pyqtSignal(object, object)   # 고치기 전 SheetRow, 고친 SheetRow
    titles_requested = pyqtSignal(object)         # SheetRow (화면에 적힌 값)
    write_requested = pyqtSignal(object)          # SheetRow
    row_opened = pyqtSignal(object)               # SheetRow — 그 글감의 제목 대화를 보여 달라

    def __init__(self, parent=None):
        super().__init__(parent)
        self.row = SheetRow()
        self.data = SheetData([], [], {})
        self.saving = False

        self.rows = RowList("글감", [("대기", "wait", (WAIT, PICKED, "")), ("발행 대기", "ready", (READY,)),
                                    ("전체", "all", None)])
        self.rows.picked.connect(self._pick)
        self.rows.actions.addWidget(button("＋ 새 글감", slot=self.new_row))

        # ---- 편집
        self.card = Card("새 글감", " ")
        self.kind = QComboBox()
        self.kind.addItems(KINDS)
        self.keyword = QLineEdit()
        self.keyword.setPlaceholderText("검색어 그대로. 예) 유아 카시트 후기")
        self.memo = QPlainTextEdit()
        self.memo.setPlaceholderText("비워도 됩니다. 한 줄만 적어도 제목과 글이 좋아져요.\n[양식 넣기] 를 누르면 적을 항목이 나옵니다.")
        self.title = QLineEdit()
        self.title.setPlaceholderText("오른쪽에서 AI 와 정하거나 직접 적으세요")
        self.dup = Banner("amber")
        self.needs = text("", "caption", wrap=True)
        form = QFormLayout()
        form.setSpacing(8)
        form.addRow("형식", self.kind)
        form.addRow("키워드", self.keyword)
        memo_head = QHBoxLayout()
        memo_head.addWidget(text("내 메모", "h3"))
        memo_head.addStretch()
        self.form_btn = button("양식 넣기", tip="시트의 '메모 양식' 을 넣습니다 (메모가 비어 있을 때)", slot=self._insert_form)
        memo_head.addWidget(self.form_btn)
        b = self.card.body
        b.addLayout(form)
        b.addWidget(self.dup)
        b.addLayout(memo_head)
        b.addWidget(self.needs)
        b.addWidget(self.memo, 1)
        b.addWidget(text("글 제목", "h3"))
        b.addWidget(self.title)
        self.save_btn = button("시트에 저장", "primary", slot=self._save)
        self.write_btn = button("✍️ 이 글감으로 글쓰기", slot=self._write)
        foot = QHBoxLayout()
        foot.addWidget(self.save_btn)
        foot.addWidget(self.write_btn)
        foot.addStretch()
        b.addLayout(foot)
        for w in (self.keyword, self.title):
            w.textChanged.connect(self._sync)
        self.memo.textChanged.connect(self._sync)
        self.kind.currentTextChanged.connect(self._sync)

        # ---- AI 와 제목
        empty = EmptyState("💬", "AI 와 제목 정하기", "키워드(와 메모)를 적고 버튼을 누르면 제목 후보 5개를 가져옵니다.\n"
                                                  "마음에 안 들면 평소 말투로 이야기하세요.").finish()
        self.pane = ChatPane(empty, "예) 3번이 좋은데 더 짧게 / 아이가 처음엔 싫어했다는 얘기를 넣어 줘")
        self.ask_btn = button("✨ 제목 후보 받기", "primary", slot=lambda: self.titles_requested.emit(self.edited()))
        self.choices = QHBoxLayout()            # 후보 전문은 대화에 있다. 여기는 번호만 두어 대화를 가리지 않는다
        self.choices.setSpacing(4)
        self.choices_label = text("제목 고르기", "muted")
        quick = QHBoxLayout()
        quick.setSpacing(6)
        quick.addWidget(self.choices_label)
        quick.addLayout(self.choices)
        quick.addWidget(self.ask_btn, 1)
        self.pane.quick.addLayout(quick)

        split = QSplitter()
        for w, size in ((self.rows, 330), (self.card, 480), (self.pane, 560)):
            split.addWidget(w)
            split.setStretchFactor(split.count() - 1, size)
        split.setSizes([330, 480, 560])
        split.setChildrenCollapsible(False)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.addWidget(split)
        self._load(SheetRow(kind=KINDS[0]))

    # ---- 데이터 ---------------------------------------------------
    def set_data(self, data: SheetData) -> None:
        self.data = data
        self.rows.set_rows(data.rows)
        fresh = next((r for r in data.rows if r.key and r.key == self.row.key), None)
        if fresh and not self.dirty():
            self._load(fresh)
        self._sync()

    def edited(self) -> SheetRow:
        return replace(self.row, kind=self.kind.currentText(), keyword=self.keyword.text().strip(),
                       memo=self.memo.toPlainText(), title=self.title.text().strip())

    def dirty(self) -> bool:
        now = self.edited()
        if not self.row.key:    # 새 글감은 적은 것이 있을 때만
            return bool(now.keyword or now.memo.strip() or now.title)
        return any(getattr(now, f) != getattr(self.row, f) for f in FIELDS)

    def saved(self, row: SheetRow, old: str = "") -> None:
        """저장 성공. 그사이 화면에서 더 고친 것은 그대로 둔다."""
        self.saving = False
        same = self.row.key in ("", old, row.key)
        if same:
            self.row = row
            self._head()
        self.rows.reveal(row)
        self._sync()

    def save_failed(self) -> None:
        self.saving = False
        self._sync()

    # ---- 화면 -----------------------------------------------------
    def _load(self, row: SheetRow) -> None:
        self.row = row
        widgets = (self.kind, self.keyword, self.memo, self.title)
        for w in widgets:
            w.blockSignals(True)
        if self.kind.findText(row.kind) < 0:    # 시트에 형식이 비어 있으면 빈 칸으로 보여 준다
            self.kind.addItem(row.kind)
        self.kind.setCurrentIndex(self.kind.findText(row.kind))
        self.keyword.setText(row.keyword)
        self.memo.setPlainText(row.memo)
        self.title.setText(row.title)
        for w in widgets:
            w.blockSignals(False)
        self._head()
        self.rows.select(row.key)
        self.row_opened.emit(row)
        self._sync()

    def _head(self) -> None:
        r = self.row
        info = " · ".join(x for x in (r.status, r.volume and f"월 검색량 {r.volume}", r.reason) if x)
        self.card.set_title(r.key if r.key else "새 글감", info if r.key else "저장하면 시트에 '대기' 로 들어갑니다.")
        self.needs.setText(f"있으면 좋은 것: {r.needs}" if r.needs else "")
        self.needs.setVisible(bool(r.needs))

    def show_session(self, session: ChatSession | None) -> None:
        self.pane.show_session(session)
        self._sync()

    def _sync(self, *_a) -> None:
        now, busy = self.edited(), bool(self.pane.session and self.pane.session.busy)
        self.save_btn.setEnabled(not self.saving and bool(now.keyword) and self.dirty())
        self.save_btn.setText("저장하는 중…" if self.saving else "시트에 저장")
        can_write = self.row.key and self.row.status in (WAIT, PICKED, WRITING, "")
        self.write_btn.setVisible(bool(can_write))
        self.write_btn.setEnabled(not self.saving and bool(now.title))
        self.write_btn.setToolTip("" if now.title else "제목을 먼저 정해 주세요")
        self.ask_btn.setEnabled(bool(now.keyword and now.kind) and not busy and not self.saving)
        self.ask_btn.setText("🔄 지금 키워드·메모로 다시 받기" if self.pane.session else "✨ 제목 후보 받기")
        set_role(self.ask_btn, "" if self.pane.session or now.title else "primary")
        set_role(self.write_btn, "primary" if now.title and not self.dirty() else "")
        self.form_btn.setEnabled(not now.memo.strip() and now.kind in self.data.forms)
        same = [r for r in self.data.rows if r.key != self.row.key and now.keyword and _squash(r.keyword) == _squash(now.keyword)]
        self.dup.show_text(f"같은 키워드가 이미 있어요: {same[0].keyword} ({same[0].status or '상태 없음'})" if same else "")
        self.pane.sync()
        self._fill_choices(busy)
        self.choices_label.setVisible(self.choices.count() > 0)

    def _fill_choices(self, busy: bool) -> None:
        while self.choices.count():
            w = self.choices.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        if busy or not self.pane.session:
            return
        answers = [m.content for m in self.pane.session.conv.messages if m.role == "assistant"]
        found_titles = next((found for a in reversed(answers) if (found := parse_titles(a))), [])
        for n, t in enumerate(found_titles, 1):
            b = button(f"{n}번", "chip", f"{t}\n(누르면 글 제목 칸에 들어갑니다)", lambda _c, t=t: self.title.setText(t))
            b.setCheckable(True)
            b.setChecked(t == self.title.text().strip())
            self.choices.addWidget(b)

    # ---- 동작 -----------------------------------------------------
    def confirm_leave(self) -> bool:
        """저장하지 않은 내용이 있으면 묻는다. 떠나도 되면 True."""
        if self.saving:
            return False
        if not self.dirty():
            return True
        return QMessageBox.question(self, "저장하지 않은 내용", "적은 내용을 시트에 저장하지 않았습니다. 버리고 넘어갈까요?",
                                    QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                                    QMessageBox.StandardButton.Cancel) == QMessageBox.StandardButton.Discard

    def _pick(self, row: SheetRow) -> None:
        if row.key == self.row.key:
            return
        if self.confirm_leave():
            self._load(row)
        else:
            self.rows.select(self.row.key)

    def new_row(self) -> None:
        if self.confirm_leave():
            self._load(SheetRow(kind=KINDS[0]))
            self.keyword.setFocus()

    def _insert_form(self) -> None:
        self.memo.setPlainText(self.data.forms.get(self.kind.currentText(), ""))

    def _save(self) -> None:
        self.saving = True
        self._sync()
        self.save_requested.emit(self.row, self.edited())

    def _write(self) -> None:
        if self.dirty():
            QMessageBox.information(self, "먼저 저장", "고친 내용을 [시트에 저장] 한 뒤 글쓰기를 시작해 주세요.")
            return
        self.write_requested.emit(self.row)
