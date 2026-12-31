"""글 하나의 단계 진행 표시 (① 조사 → ② 제목 → ③ 목차 → ④ 본문 → ⑤ 검토).

대화마다 하나씩 있고 화면에 안 보여도 계속 갱신된다.
모델 정보는 평소엔 숨기고 단계에 마우스를 올리면 보인다. 설정과 다른 모델이면 단계 이름이 빨갛게 바뀐다.
"""
from __future__ import annotations

import time
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from core.agent_models import STAGES, model_matches, read_agent_model

from .activity_panel import fmt_elapsed
from .widgets import repolish

# 단계별 결과 파일. 이 파일이 있으면 (예전에 끝난 단계라도) 완료로 보여 준다.
STAGE_FILES = ["01-research.md", "02-titles.md", "03-plan.md", "04-draft.md", "05-review.md"]
WAIT, RUN, DONE, ERROR, STOP = "wait", "run", "done", "error", "stop"


class _Step(QWidget):
    def __init__(self, number: int, label: str, parent=None):
        super().__init__(parent)
        self.number = number
        self.state = WAIT
        self.dot = QLabel(str(number))
        self.dot.setObjectName("stepDot")
        self.dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name = QLabel(label)
        self.name.setObjectName("stepName")
        self.note = QLabel("대기")
        self.note.setObjectName("caption")
        self.note.setMinimumWidth(self.note.fontMetrics().horizontalAdvance("진행 중 00:00") + 12)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(self.name)
        col.addWidget(self.note)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(self.dot)
        lay.addLayout(col)
        self.set_state(WAIT, "대기")

    def set_state(self, state: str, note: str) -> None:
        self.state = state
        self.dot.setText({DONE: "✓", ERROR: "!", STOP: "■"}.get(state, str(self.number)))
        for w in (self.dot, self.name):
            w.setProperty("state", state)
            repolish(w)
        self.note.setText(note)

    def set_mismatch(self, bad: bool) -> None:
        self.name.setProperty("mismatch", "true" if bad else "false")
        repolish(self.name)


class StageStepper(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("stepper")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._row_of = {agent: i for i, (_, agent, _) in enumerate(STAGES)}
        self._stage_start: dict[str, float] = {}
        self._configured = ["?"] * len(STAGES)
        self._actual = ["-"] * len(STAGES)
        self._timer = QTimer(self, interval=1000)
        self._timer.timeout.connect(self._update_running)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(10)
        self.steps: list[_Step] = []
        self.lines: list[QFrame] = []
        for i, (n, _agent, label) in enumerate(STAGES):
            if i:
                line = QFrame()
                line.setObjectName("stepLine")
                line.setMinimumWidth(16)
                self.lines.append(line)
                lay.addWidget(line, 1)
            step = _Step(n, label)
            self.steps.append(step)
            lay.addWidget(step)
        self.refresh_models()
        self.reset_stages()

    # ---- 모델 ------------------------------------------------------
    def refresh_models(self) -> None:
        for i, (_, agent, _) in enumerate(STAGES):
            try:
                self._configured[i] = read_agent_model(agent)
            except (OSError, ValueError) as e:
                self._configured[i] = f"오류: {e}"
            self._update_tooltip(i)

    def _update_tooltip(self, i: int) -> None:
        self.steps[i].setToolTip(f"{STAGES[i][1]}\n설정 모델: {self._configured[i]}\n실제 모델: {self._actual[i]}"
                                 "\n(모델 변경: 설정 → 단계별 모델)")

    def stage_model(self, agent: str, model: str) -> bool:
        """실제 모델 표시. 설정과 다르면 단계 이름을 빨갛게 하고 False 를 돌려준다."""
        if agent not in self._row_of:
            return True
        i = self._row_of[agent]
        ok = model_matches(self._configured[i], model)
        self._actual[i] = model
        self.steps[i].set_mismatch(ok is False)
        self._update_tooltip(i)
        return ok is not False

    # ---- 상태 ------------------------------------------------------
    def _set(self, i: int, state: str, note: str) -> None:
        self.steps[i].set_state(state, note)
        if i:
            self.lines[i - 1].setProperty("state", DONE if self.steps[i - 1].state == DONE else WAIT)
            repolish(self.lines[i - 1])
        if i + 1 < len(self.steps):
            self.lines[i].setProperty("state", DONE if state == DONE else WAIT)
            repolish(self.lines[i])

    def reset_stages(self) -> None:
        self._stage_start.clear()
        self._timer.stop()
        for i in range(len(STAGES)):
            self._actual[i] = "-"
            self.steps[i].set_mismatch(False)
            self._set(i, WAIT, "대기")
            self._update_tooltip(i)

    def sync_from_folder(self, folder: Path | None) -> None:
        """글 폴더에 이미 있는 결과 파일로 '대기' 단계를 완료로 표시한다 (다시 연 대화·조사 자료로 시작한 글)."""
        if not folder or not folder.is_dir():
            return
        for i, name in enumerate(STAGE_FILES):
            if self.steps[i].state == WAIT and (folder / name).exists():
                self._set(i, DONE, "조사 자료" if i == 0 else "완료")

    def stage_started(self, agent: str) -> None:
        if agent in self._row_of:
            self._stage_start[agent] = time.monotonic()
            self._update_running()
            self._timer.start()

    def stage_finished(self, agent: str, is_error: bool) -> float:
        """완료 표시. 걸린 시간(초)을 돌려준다."""
        took = time.monotonic() - self._stage_start.pop(agent, time.monotonic())
        if agent in self._row_of:
            self._set(self._row_of[agent], ERROR if is_error else DONE,
                      ("오류 " if is_error else "완료 ") + fmt_elapsed(took))
        if not self._stage_start:
            self._timer.stop()
        return took

    def stop_running_stages(self) -> None:
        """실행이 끝났는데 완료 신호가 없던 단계 (중지 등)."""
        for agent in list(self._stage_start):
            self._set(self._row_of[agent], STOP, "멈춤")
        self._stage_start.clear()
        self._timer.stop()

    def done_count(self) -> int:
        return sum(1 for s in self.steps if s.state == DONE)

    def _update_running(self) -> None:
        now = time.monotonic()
        for agent, started in self._stage_start.items():
            self._set(self._row_of[agent], RUN, "진행 중 " + fmt_elapsed(now - started))
