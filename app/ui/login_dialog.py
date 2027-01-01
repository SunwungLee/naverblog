"""Claude 구독 로그인 확인 → 필요하면 브라우저 로그인. AI 를 처음 쓸 때 띄운다.

비밀번호 입력칸은 두지 않는다. Claude 구독 로그인은 공식 로그인 페이지(브라우저)에서만 할 수 있고,
앱이 비밀번호를 받으면 보안상 위험하다. 이메일은 로그인 페이지에 미리 채우는 용도로만 쓴다.
"""
from __future__ import annotations

import re

from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                             QVBoxLayout)

from core.auth import AuthChecker, AuthStatus, LoginProcess
from core.cli_locator import ClaudeCommand, ClaudeNotFoundError, locate_claude
from core.settings import AppSettings

URL_RE = re.compile(r"https://\S+")


class LoginDialog(QDialog):
    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.status: AuthStatus | None = None
        self._command: ClaudeCommand | None = None
        self._login: LoginProcess | None = None
        self._checker: AuthChecker | None = None
        self._login_url = ""
        self._poll = QTimer(self, interval=3000)
        self._poll.timeout.connect(self._check)

        self.setWindowTitle("네이버 블로그 도우미 — Claude 로그인")
        self.setMinimumWidth(460)

        title = QLabel("<h2>네이버 블로그 도우미</h2>")
        self.state = QLabel("Claude 로그인 상태를 확인하는 중…")
        self.state.setWordWrap(True)

        self.email = QLineEdit(settings.last_email)
        self.email.setPlaceholderText("Claude 계정 이메일 (선택)")
        self.login_btn = QPushButton("🔐 브라우저로 로그인")
        self.login_btn.setObjectName("primary")
        self.login_btn.clicked.connect(self._start_login)
        self.open_url_btn = QPushButton("로그인 페이지 다시 열기")
        self.open_url_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self._login_url)))
        self.open_url_btn.hide()
        self.retry_btn = QPushButton("다시 확인")
        self.retry_btn.clicked.connect(self._check)

        note = QLabel("비밀번호는 이 앱에 입력하지 않습니다. 버튼을 누르면 Claude 공식 로그인 페이지가 열리고, "
                      "그곳에서 로그인하면 이 창이 자동으로 넘어갑니다.\n"
                      "반드시 'Claude 구독(Pro/Max)' 계정으로 로그인하세요. (API Console 로그인은 차단됩니다)")
        note.setObjectName("muted")
        note.setWordWrap(True)

        self.login_box = QVBoxLayout()
        self.login_box.addWidget(self.email)
        row = QHBoxLayout()
        row.addWidget(self.login_btn)
        row.addWidget(self.retry_btn)
        self.login_box.addLayout(row)
        self.login_box.addWidget(self.open_url_btn)
        self.login_box.addWidget(note)

        lay = QVBoxLayout(self)
        lay.addWidget(title, alignment=Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.state)
        lay.addLayout(self.login_box)
        self._set_login_visible(False)

        QTimer.singleShot(0, self._start)

    # ---- 흐름 -----------------------------------------------------
    def _start(self) -> None:
        try:
            self._command = locate_claude(self.settings.claude_path)
        except ClaudeNotFoundError as e:
            QMessageBox.critical(self, "Claude Code 를 찾을 수 없음", str(e))
            self.reject()
            return
        self._check()

    def _check(self) -> None:
        if not self._command or (self._checker and self._checker.property("busy")):
            return
        self._checker = AuthChecker(self._command, self)
        self._checker.setProperty("busy", True)
        self._checker.finished.connect(self._on_status)
        self._checker.start()

    def _on_status(self, status: AuthStatus) -> None:
        self._checker.setProperty("busy", False)
        self.status = status
        if status.ok:
            self._poll.stop()
            if self._login:
                self._login.cancel()
            self.state.setText("✅ " + status.message)
            QTimer.singleShot(400, self.accept)  # 확인 문구를 잠깐 보여 주고 메인 창으로
            return
        if not self._poll.isActive():
            self.state.setText("❌ " + status.message)
            self._set_login_visible(True)

    def _start_login(self) -> None:
        email = self.email.text().strip()
        self.settings.last_email = email
        self.settings.save()
        self.login_btn.setEnabled(False)
        self.state.setText("⏳ 브라우저에서 로그인해 주세요… (로그인하면 자동으로 넘어갑니다)")
        self._login = LoginProcess(self._command, self)
        self._login.output.connect(self._on_login_output)
        self._login.finished.connect(self._on_login_finished)
        self._login.start(email)
        self._poll.start()

    def _on_login_output(self, text: str) -> None:
        m = URL_RE.search(text)
        if m:
            self._login_url = m.group(0)
            self.open_url_btn.show()

    def _on_login_finished(self, ok: bool) -> None:
        self.login_btn.setEnabled(True)
        if not ok and self.status and not self.status.ok:
            self._poll.stop()
            self.state.setText("❌ 로그인이 완료되지 않았습니다. 다시 시도해 주세요.")
        self._check()

    def _set_login_visible(self, visible: bool) -> None:
        for i in range(self.login_box.count()):
            item = self.login_box.itemAt(i)
            widgets = [item.widget()] if item.widget() else [
                item.layout().itemAt(j).widget() for j in range(item.layout().count())]
            for w in widgets:
                if w is not self.open_url_btn:
                    w.setVisible(visible)

    def reject(self) -> None:
        self._poll.stop()
        if self._login:
            self._login.cancel()
        super().reject()
