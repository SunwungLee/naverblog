"""실행 중 진행 상황 패널 (채팅 화면과 입력창 사이).

블로그 작업은 수 분이 걸리므로 '멈춘 것 아닌가' 하는 불안을 줄이는 게 목적이다.
- 돌아가는 표시 + 경과 시간 (1초마다 갱신) → 살아 있다는 신호
- 단계 진행 막대 (n/5)
- 지금 하는 일 한 줄 (웹 검색어, 저장한 파일 등)
- 진행 기록 목록 (시간 순)
- 새 소식이 한동안 없으면 사용 팁을 돌아가며 보여 준다
"""
from __future__ import annotations

import time

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListWidget, QProgressBar, QPushButton,
                             QVBoxLayout)

SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
TIPS = [
    "💡 조사 단계는 웹 검색을 여러 번 해서 가장 오래 걸립니다.",
    "💡 단계별로 쓰면 제목 후보를 보고 고른 뒤 다음 단계로 넘어갑니다.",
    "💡 결과가 마음에 안 들면 평소 말투로 말하세요. 예) 제목 더 짧게",
    "💡 경험담 자리는 [✍️ 직접 경험 추가] 로 비워 둡니다. 발행 전에 채워 주세요.",
    "💡 오른쪽 [글 파일] 에 파일이 생기는 대로 더블클릭해 미리 볼 수 있어요.",
    "💡 단계별 모델은 설정 → 단계별 모델에서 바꿉니다.",
]
IDLE_TIP_SEC = 12
MAX_LOG = 500


def fmt_elapsed(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 60:02d}:{sec % 60:02d}"


class ActivityPanel(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._started = 0.0
        self._last_news = 0.0
        self._spin = 0
        self._tip = 0
        self._running = False

        self.spinner = QLabel()
        self.spinner.setFixedWidth(18)
        self.title = QLabel()
        self.title.setObjectName("h3")
        self.elapsed = QLabel("00:00")
        self.toggle = QPushButton("기록 ▾")
        self.toggle.setObjectName("ghost")
        self.toggle.clicked.connect(self._toggle_log)
        top = QHBoxLayout()
        top.addWidget(self.spinner)
        top.addWidget(self.title, 1)
        top.addWidget(self.elapsed)
        top.addWidget(self.toggle)

        self.bar = QProgressBar()
        self.bar.setRange(0, 5)
        self.bar.setFormat("%v / %m 단계")
        self.bar.setFixedHeight(14)
        self.current = QLabel()
        self.current.setObjectName("muted")
        self.current.setWordWrap(True)
        self.log_list = QListWidget()
        self.log_list.setObjectName("plain")
        self.log_list.setMaximumHeight(150)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(6)
        lay.addLayout(top)
        lay.addWidget(self.bar)
        lay.addWidget(self.current)
        lay.addWidget(self.log_list)

        self._tick_timer = QTimer(self, interval=120)
        self._tick_timer.timeout.connect(self._tick)
        self.hide()

    # ---- 외부 API -------------------------------------------------
    def start(self, title: str, blog: bool, done_stages: int = 0) -> None:
        self._started = self._last_news = time.monotonic()
        self._running = True
        self.title.setText(title)
        self.current.setText("Claude 를 시작하는 중…")
        self.bar.setVisible(blog)
        self.bar.setValue(done_stages)
        self.log_list.clear()
        self.log_list.setVisible(blog)
        self.toggle.setText("기록 ▴" if blog else "기록 ▾")
        self.show()
        self._tick_timer.start()
        self._tick()

    def finish(self, text: str) -> None:
        self._running = False
        self._tick_timer.stop()
        self.spinner.setText("")
        self.elapsed.setText("")
        self.title.setText(f"{text} · 총 {fmt_elapsed(time.monotonic() - self._started)}")
        self.current.setText("")
        self.log(text)

    def set_title(self, text: str) -> None:
        self.title.setText(text)
        self._news()

    def set_current(self, text: str) -> None:
        self.current.setText(text)
        self._news()

    def set_done_stages(self, n: int) -> None:
        self.bar.setValue(min(n, self.bar.maximum()))

    def log(self, text: str) -> None:
        stamp = fmt_elapsed(time.monotonic() - self._started) if self._started else "--:--"
        self.log_list.addItem(f"[{stamp}] {text}")
        while self.log_list.count() > MAX_LOG:
            self.log_list.takeItem(0)
        self.log_list.scrollToBottom()
        self._news()

    def reset(self) -> None:
        self._running = False
        self._tick_timer.stop()
        self._started = 0.0
        self.hide()

    # ---- 내부 -----------------------------------------------------
    def _news(self) -> None:
        self._last_news = time.monotonic()

    def _tick(self) -> None:
        if not self._running:
            return
        self._spin = (self._spin + 1) % len(SPINNER)
        self.spinner.setText(SPINNER[self._spin])
        now = time.monotonic()
        self.elapsed.setText(fmt_elapsed(now - self._started))
        if now - self._last_news > IDLE_TIP_SEC:
            self.current.setText(TIPS[self._tip % len(TIPS)])
            self._tip += 1
            self._last_news = now

    def _toggle_log(self) -> None:
        visible = not self.log_list.isVisible()
        self.log_list.setVisible(visible)
        self.toggle.setText("기록 ▴" if visible else "기록 ▾")
