"""설정의 'Claude 로그인' 탭: 상태 확인, 로그인, 다시 로그인, 로그아웃.

비밀번호 입력칸은 두지 않는다. Claude 구독 로그인은 공식 로그인 페이지(브라우저)에서만 할 수 있고,
앱이 비밀번호를 받으면 보안상 위험하다. 이메일은 로그인 페이지에 미리 채우는 용도로만 쓴다.
로그인·로그아웃은 [저장] 과 상관없이 누르는 즉시 적용된다.
"""
from __future__ import annotations

import re

from PyQt6.QtCore import QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QHBoxLayout, QLineEdit, QMessageBox, QVBoxLayout, QWidget

from core.auth import AuthChecker, AuthStatus, LoginProcess, logout
from core.cli_locator import ClaudeNotFoundError, locate_claude
from core.settings import AppSettings

from .widgets import Banner, button, set_role, text

URL_RE = re.compile(r"https://\S+")


class AccountPanel(QWidget):
    changed = pyqtSignal(object)        # AuthStatus — 확인할 때마다

    def __init__(self, settings: AppSettings, claude_path, expired: bool, parent=None):
        """claude_path: 지금 설정 칸에 적힌 Claude 경로를 돌려주는 함수."""
        super().__init__(parent)
        self.settings, self._path, self.expired = settings, claude_path, expired
        self.status: AuthStatus | None = None
        self._login: LoginProcess | None = None
        self._checking = False
        self._url = ""
        self._poll = QTimer(self, interval=3000)
        self._poll.timeout.connect(self.check)

        self.state = Banner("blue")
        self.email = QLineEdit(settings.last_email)
        self.email.setPlaceholderText("Claude 계정 이메일 (선택)")
        self.login_btn = button("🔐 브라우저로 로그인", "primary", slot=self._start_login)
        self.logout_btn = button("로그아웃", slot=self._logout)
        self.check_btn = button("다시 확인", slot=self._recheck)
        self.url_btn = button("로그인 페이지 다시 열기", slot=lambda: QDesktopServices.openUrl(QUrl(self._url)))
        self.url_btn.hide()
        row = QHBoxLayout()
        row.addWidget(self.login_btn)
        row.addWidget(self.logout_btn)
        row.addWidget(self.check_btn)
        row.addStretch()
        lay = QVBoxLayout(self)
        lay.addWidget(text("AI 로 글을 고칠 때만 필요합니다. 글 보기·열기·이미지 받기·발행 완료는 로그인 없이 됩니다.", "muted", wrap=True))
        lay.addWidget(self.state)
        lay.addWidget(self.email)
        lay.addLayout(row)
        lay.addWidget(self.url_btn)
        lay.addWidget(text("비밀번호는 이 앱에 입력하지 않습니다. 버튼을 누르면 Claude 공식 로그인 페이지가 열립니다.\n"
                           "'Claude 구독(Pro/Max)' 계정으로, 본인 계정으로 로그인하세요. 터미널의 Claude Code 도 같은 로그인을 씁니다. 로그인·로그아웃은 누르는 즉시 적용됩니다.",
                           "caption", wrap=True))
        lay.addStretch()
        QTimer.singleShot(0, self.check)

    def _command(self):
        try:
            return locate_claude(self._path())
        except ClaudeNotFoundError as e:
            self.state.show_text(str(e), "red")
            return None

    def _recheck(self) -> None:
        self.state.show_text("로그인 상태를 확인하는 중…", "blue")
        self.check()

    def check(self) -> None:
        command = self._command()
        if not command or self._checking:
            return
        self._checking = True
        checker = AuthChecker(command, self)
        checker.finished.connect(self._on_status)
        checker.finished.connect(checker.deleteLater)
        checker.start()

    def _on_status(self, status: AuthStatus) -> None:
        self._checking = False
        if self._login and not status.ok:       # 브라우저에서 로그인하기를 기다리는 중
            return
        self.status = status
        if status.ok:
            self._stop()
        if status.ok and self.expired:
            self.state.show_text("로그인이 만료되었습니다. [다시 로그인] 을 눌러 주세요.", "amber")
        else:
            self.state.show_text(("✅ " if status.ok else "❌ ") + status.message.splitlines()[0],
                                 "blue" if status.ok else "amber")
        logged_in = bool(status.raw.get("loggedIn")) or status.ok
        self.login_btn.setText("🔐 다시 로그인" if logged_in else "🔐 브라우저로 로그인")
        set_role(self.login_btn, "" if status.ok and not self.expired else "primary")
        self.logout_btn.setVisible(logged_in)
        self.changed.emit(status)

    def _start_login(self) -> None:
        command = self._command()
        if not command:
            return
        if self.status and (self.status.ok or self.status.raw.get("loggedIn")):
            logout(command)                     # 만료된 정보가 남아 있으면 새로 로그인되지 않는다
        self.settings.last_email = self.email.text().strip()
        self.settings.save()
        self.login_btn.setEnabled(False)
        self.state.show_text("⏳ 브라우저에서 로그인해 주세요… (로그인하면 자동으로 넘어갑니다)", "blue")
        self._login = LoginProcess(command, self)
        self._login.output.connect(self._on_output)
        self._login.finished.connect(self._on_login_finished)
        self._login.start(self.settings.last_email)
        self.expired = False
        self._poll.start()

    def _on_output(self, output: str) -> None:
        m = URL_RE.search(output)
        if m:
            self._url = m.group(0)
            self.url_btn.show()

    def _on_login_finished(self, _ok: bool) -> None:
        self._stop()
        self.check()

    def _logout(self) -> None:
        command = self._command()
        if not command or QMessageBox.question(self, "로그아웃", "이 PC 의 Claude 에서 로그아웃할까요?\n"
                                               "터미널의 Claude Code 도 함께 로그아웃됩니다.") != QMessageBox.StandardButton.Yes:
            return
        logout(command)
        self.expired = False
        self._recheck()

    def _stop(self) -> None:
        self._poll.stop()
        login, self._login = self._login, None
        self.login_btn.setEnabled(True)
        self.url_btn.hide()
        if login:
            login.finished.disconnect()
            login.cancel()

    def close_panel(self) -> None:
        """설정 창을 닫을 때: 기다리던 로그인을 그만둔다."""
        self._stop()
