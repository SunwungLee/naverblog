"""시트 글감 목록. 상태별로 걸러 보여 준다."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QListWidget, QListWidgetItem

from core.sheet import DONE, HOLD, PICKED, READY, WAIT, WRITING, SheetRow

from .widgets import Card, SegmentedControl

ICONS = {WAIT: "🟡", PICKED: "🟠", WRITING: "✍️", READY: "📦", DONE: "✅", HOLD: "⏸"}


class RowList(Card):
    picked = pyqtSignal(object)     # SheetRow

    def __init__(self, title: str, filters: list[tuple[str, str, tuple[str, ...] | None]], parent=None):
        """filters: (이름, 키, 상태들). 상태들이 None 이면 전부."""
        super().__init__(title, parent=parent, margins=12)
        self._names = {key: name for name, key, _s in filters}
        self._filters = {key: statuses for _n, key, statuses in filters}
        self._rows: list[SheetRow] = []
        self._current = ""
        self.filter = SegmentedControl([(name, key) for name, key, _s in filters], compact=True)
        self.filter.changed.connect(lambda _k: self._fill())
        row = QHBoxLayout()
        row.addWidget(self.filter)
        row.addStretch()
        self.list = QListWidget()
        self.list.setObjectName("plain")
        self.list.setWordWrap(True)
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)          # 창 폭이 바뀌면 줄바꿈을 다시 계산
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(lambda it: self.picked.emit(it.data(Qt.ItemDataRole.UserRole)))
        self.body.addLayout(row)
        self.body.addWidget(self.list, 1)

    def set_rows(self, rows: list[SheetRow]) -> None:
        self._rows = rows
        for key, statuses in self._filters.items():
            n = sum(1 for r in rows if statuses is None or r.status in statuses)
            self.filter.set_label(key, f"{self._names[key]} {n}")
        self._fill()

    def select(self, key: str) -> None:
        self._current = key
        self._mark()

    def reveal(self, row: SheetRow) -> None:
        """이 줄이 보이는 필터로 바꾸고 선택한다."""
        now = self._filters.get(self.filter.current())
        if now is not None and row.status not in now:
            for key, statuses in self._filters.items():
                if statuses is None or row.status in statuses:
                    self.filter.set_current(key)
                    break
        self._current = row.key
        self._fill()

    def _fill(self) -> None:
        statuses = self._filters.get(self.filter.current())
        self.list.clear()
        for r in self._rows:
            if statuses is not None and r.status not in statuses:
                continue
            title = r.title or "제목 아직 없음"
            item = QListWidgetItem(f"{ICONS.get(r.status, '⚪')} {r.keyword}\n{r.kind or '형식 없음'} · {title}")
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setToolTip("\n".join(x for x in (
                f"상태: {r.status or '비어 있음'}", r.reason and f"추천 이유: {r.reason}",
                r.volume and f"월 검색량: {r.volume}", r.score and f"검토 점수: {r.score}",
                r.done_at and f"완성일: {r.done_at}") if x))
            self.list.addItem(item)
        self._mark()

    def _mark(self) -> None:
        self.list.clearSelection()
        for i in range(self.list.count()):
            item = self.list.item(i)
            if self._current and item.data(Qt.ItemDataRole.UserRole).key == self._current:
                self.list.setCurrentItem(item)
                return
