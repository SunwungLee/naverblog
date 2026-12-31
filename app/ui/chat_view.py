"""대화 표시 화면.

QTextBrowser 문서에 메시지를 차례로 붙인다. 스트리밍 중에는 마지막 답변 부분만
지우고 다시 그리며, 다시 그리는 횟수는 타이머로 제한해 긴 답변에서도 화면이 끊기지 않게 한다.
"""
from __future__ import annotations

import html

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QTextCursor, QTextDocument, QTextDocumentFragment
from PyQt6.QtWidgets import QTextBrowser

from core.conversation import Message

from .themes import ROLE_COLORS

LABELS = {"user": "🧑 나", "assistant": "🤖 Claude", "notice": "ℹ️ 안내"}
RENDER_INTERVAL_MS = 80


class ChatView(QTextBrowser):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("chat")
        self.setOpenExternalLinks(True)
        self.setPlaceholderText("왼쪽 [조사 자료]에서 글감을 고르면 글을 시작할 수 있어요.\n"
                                "궁금한 점은 아래 입력창에 바로 물어봐도 됩니다.")
        self._stream_start: int | None = None
        self._stream_text = ""
        self._render_timer = QTimer(self, singleShot=True, interval=RENDER_INTERVAL_MS)
        self._render_timer.timeout.connect(self._render_stream)

    # ---- 전체 표시 ------------------------------------------------
    def show_messages(self, messages: list[Message]) -> None:
        self.clear()
        self._stream_start = None
        for m in messages:
            self.add_message(m)
        self._scroll_to_bottom()

    def add_message(self, msg: Message) -> None:
        cursor = self._end_cursor()
        self._insert_header(cursor, msg.role, msg.timestamp)
        if msg.role == "assistant":
            cursor.insertBlock()
            self._insert_markdown(cursor, msg.content or "(빈 응답)")
            footer = self.footer_for(msg.meta)
            if footer:
                self._insert_small(cursor, footer)
        else:
            self._insert_plain(cursor, msg.content, ROLE_COLORS["notice"] if msg.role == "notice" else None)
            for a in msg.attachments:
                self._insert_small(cursor, f"📎 {a}")
        self._scroll_to_bottom()

    @staticmethod
    def footer_for(meta: dict) -> str:
        """답변 아래 작은 글씨: 중지·오류·모델·단계별 실제 모델."""
        parts = []
        if meta.get("stopped"):
            parts.append("⏹ 사용자가 중지한 응답")
        if meta.get("error"):
            parts.append(f"❌ 오류: {meta['error']}")
        if meta.get("model"):
            parts.append(f"모델: {meta['model']}")
        if meta.get("stages"):
            parts.append("단계별 실제 모델: " + ", ".join(
                f"{k}={v.get('model', '?')}" for k, v in meta["stages"].items()))
        return " · ".join(parts)

    # ---- 스트리밍 -------------------------------------------------
    def begin_stream(self) -> None:
        cursor = self._end_cursor()
        self._insert_header(cursor, "assistant", "")
        cursor.insertBlock()
        self._stream_start = cursor.position()
        self._stream_text = ""
        cursor.insertText("…")

    def append_stream(self, text: str) -> None:
        self._stream_text += text
        if not self._render_timer.isActive():
            self._render_timer.start()

    def end_stream(self, final_text: str, footer: str = "") -> None:
        self._render_timer.stop()
        self._stream_text = final_text
        self._render_stream()
        if footer:
            self._insert_small(self._end_cursor(), footer)
        self._stream_start = None
        self._scroll_to_bottom()

    def _render_stream(self) -> None:
        if self._stream_start is None:
            return
        bar = self.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 30
        cursor = QTextCursor(self.document())
        cursor.setPosition(self._stream_start)
        cursor.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        self._insert_markdown(cursor, self._stream_text or "…")
        if at_bottom:
            self._scroll_to_bottom()

    # ---- 그리기 도우미 --------------------------------------------
    def _end_cursor(self) -> QTextCursor:
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        return cursor

    def _insert_header(self, cursor: QTextCursor, role: str, timestamp: str) -> None:
        if not self.document().isEmpty():
            cursor.insertBlock()
        t = timestamp.replace("T", " ")[:16] if timestamp else ""
        cursor.insertHtml(
            f'<br><b style="color:{ROLE_COLORS.get(role, "#888")}">{LABELS.get(role, role)}</b>'
            f'&nbsp;&nbsp;<span style="color:#888;font-size:small">{html.escape(t)}</span>')

    @staticmethod
    def _insert_markdown(cursor: QTextCursor, text: str) -> None:
        doc = QTextDocument()
        doc.setMarkdown(text)
        cursor.insertFragment(QTextDocumentFragment(doc))

    @staticmethod
    def _insert_plain(cursor: QTextCursor, text: str, color: str | None = None) -> None:
        cursor.insertBlock()
        style = f' style="color:{color}"' if color else ""
        cursor.insertHtml(f"<span{style}>{html.escape(text).replace(chr(10), '<br>')}</span>")

    @staticmethod
    def _insert_small(cursor: QTextCursor, text: str) -> None:
        cursor.insertBlock()
        cursor.insertHtml(f'<span style="color:#888;font-size:small">{html.escape(text)}</span>')

    def _scroll_to_bottom(self) -> None:
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())
