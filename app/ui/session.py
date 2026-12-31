"""대화 하나의 실행 단위: Claude 실행기 + 채팅 화면 + 진행 패널.

화면에 보이지 않는 대화도 신호를 받아 자기 화면을 갱신하므로, 글을 쓰는 동안 다른 글감을 볼 수 있다.
"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QFrame, QVBoxLayout, QWidget

from core.claude_runner import ClaudeRunner, RunRequest, RunResult
from core.cli_locator import ClaudeCommand
from core.conversation import Conversation, ConversationStore, Message
from core.paths import PROJECT_ROOT

from .activity_panel import ActivityPanel
from .chat_view import ChatView

AGENT_LABELS = {"reviewer": "검토"}


class ChatSession(QObject):
    state_changed = pyqtSignal(object)        # self — 실행 시작·종료
    status = pyqtSignal(object, str)          # self, 상태 표시줄 문구
    file_written = pyqtSignal(object)         # self
    finished = pyqtSignal(object, object)     # self, RunResult

    def __init__(self, conv: Conversation, store: ConversationStore, parent: QObject | None = None):
        super().__init__(parent)
        self.conv = conv
        self.store = store
        self.starting = False                 # 인증 확인 중 (아직 실행 전)
        self._waiting_first_text = False

        self.chat = ChatView()
        self.chat.setAcceptDrops(False)       # 파일은 입력창에 놓는다
        self.activity = ActivityPanel()
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(1, 1, 1, 1)
        cl.addWidget(self.chat)
        self.page = QWidget()
        lay = QVBoxLayout(self.page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(card, 1)
        lay.addWidget(self.activity)
        self.chat.show_messages(conv.messages)

        self.runner = r = ClaudeRunner(self)
        r.text_delta.connect(self.chat.append_stream)
        r.text_delta.connect(self._on_text_delta)
        r.activity.connect(self._on_activity)
        r.session_started.connect(self._on_session_started)
        r.subagent_started.connect(lambda a, _d: self._on_activity(f"▶ {AGENT_LABELS.get(a, a)} 시작"))
        r.subagent_activity.connect(lambda a, t: self._on_activity(f"{AGENT_LABELS.get(a, a)} · {t}"))
        r.subagent_finished.connect(
            lambda a, err: self._on_activity(f"{'❌' if err else '✅'} {AGENT_LABELS.get(a, a)} {'오류' if err else '완료'}"))
        r.file_written.connect(lambda _p: self.file_written.emit(self))
        r.finished.connect(self._on_run_finished)

    # ---- 상태 -----------------------------------------------------
    @property
    def busy(self) -> bool:
        return self.starting or self.runner.is_running()

    @property
    def folder(self) -> Path | None:
        """이 글의 작업 폴더 (글쓰기 대화만). 지워졌으면 None."""
        rel = self.conv.ref.get("folder")
        path = PROJECT_ROOT / rel if rel else None
        return path if path and path.is_dir() else None

    def set_starting(self, starting: bool) -> None:
        self.starting = starting
        self.state_changed.emit(self)

    def notice(self, text: str) -> None:
        msg = Message("notice", text)
        self.conv.messages.append(msg)
        self.chat.add_message(msg)
        self.save()

    def save(self) -> None:
        if not self.conv.messages:
            return
        try:
            self.store.save(self.conv)
        except OSError as e:
            self.status.emit(self, f"대화 저장 실패: {e}")

    # ---- 실행 -----------------------------------------------------
    def start(self, command: ClaudeCommand, display: str, prompt: str, attachments: list,
              model: str, add_dirs: list[str]) -> str:
        """실행 시작. 실패하면 오류 문구를 돌려준다."""
        msg = Message("user", display, attachments=[str(a.original) for a in attachments])
        self.conv.messages.append(msg)
        self.chat.add_message(msg)
        self.chat.begin_stream()
        try:
            self.runner.start(command, RunRequest(prompt=prompt, session_id=self.conv.session_id,
                                                  model=model, add_dirs=add_dirs))
        except RuntimeError as e:
            self.starting = False
            self.chat.end_stream("(실행하지 못했습니다)")
            self.state_changed.emit(self)
            return str(e)
        self.starting = False
        self._waiting_first_text = True
        self.activity.start("AI 가 일하는 중")
        self.save()
        self.state_changed.emit(self)
        return ""

    def stop(self) -> None:
        self.runner.stop()

    # ---- 진행 표시 ------------------------------------------------
    def _on_text_delta(self, _text: str) -> None:
        if self._waiting_first_text:
            self._waiting_first_text = False
            self.activity.set_current("✍️ 답변을 쓰는 중…")

    def _on_activity(self, text: str) -> None:
        self.activity.set_current(text)
        self.activity.log(text)

    def _on_session_started(self, session_id: str, model: str) -> None:
        self.conv.session_id = session_id or self.conv.session_id
        self.status.emit(self, f"AI 응답 중… (모델: {model})")

    def _on_run_finished(self, result: RunResult) -> None:
        self.starting = False
        self.conv.session_id = result.session_id or self.conv.session_id
        meta = {"model": result.model, "duration_ms": result.duration_ms, "stopped": result.stopped}
        if result.is_error:
            meta["error"] = result.error
        self.conv.messages.append(Message("assistant", result.text, meta=meta))
        self.chat.end_stream(result.text or "(응답 없음)", footer=ChatView.footer_for(meta))
        state = "⏹ 중지됨" if result.stopped else ("❌ 오류" if result.is_error else "✅ 완료")
        self.activity.finish(state)
        self.status.emit(self, state)
        self.save()
        self.state_changed.emit(self)
        self.finished.emit(self, result)
