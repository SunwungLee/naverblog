"""구독 요금으로만 실행되게 하는 장치.

1) 실행 환경에서 API 키·외부 클라우드 관련 환경변수를 지운다. (build_subscription_env)
2) `claude auth status` 결과로 Claude 구독 로그인인지 확인한다. (evaluate_auth_status)
3) 실행 중에는 claude_runner 가 init 이벤트의 apiKeySource 를 다시 확인해, API 키가 보이면 즉시 중단한다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from PyQt6.QtCore import QObject, QProcess, QProcessEnvironment, pyqtSignal

from .cli_locator import ClaudeCommand
from .paths import PROJECT_ROOT

# 이 값들이 있으면 구독 대신 API·외부 클라우드 요금으로 실행될 수 있다.
BLOCKED_ENV_VARS = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
    "ANTHROPIC_BEDROCK_BASE_URL",
    "ANTHROPIC_VERTEX_PROJECT_ID",
)

LOGIN_GUIDE = "터미널에서 claude 를 실행하고 /login → 'Claude account with subscription' 으로 로그인하세요."


def is_auth_error(message: str) -> bool:
    """로그인이 만료돼 실행이 실패했는지. `auth status` 는 만료돼도 로그인됨으로 나올 수 있다."""
    low = message.lower()
    return any(x in low for x in ("failed to authenticate", "oauth session expired", "oauth token", "authentication_error",
                                  "please run /login"))


def logout(command: ClaudeCommand) -> None:
    """만료된 로그인 정보를 지운다. 그래야 로그인 창이 새로 로그인하게 한다."""
    proc = QProcess()
    proc.setWorkingDirectory(str(PROJECT_ROOT))
    proc.setProcessEnvironment(build_subscription_env())
    proc.start(command.program, [*command.prefix_args, "auth", "logout"])
    if not proc.waitForFinished(15_000):
        proc.kill()
        proc.waitForFinished(2_000)


def build_subscription_env() -> QProcessEnvironment:
    env = QProcessEnvironment.systemEnvironment()
    for name in BLOCKED_ENV_VARS:
        env.remove(name)
    return env


@dataclass
class AuthStatus:
    ok: bool
    message: str
    raw: dict = field(default_factory=dict)


def evaluate_auth_status(data: dict) -> AuthStatus:
    """`claude auth status` JSON 을 보고 구독 로그인인지 판정한다."""
    if not data.get("loggedIn"):
        return AuthStatus(False, "Claude 에 로그인되어 있지 않습니다.\n" + LOGIN_GUIDE, data)
    if data.get("apiProvider", "firstParty") != "firstParty":
        return AuthStatus(False, f"외부 클라우드({data.get('apiProvider')})로 연결되어 있습니다. 구독 요금이 아닙니다.", data)
    if data.get("apiKeySource"):
        return AuthStatus(False, f"API 키({data.get('apiKeySource')})가 감지되었습니다. API 요금이 청구될 수 있어 실행을 막습니다.\n"
                                 "settings.json 의 apiKeyHelper·env 설정이나 Console 로그인을 확인하세요.", data)
    if data.get("authMethod") != "claude.ai":
        return AuthStatus(False, f"구독 로그인이 아닙니다 (authMethod={data.get('authMethod')}).\n" + LOGIN_GUIDE, data)
    sub = data.get("subscriptionType") or "확인 불가"
    who = data.get("email") or ""
    return AuthStatus(True, f"구독 로그인 확인: {sub} {who}".strip(), data)


class LoginProcess(QObject):
    """`claude auth login --claudeai` 실행. 브라우저에서 공식 로그인 페이지가 열린다.

    비밀번호는 앱이 받지 않는다. (Claude 구독 로그인은 브라우저 인증 방식만 지원)
    """

    output = pyqtSignal(str)        # 안내 문구·로그인 주소
    finished = pyqtSignal(bool)     # 로그인 명령 성공 여부

    def __init__(self, command: ClaudeCommand, parent: QObject | None = None):
        super().__init__(parent)
        self._command = command
        self._proc: QProcess | None = None

    def start(self, email: str = "") -> None:
        proc = QProcess(self)
        proc.setWorkingDirectory(str(PROJECT_ROOT))
        proc.setProcessEnvironment(build_subscription_env())
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(
            lambda: self.output.emit(bytes(proc.readAllStandardOutput()).decode("utf-8", "replace")))
        proc.finished.connect(lambda code, _s: self.finished.emit(code == 0))
        proc.errorOccurred.connect(
            lambda e: self.finished.emit(False) if e == QProcess.ProcessError.FailedToStart else None)
        self._proc = proc
        args = [*self._command.prefix_args, "auth", "login", "--claudeai"]
        if email:
            args += ["--email", email]
        proc.start(self._command.program, args)

    def cancel(self) -> None:
        if self._proc and self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.kill()


class AuthChecker(QObject):
    """`claude auth status` 를 비동기로 실행한다. (UI 가 멈추지 않게)"""

    finished = pyqtSignal(object)  # AuthStatus

    def __init__(self, command: ClaudeCommand, parent: QObject | None = None):
        super().__init__(parent)
        self._command = command
        self._proc: QProcess | None = None

    def start(self) -> None:
        proc = QProcess(self)
        proc.setWorkingDirectory(str(PROJECT_ROOT))
        proc.setProcessEnvironment(build_subscription_env())
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)
        self._proc = proc
        proc.start(self._command.program, [*self._command.prefix_args, "auth", "status"])

    def _on_error(self, err: QProcess.ProcessError) -> None:
        if err == QProcess.ProcessError.FailedToStart:
            self.finished.emit(AuthStatus(False, "Claude Code 를 실행하지 못했습니다. 설치 경로를 확인하세요."))

    def _on_finished(self, *_args) -> None:
        out = bytes(self._proc.readAllStandardOutput()).decode("utf-8", "replace")
        try:
            data = json.loads(out[out.index("{"): out.rindex("}") + 1])
        except ValueError:
            self.finished.emit(AuthStatus(False, "로그인 상태를 읽지 못했습니다. Claude Code 버전을 확인하세요.\n" + out.strip()[:300]))
            return
        self.finished.emit(evaluate_auth_status(data))
