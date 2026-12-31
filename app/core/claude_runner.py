"""Claude Code CLI 를 QProcess 로 실행하고 응답을 실시간으로 전달한다.

- 질문은 명령줄 인자가 아닌 표준 입력으로 넘긴다. (특수문자·긴 글 안전)
- 이어지는 대화는 `--resume <session_id>` 로 처리한다.
- 중지하면 하위 프로세스까지 모두 종료한다. (taskkill /T)
- init 이벤트에서 API 키가 감지되면 즉시 중단한다. (구독 요금 보호)
"""
from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, pyqtSignal

from .auth import build_subscription_env
from .cli_locator import ClaudeCommand
from .paths import GUARD_SCRIPT, GUARD_SETTINGS, PROJECT_ROOT
from .stream_parser import StreamParser

MAX_STDERR = 20_000
# .claude/settings.json 의 허용 범위 중 앱에 필요한 것. 이 폴더에서 claude 를 직접 켜 본 적이 없으면(신뢰 확인 전)
# 프로젝트 설정의 허용 규칙이 무시되어 초안을 저장하지 못하므로, 실행할 때 직접 넘긴다.
ALLOWED_TOOLS = ("WebSearch", "WebFetch", "Read(./**)", "Edit(./output/**)",
                 "Bash(python tools/fetch_source.py:*)", "Bash(python tools/check_post.py:*)")
# 연결 키가 든 파일은 읽지 못하게 한다. 조사 중 연 웹페이지의 지시에 속아도 키가 새지 않게.
DENIED_TOOLS = ("Read(./app/data/secrets.json)", "Read(./app/data/settings.json)",
                "Grep", "PowerShell")


def guard_settings() -> str:
    """터미널 명령 검사(bash_guard.py)를 거는 설정 파일을 만들고 경로를 돌려준다. 검사가 실패하면 명령을 막는다."""
    python = "python" if getattr(sys, "frozen", False) else Path(sys.executable).as_posix()
    hook = {"type": "command", "command": f'"{python}" "{GUARD_SCRIPT.as_posix()}" || exit 2'}
    GUARD_SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    GUARD_SETTINGS.write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [hook]}]}},
                                         ensure_ascii=False), encoding="utf-8")
    return str(GUARD_SETTINGS)


@dataclass
class RunRequest:
    prompt: str
    session_id: str = ""            # 이어서 대화할 Claude 세션 ID (없으면 새 세션)
    model: str = ""                 # 메인 대화 모델 (빈 값이면 Claude 기본값)


@dataclass
class RunResult:
    text: str = ""
    session_id: str = ""
    model: str = ""
    is_error: bool = False
    error: str = ""
    stopped: bool = False
    duration_ms: int = 0


def build_args(command: ClaudeCommand, req: RunRequest) -> list[str]:
    args = [*command.prefix_args, "-p",
            "--output-format", "stream-json", "--verbose", "--include-partial-messages",
            "--permission-mode", "default", "--allowedTools", ",".join(ALLOWED_TOOLS),
            "--disallowedTools", ",".join(DENIED_TOOLS),
            "--settings", guard_settings()]
    if req.model:
        args += ["--model", req.model]
    if req.session_id:
        args += ["--resume", req.session_id]
    return args


