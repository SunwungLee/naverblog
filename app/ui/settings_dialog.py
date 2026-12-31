"""설정 창: 일반(테마·Claude 경로·메인 모델), 단계별 모델, 구독 인증."""
from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                             QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                             QPushButton, QTabWidget, QVBoxLayout, QWidget)

from core.agent_models import MODEL_CHOICES, STAGES, read_agent_model, write_agent_model
from core.settings import AppSettings


def _model_combo(value: str, choices: list[str]) -> QComboBox:
    combo = QComboBox()
    combo.setEditable(True)  # 전체 모델 ID 도 직접 입력 가능
    combo.addItems(choices)
    combo.setCurrentText(value)
    return combo


class SettingsDialog(QDialog):
    recheck_auth = pyqtSignal()

    def __init__(self, settings: AppSettings, auth_message: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("설정")
        self.setMinimumWidth(520)
        self.settings = settings

        tabs = QTabWidget()

        # 일반
        general = QWidget()
        form = QFormLayout(general)
        self.theme = QComboBox()
        self.theme.addItem("다크", "dark")
        self.theme.addItem("라이트", "light")
        self.theme.setCurrentIndex(0 if settings.theme == "dark" else 1)
        form.addRow("테마", self.theme)

        self.claude_path = QLineEdit(settings.claude_path)
        self.claude_path.setPlaceholderText("비우면 자동으로 찾습니다 (claude.cmd / claude.exe)")
        browse = QPushButton("찾기")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.claude_path)
        row.addWidget(browse)
        form.addRow("Claude 경로", row)

        self.main_model = _model_combo(settings.main_model, ["", "sonnet", "opus", "haiku"])
        self.main_model.setToolTip("메인 대화(일반 대화·블로그 진행 관리·소재 추천) 모델. 비우면 Claude Code 기본값")
        form.addRow("메인 대화 모델", self.main_model)

        self.chat_guard = QCheckBox("일반 대화에서는 요청할 때만 블로그 단계를 실행")
        self.chat_guard.setChecked(settings.chat_guard)
        form.addRow("", self.chat_guard)
        tabs.addTab(general, "일반")

        # 단계별 모델
        stages = QWidget()
        sform = QFormLayout(stages)
        info = QLabel("저장하면 .claude/agents/<에이전트>.md 의 model: 줄이 바뀝니다.\n"
                      "터미널에서 claude 를 직접 실행해도 같은 모델이 적용됩니다.\n"
                      "inherit = 메인 대화 모델을 따름 · 단계 에이전트 사용량도 같은 구독 한도에서 차감됩니다.")
        info.setObjectName("muted")
        info.setWordWrap(True)
        sform.addRow(info)
        self.stage_combos: dict[str, tuple[QComboBox, str]] = {}
        for n, agent, label in STAGES:
            try:
                current = read_agent_model(agent)
            except (OSError, ValueError) as e:
                current = "inherit"
                QMessageBox.warning(self, "에이전트 파일 오류", str(e))
            combo = _model_combo(current, MODEL_CHOICES)
            self.stage_combos[agent] = (combo, current)
            sform.addRow(f"{n} {label} ({agent})", combo)
        tabs.addTab(stages, "단계별 모델")

        # 구독 인증
        auth = QWidget()
        al = QVBoxLayout(auth)
        self.auth_label = QLabel(auth_message)
        self.auth_label.setWordWrap(True)
        recheck = QPushButton("다시 확인")
        recheck.clicked.connect(self.recheck_auth)
        guide = QLabel("앱은 API 키 환경변수를 지우고 Claude 구독 로그인(claude.ai)일 때만 실행합니다.\n"
                       "claude.ai 계정 설정에서 사용량 초과 시 추가 결제 기능이 켜져 있다면 끄는 것을 권합니다.")
        guide.setObjectName("muted")
        guide.setWordWrap(True)
        al.addWidget(self.auth_label)
        al.addWidget(recheck)
        al.addWidget(guide)
        al.addStretch()
        tabs.addTab(auth, "구독 인증")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(buttons)

    def set_auth_message(self, text: str) -> None:
        self.auth_label.setText(text)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Claude 실행 파일", "", "Claude (claude.cmd claude.exe cli.js);;모든 파일 (*)")
        if path:
            self.claude_path.setText(path)

    def _save(self) -> None:
        errors = []
        for agent, (combo, before) in self.stage_combos.items():
            value = combo.currentText().strip() or "inherit"
            if value != before:
                try:
                    write_agent_model(agent, value)
                except (OSError, ValueError) as e:
                    errors.append(f"{agent}: {e}")
        if errors:
            QMessageBox.warning(self, "저장 실패", "\n".join(errors))
            return
        self.settings.theme = self.theme.currentData()
        self.settings.claude_path = self.claude_path.text().strip()
        self.settings.main_model = self.main_model.currentText().strip()
        self.settings.chat_guard = self.chat_guard.isChecked()
        self.settings.save()
        self.accept()
