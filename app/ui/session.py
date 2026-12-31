"""대화 하나의 실행 단위.

대화마다 Claude 실행기·채팅 화면·진행 패널·단계 표를 따로 가진다.
화면에 보이지 않는 대화도 실행기 신호를 받아 자기 화면을 계속 갱신하므로,
블로그 글을 쓰는 동안 다른 대화로 옮겨 새 작업을 할 수 있다.
"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QFrame, QVBoxLayout, QWidget

from core.agent_models import STAGES
from core.claude_runner import ClaudeRunner, RunRequest, RunResult
from core.cli_locator import ClaudeCommand
from core.conversation import MODE_BLOG, Conversation, ConversationStore, Message
from core.paths import OUTPUT_DIR, PROJECT_ROOT

from .activity_panel import ActivityPanel, fmt_elapsed
from .chat_view import ChatView
from .stage_stepper import StageStepper

STAGE_INFO = {agent: (n, label) for n, agent, label in STAGES}


def stage_name(agent: str) -> str:
    if agent in STAGE_INFO:
        n, label = STAGE_INFO[agent]
        return f"{n}/5 {label}"
    return agent


class ChatSession(QObject):
    state_changed = pyqtSignal(object)        # self — 실행 시작·종료
    saved = pyqtSignal(object)                # self — 대화 파일 저장됨 (목록 갱신용)
    status = pyqtSignal(object, str)          # self, 상태 표시줄 문구
    file_written = pyqtSignal(object, str)    # self, 파일 경로
    stage_done = pyqtSignal(object)           # self — 단계 하나 끝남 (결과 목록 갱신용)
    finished = pyqtSignal(object, object)     # self, RunResult

    def __init__(self, conv: Conversation, store: ConversationStore, parent: QObject | None = None):
        super().__init__(parent)
        self.conv = conv
        self.store = store
        self.starting = False                 # 인증 확인 중 (아직 실행 전)
        self.unseen = False                   # 화면에 안 보일 때 끝남 (목록에 🔔)
        self._warnings: list[str] = []
        self._waiting_first_text = False

        self.folder: Path | None = None       # 이 글의 output 폴더 (조사 자료로 시작했거나 파일을 저장하면 알게 됨)
        ref_folder = conv.research_ref.get("folder") if conv.research_ref else ""
        if ref_folder and (PROJECT_ROOT / ref_folder).is_dir():
            self.folder = PROJECT_ROOT / ref_folder

        self.chat = ChatView()
        self.chat.setAcceptDrops(False)  # 파일 드롭은 창 전체에서 받는다
        self.activity = ActivityPanel()
        self.stages = StageStepper()
        self.stages.setVisible(self.is_blog)
        self.stages.sync_from_folder(self.folder)
        chat_card = QFrame()
        chat_card.setObjectName("card")
        cl = QVBoxLayout(chat_card)
        cl.setContentsMargins(1, 1, 1, 1)
        cl.addWidget(self.chat)
        self.page = QWidget()
        lay = QVBoxLayout(self.page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self.stages)
        lay.addWidget(chat_card, 1)
        lay.addWidget(self.activity)
        self.chat.show_messages(conv.messages)

        self.runner = ClaudeRunner(self)
        r = self.runner
        r.text_delta.connect(self.chat.append_stream)
        r.text_delta.connect(self._on_text_delta)
        r.activity.connect(self._on_main_activity)
        r.session_started.connect(self._on_session_started)
        r.subagent_started.connect(self._on_stage_started)
        r.subagent_model.connect(self._on_subagent_model)
        r.subagent_activity.connect(self._on_stage_activity)
        r.subagent_progress.connect(self._on_stage_progress)
        r.subagent_finished.connect(self._on_stage_finished)
        r.file_written.connect(self._on_file_written)
        r.finished.connect(self._on_run_finished)

    # ---- 상태 -----------------------------------------------------
    @property
    def busy(self) -> bool:
        return self.starting or self.runner.is_running()

    @property
    def is_blog(self) -> bool:
        return self.conv.mode == MODE_BLOG

    def set_starting(self, starting: bool) -> None:
        self.starting = starting
        self.state_changed.emit(self)

    def dispose(self) -> None:
        self.page.setParent(None)
        self.page.deleteLater()
        self.deleteLater()

    def _on_file_written(self, path: str) -> None:
        p = Path(path)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        try:
            rel = p.resolve().relative_to(OUTPUT_DIR.resolve())
        except ValueError:
            rel = None
        if rel is not None and len(rel.parts) >= 2:
            self.folder = OUTPUT_DIR / rel.parts[0]
            self.stages.sync_from_folder(self.folder)
        self.file_written.emit(self, path)

    # ---- 실행 -----------------------------------------------------
    def start(self, command: ClaudeCommand, display: str, prompt: str, attachments: list,
              model: str, add_dirs: list[str], system_prompt: str) -> str:
        """실행 시작. 실패하면 오류 문구를 돌려준다."""
        conv = self.conv
        if not conv.messages and conv.title == "새 대화":
            conv.title = display.replace("\n", " ")[:40]
        msg = Message("user", display, attachments=[str(a.original) for a in attachments])
        conv.messages.append(msg)
        self.chat.add_message(msg)
        self.chat.begin_stream()
        self._warnings = []
        req = RunRequest(prompt=prompt, session_id=conv.session_id, model=model,
                         add_dirs=add_dirs, append_system_prompt=system_prompt)
        try:
            self.runner.start(command, req)
        except RuntimeError as e:
            self.starting = False
            self.chat.end_stream("(실행하지 못했습니다)")
            self.state_changed.emit(self)
            return str(e)
        self.starting = False
        self._waiting_first_text = True
        blog = self.is_blog
        self.activity.start("블로그 작업 중 — 단계가 끝날 때마다 아래에 기록됩니다" if blog else "Claude 응답 중",
                            blog=blog, done_stages=self.stages.done_count() if blog else 0)
        if blog:
            self.stages.setVisible(True)
            self.stages.sync_from_folder(self.folder)
        if blog and display.startswith("/blog-write"):
            self.activity.log("조사 자료로 시작합니다. 제목 → 목차 → 본문 → 검토 순서로 진행됩니다. (조사는 다시 하지 않음)")
        elif blog and display.startswith("/blog"):
            self.activity.log("작업을 시작했습니다. 조사 → 제목 → 목차 → 본문 → 검토 순서로 진행되며 몇 분 걸립니다.")
        self.status.emit(self, "Claude 응답 중…")
        self.state_changed.emit(self)
        self.save()
        return ""

    def stop(self) -> None:
        self.runner.stop()

    def save(self) -> None:
        if not self.conv.messages:
            return
        try:
            self.store.save(self.conv)
        except OSError as e:
            self.status.emit(self, f"대화 저장 실패: {e}")
            return
        self.saved.emit(self)

    # ---- 진행 표시 ------------------------------------------------
    def _on_text_delta(self, _text: str) -> None:
        if self._waiting_first_text:
            self._waiting_first_text = False
            self.activity.set_current("✍️ 답변을 쓰는 중…")

    def _on_main_activity(self, text: str) -> None:
        self.activity.set_current(text)
        self.activity.log(f"🤖 {text}")

    def _on_session_started(self, session_id: str, model: str) -> None:
        if session_id and not self.conv.session_id:
            self.conv.session_id = session_id
        self.status.emit(self, f"Claude 응답 중… (메인 모델: {model})")

    def _on_stage_started(self, agent: str, desc: str) -> None:
        self.stages.stage_started(agent)
        name = stage_name(agent)
        self.activity.set_title(f"{name} 단계 진행 중")
        self.activity.set_current(desc or "단계를 시작했습니다")
        self.activity.log(f"▶ {name} 시작" + (f" — {desc}" if desc else ""))

    def _on_subagent_model(self, agent: str, model: str) -> None:
        if not self.stages.stage_model(agent, model):
            self._warnings.append(f"⚠️ {agent} 단계가 설정과 다른 모델({model})로 실행되었습니다.")

    def _on_stage_activity(self, agent: str, text: str) -> None:
        line = f"{stage_name(agent)} · {text}"
        self.activity.set_current(line)
        self.activity.log("   " + line)

    def _on_stage_progress(self, agent: str, tool_uses: int, summary: str) -> None:
        line = f"{stage_name(agent)} · 작업 {tool_uses}회"
        self.activity.set_current(line + (f" · {summary}" if summary else ""))

    def _on_stage_finished(self, agent: str, is_error: bool) -> None:
        took = self.stages.stage_finished(agent, is_error)
        self.activity.set_done_stages(self.stages.done_count())
        mark = "❌" if is_error else "✅"
        self.activity.log(f"{mark} {stage_name(agent)} {'오류' if is_error else '완료'} ({fmt_elapsed(took)})")
        self.stage_done.emit(self)

    # ---- 결과 -----------------------------------------------------
    def _on_run_finished(self, result: RunResult) -> None:
        if result.session_id:
            self.conv.session_id = result.session_id
        meta = {"model": result.model, "duration_ms": result.duration_ms, "stopped": result.stopped,
                "stages": result.stages}
        if result.is_error:
            meta["error"] = result.error
        self.conv.messages.append(Message("assistant", result.text, meta=meta))
        self.chat.end_stream(result.text or "(응답 없음)", footer=ChatView.footer_for(meta))
        for w in self._warnings:
            note = Message("notice", w)
            self.conv.messages.append(note)
            self.chat.add_message(note)
        self.stages.stop_running_stages()
        state = "⏹ 중지됨" if result.stopped else ("❌ 오류" if result.is_error else "✅ 완료")
        self.activity.finish(state)
        self.status.emit(self, state)
        self.save()
        self.state_changed.emit(self)
        self.finished.emit(self, result)
