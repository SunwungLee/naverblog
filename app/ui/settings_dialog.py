"""설정 창: Claude 로그인, 구글 시트 연결, 일반(테마·모델·Claude 경로)."""
from __future__ import annotations

from PyQt6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                             QLineEdit, QTabWidget, QVBoxLayout, QWidget)

from core.settings import AppSettings
from core.sheet import SheetClient, background

from .account_panel import AccountPanel
from .widgets import button, text

ACCOUNT, SHEET, GENERAL = 0, 1, 2


class SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, blog: str, expired: bool = False, tab: int = ACCOUNT, parent=None):
        super().__init__(parent)
        self.setWindowTitle("설정")
        self.setMinimumWidth(560)
        self.settings, self.blog = settings, blog
        self._open = True
        self.finished.connect(self._closed)

        sheet = QWidget()
        sf = QFormLayout(sheet)
        sf.addRow(text("시트에 붙인 앱스 스크립트의 웹 앱 주소와 연결 키를 넣습니다. 만드는 방법은 app/README.md 에 있습니다.\n"
                       "주소와 키는 이 PC 의 app/data/secrets.json 에만 저장됩니다. (git 에 올라가지 않음)", "muted", wrap=True))
        self.url = QLineEdit(settings.sheet_url)
        self.url.setPlaceholderText("https://script.google.com/macros/s/…/exec")
        self.key = QLineEdit(settings.sheet_key)
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        sf.addRow("웹 앱 주소", self.url)
        sf.addRow("연결 키", self.key)
        self.test_btn = button("연결 확인", slot=self._test)
        self.test_result = text("", "muted", wrap=True)
        sf.addRow(self.test_btn, self.test_result)

        general = QWidget()
        gf = QFormLayout(general)
        self.theme = QComboBox()
        self.theme.addItem("밝게 (네이버 느낌)", "naver")
        self.theme.addItem("어둡게", "night")
        self.theme.setCurrentIndex(1 if settings.theme == "night" else 0)
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.addItems(["sonnet", "opus", "haiku", ""])
        self.model.setCurrentText(settings.chat_model)
        self.claude_path = QLineEdit(settings.claude_path)
        self.claude_path.setPlaceholderText("비우면 자동으로 찾습니다 (claude.cmd / claude.exe)")
        row = QHBoxLayout()
        row.addWidget(self.claude_path)
        row.addWidget(button("찾기", slot=self._browse))
        gf.addRow("테마", self.theme)
        gf.addRow("고치기 모델", self.model)
        gf.addRow("Claude 경로", row)

        self.account = AccountPanel(settings, lambda: self.claude_path.text().strip(), expired)
        self.finished.connect(lambda _r: self.account.close_panel())
        tabs = QTabWidget()
        tabs.addTab(self.account, "Claude 로그인")
        tabs.addTab(sheet, "구글 시트")
        tabs.addTab(general, "일반")
        tabs.setCurrentIndex(tab)
        self.tabs = tabs
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(button("취소", slot=self.reject))
        save = button("저장", "primary", slot=self._save)
        save.setDefault(True)
        buttons.addWidget(save)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addLayout(buttons)

    def _closed(self, *_a) -> None:
        self._open = False

    def _test(self) -> None:
        client = SheetClient(self.url.text(), self.key.text())
        self.test_btn.setEnabled(False)
        self.test_result.setText("확인하는 중…")

        def show(message: str) -> None:
            if self._open:
                self.test_btn.setEnabled(True)
                self.test_result.setText(message)
        background(lambda: client.list(self.blog),
                   lambda d: show(f"✅ 연결됐습니다. '{self.blog}' 탭 글감 {len(d.rows)}개"),
                   lambda e: show(f"❌ {e}"))

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Claude 실행 파일", "", "Claude (claude.cmd claude.exe cli.js);;모든 파일 (*)")
        if path:
            self.claude_path.setText(path)

    def _save(self) -> None:
        s = self.settings
        s.sheet_url, s.sheet_key = self.url.text().strip(), self.key.text().strip()
        s.theme = self.theme.currentData()
        s.chat_model = self.model.currentText().strip()
        s.claude_path = self.claude_path.text().strip()
        s.save()
        self.accept()