class ClaudeRunner(QObject):
    text_delta = pyqtSignal(str)                  # 응답 글자 조각 (스트리밍)
    message_break = pyqtSignal()                  # 메인 응답의 새 메시지 시작 (도구 사용 뒤 이어지는 답변 등)
    session_started = pyqtSignal(str, str)        # session_id, model
    activity = pyqtSignal(str)                    # 메인 Claude 의 도구 사용 한 줄 (예: "🔎 웹 검색: …")
    subagent_started = pyqtSignal(str, str)       # agent, description
    subagent_model = pyqtSignal(str, str)         # agent, 실제 모델 ID
    subagent_activity = pyqtSignal(str, str)      # agent, 도구 사용 한 줄
    subagent_progress = pyqtSignal(str, int, str) # agent, 지금까지 도구 사용 횟수, 요약
    file_written = pyqtSignal(str)                # Claude 가 저장·수정한 파일 경로
    subagent_finished = pyqtSignal(str, bool)     # agent, is_error
    finished = pyqtSignal(object)                 # RunResult

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._proc: QProcess | None = None
        self._parser = StreamParser()
        self._buf = b""
        self._stderr = b""
        self._result = RunResult()
        self._streamed: list[str] = []
        self._fallback_text: list[str] = []
        self._prompt = b""

    # ---- 공개 API -------------------------------------------------
    def is_running(self) -> bool:
        return self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning

    def start(self, command: ClaudeCommand, req: RunRequest) -> None:
        if self.is_running():
            raise RuntimeError("이미 실행 중입니다.")
        self._parser = StreamParser()
        self._buf = self._stderr = b""
        self._result = RunResult(session_id=req.session_id)
        self._streamed, self._fallback_text = [], []
        self._prompt = req.prompt.encode("utf-8")

        proc = QProcess(self)
        proc.setWorkingDirectory(str(PROJECT_ROOT))
        proc.setProcessEnvironment(build_subscription_env())
        proc.readyReadStandardOutput.connect(self._on_stdout)
        proc.readyReadStandardError.connect(self._on_stderr)
        proc.started.connect(self._on_started)
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)
        self._proc = proc
        proc.start(command.program, build_args(command, req))

    def stop(self) -> None:
        """응답 중지. node 하위 프로세스가 남지 않도록 프로세스 트리 전체를 끈다."""
        if not self.is_running():
            return
        self._result.stopped = True
        self._kill_tree()

    # ---- 내부 처리 ------------------------------------------------
    def _kill_tree(self) -> None:
        pid = self._proc.processId()
        if sys.platform == "win32" and pid:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        if self.is_running():
            self._proc.kill()

    def _on_started(self) -> None:
        self._proc.write(self._prompt)
        self._proc.closeWriteChannel()

    def _on_stdout(self) -> None:
        self._buf += bytes(self._proc.readAllStandardOutput())
        *lines, self._buf = self._buf.split(b"\n")
        for raw in lines:
            self._handle_line(raw.decode("utf-8", "replace"))

    def _on_stderr(self) -> None:
        self._stderr = (self._stderr + bytes(self._proc.readAllStandardError()))[-MAX_STDERR:]

    def _handle_line(self, line: str) -> None:
        for ev in self._parser.feed(line):
            d = ev.data
            if ev.kind == "init":
                self._result.session_id = d["session_id"] or self._result.session_id
                self._result.model = d["model"]
                if d["api_key_source"] not in (None, "", "none"):
                    self._result.is_error = True
                    self._result.error = (f"API 키({d['api_key_source']})로 실행되려 해서 중단했습니다. "
                                          "구독 요금으로만 실행하도록 막혀 있습니다.")
                    self._kill_tree()
                    return
                self.session_started.emit(self._result.session_id, d["model"])
            elif ev.kind == "message_start":
                if self._streamed:
                    self._streamed.append("\n\n")
                    self.text_delta.emit("\n\n")
                self.message_break.emit()
            elif ev.kind == "text_delta":
                self._streamed.append(d["text"])
                self.text_delta.emit(d["text"])
            elif ev.kind == "assistant_text":
                self._fallback_text.append(d["text"])
            elif ev.kind == "tool_use":
                self.activity.emit(d["text"])
                self._emit_file(d["name"], d["input"])
            elif ev.kind == "subagent_start":
                self.subagent_started.emit(d["agent"], d["description"])
            elif ev.kind == "subagent_model":
                self.subagent_model.emit(d["agent"], d["model"])
            elif ev.kind == "subagent_tool":
                self.subagent_activity.emit(d["agent"], d["text"])
                self._emit_file(d["name"], d["input"])
            elif ev.kind == "subagent_progress":
                self.subagent_progress.emit(d["agent"], d["tool_uses"], d["summary"] or d["last_tool"])
            elif ev.kind == "subagent_done":
                self.subagent_finished.emit(d["agent"], d["is_error"])
            elif ev.kind == "result":
                self._result.session_id = d["session_id"] or self._result.session_id
                self._result.duration_ms = d["duration_ms"]
                if d["is_error"]:
                    self._result.is_error = True
                    self._result.error = d["text"] or "Claude 가 오류로 끝났습니다."
                elif d["text"]:
                    self._result.text = d["text"]

    def _emit_file(self, tool: str, inp: dict) -> None:
        if tool in ("Write", "Edit") and inp.get("file_path"):
            self.file_written.emit(inp["file_path"])

    def _on_error(self, err: QProcess.ProcessError) -> None:
        if err == QProcess.ProcessError.FailedToStart:
            self._result.is_error = True
            self._result.error = "Claude Code 를 실행하지 못했습니다. [설정]에서 Claude 경로를 확인하세요."
            self._finish()

    def _on_finished(self, exit_code: int, _status) -> None:
        if self._buf:
            self._handle_line(self._buf.decode("utf-8", "replace"))
            self._buf = b""
        streamed = "".join(self._streamed).strip()
        # 화면에 실시간으로 보인 내용을 우선 저장한다. (최종 result 는 마지막 메시지만 담는다)
        self._result.text = streamed or self._result.text or "\n\n".join(self._fallback_text)
        if exit_code != 0 and not self._result.stopped and not self._result.is_error:
            self._result.is_error = True
            err = self._stderr.decode("utf-8", "replace").strip()
            self._result.error = err[-2000:] or f"Claude Code 가 비정상 종료했습니다 (코드 {exit_code})."
        self._finish()

    def _finish(self) -> None:
        result, self._result = self._result, RunResult()
        proc, self._proc = self._proc, None
        if proc:
            proc.deleteLater()
        self.finished.emit(result)
