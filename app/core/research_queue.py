"""조사 대기열. app/data/research_queue.json 에 저장해 앱을 다시 켜도 이어서 실행한다."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from pathlib import Path

from .paths import RESEARCH_QUEUE_FILE

Q_WAIT = "대기"
Q_RUN = "실행 중"
Q_DONE = "완료"
Q_FAIL = "실패"
Q_SAVE_FAIL = "저장 실패"   # 조사는 통과했지만 엑셀이 열려 있어 저장 못 함 → 다시 실행 없이 저장만 재시도
MAX_ATTEMPTS = 2           # 처음 1회 + 재시도 1회


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class QueueItem:
    id: str                         # 이번 조사 실행 ID (= 조사 폴더 이름)
    blog: str
    topic: str
    kind: str = ""                  # 형식 (빈 값 = 자동)
    memo: str = ""
    record_id: str = ""             # 엑셀 행 ID. 재조사면 기존 행 ID, 새 조사면 id 와 같다
    store: str = ""                 # 등록할 때의 조사 저장소 위치 (엑셀 경로). 나중에 파일을 바꿔도 여기에 저장한다
    state: str = Q_WAIT
    attempts: int = 0
    error: str = ""
    activity: str = ""              # 지금 하는 일 (저장하지 않아도 되지만 화면 복원용)
    folder: str = ""                # 프로젝트 기준 상대 경로
    created_at: str = field(default_factory=_now)
    finished_at: str = ""

    @property
    def is_reresearch(self) -> bool:
        return bool(self.record_id) and self.record_id != self.id


class QueueStore:
    def __init__(self, path: Path = RESEARCH_QUEUE_FILE):
        self.path = path

    def load(self) -> list[QueueItem]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        known = {f.name for f in fields(QueueItem)}
        items = []
        for d in data if isinstance(data, list) else []:
            try:
                item = QueueItem(**{k: v for k, v in d.items() if k in known})
            except TypeError:
                continue
            if item.state == Q_RUN:  # 앱이 꺼질 때 실행 중이던 것은 처음부터 다시
                item.state, item.activity = Q_WAIT, ""
            items.append(item)
        return items

    def save(self, items: list[QueueItem]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps([asdict(i) for i in items], ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)
