"""글 목록 한 줄의 모양: 굵은 제목, 그 아래 흐린 글감·완성일, 오른쪽에 점수(또는 상태)."""
from __future__ import annotations

from datetime import date

from PyQt6.QtCore import QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PyQt6.QtWidgets import QStyle, QStyledItemDelegate

from core.sheet import READY, WRITING, SheetRow

from . import themes

PAD_X, PAD_Y, GAP, LINES = 16, 12, 5, 3      # 제목은 좁을 때 세 줄까지
WRAP = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)


def _day(value: str) -> str:
    try:
        d = date.fromisoformat(value[:10])
    except ValueError:
        return value
    return f"{d.month}월 {d.day}일"


def subtitle(r: SheetRow) -> str:
    parts = [r.keyword if r.title else "", _day(r.done_at) if r.status == READY and r.done_at else ""]
    return "  ·  ".join(p for p in parts if p)


def _badge(r: SheetRow) -> tuple[str, str, str]:
    """(글자, 바탕색 이름, 글자색 이름)"""
    if r.status != READY:
        return (r.status, "blue_bg", "blue_fg") if r.status == WRITING else (r.status, "warn_bg", "warn_fg")
    return (f"{r.score}점" if r.score else "", "gray_bg", "text")


class PostDelegate(QStyledItemDelegate):
    @staticmethod
    def _fonts(base: QFont) -> tuple[QFont, QFont]:
        title, small = QFont(base), QFont(base)
        title.setPointSizeF(base.pointSizeF() + 1.5)
        title.setWeight(QFont.Weight.Bold)
        small.setPointSizeF(base.pointSizeF() - 0.5)
        return title, small

    def _measure(self, r: SheetRow, base: QFont, width: int) -> tuple[int, int, int]:
        """(글자 폭, 제목 높이, 배지 폭)"""
        title, small = self._fonts(base)
        label = _badge(r)[0]
        badge = QFontMetrics(small).horizontalAdvance(label) + 20 if label else 0
        room = max(60, width - PAD_X * 2 - (badge + 14 if badge else 0))
        fm = QFontMetrics(title)
        need = fm.boundingRect(QRect(0, 0, room, 10000), WRAP, r.title or r.keyword).height()
        return room, min(need, fm.lineSpacing() * LINES), badge

    def sizeHint(self, option, index) -> QSize:
        r = index.data(Qt.ItemDataRole.UserRole)
        width = option.widget.viewport().width()
        _room, height, _badge_w = self._measure(r, option.font, width)
        if subtitle(r):
            height += GAP + QFontMetrics(self._fonts(option.font)[1]).lineSpacing()
        return QSize(0, height + PAD_Y * 2)

    def paint(self, p: QPainter, option, index) -> None:
        r, c, box = index.data(Qt.ItemDataRole.UserRole), themes.current(), option.rect
        title, small = self._fonts(option.font)
        room, height, badge_w = self._measure(r, option.font, box.width())
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        if selected or option.state & QStyle.StateFlag.State_MouseOver:
            p.setBrush(QColor(c["accent_soft"] if selected else c["hover"]))
            p.drawRoundedRect(QRectF(box).adjusted(0, 1, 0, -2), 8, 8)
        if selected:
            p.setBrush(QColor(themes.ACCENT))
            p.drawRoundedRect(QRectF(box.left(), box.top() + 10, 4, box.height() - 21), 2, 2)
        else:
            p.fillRect(QRect(box.left() + PAD_X, box.bottom(), box.width() - PAD_X * 2, 1), QColor(c["border"]))

        x, y = box.left() + PAD_X, box.top() + PAD_Y
        p.setFont(title)
        p.setPen(QColor(c["text"]))
        p.drawText(QRect(x, y, room, height), WRAP, r.title or r.keyword)
        p.setFont(small)
        fm = QFontMetrics(small)
        p.setPen(QColor(c["muted"]))
        line = fm.elidedText(subtitle(r), Qt.TextElideMode.ElideRight, room)
        p.drawText(QRect(x, y + height + GAP, room, fm.lineSpacing()), int(Qt.AlignmentFlag.AlignLeft), line)

        label, bg, fg = _badge(r)
        if label:
            h = fm.height() + 6
            pill = QRectF(box.right() - PAD_X - badge_w, box.center().y() - h / 2, badge_w, h)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c[bg]))
            p.drawRoundedRect(pill, h / 2, h / 2)
            p.setPen(QColor(c[fg]))
            p.drawText(pill, int(Qt.AlignmentFlag.AlignCenter), label)
        p.restore()
