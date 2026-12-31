"""대화 데이터와 JSON 저장소.

대화 하나 = app/data/conversations/<id>.json.
session_id 는 Claude Code 세션 ID 로, 저장한 대화를 다시 열어도 `--resume` 으로 이어서 대화할 수 있다.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .paths import CONVERSATIONS_DIR

MODE_CHAT = "chat"
MODE_BLOG = "blog"


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class Message:
    role: str                       # "user" | "assistant" | "notice"
    content: str
    timestamp: str = field(default_factory=now_iso)
    attachments: list[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)


@dataclass
class Conversation:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    title: str = "새 대화"
    mode: str = MODE_CHAT
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)
    session_id: str = ""
    # 글쓰기 모드에서 조사 자료로 시작한 글: {"blog", "id", "folder"} — 끝날 때 조사 엑셀의 글 상태를 갱신한다
    research_ref: dict = field(default_factory=dict)
    messages: list[Message] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Conversation":
        msgs = [Message(**m) for m in data.get("messages", [])]
        base = {k: v for k, v in data.items() if k in cls.__dataclass_fields__ and k != "messages"}
        return cls(**base, messages=msgs)


class ConversationStore:
    def __init__(self, directory: Path = CONVERSATIONS_DIR):
        self.dir = directory
        self.dir.mkdir(parents=True, exist_ok=True)

    def _path(self, conv_id: str) -> Path:
        return self.dir / f"{conv_id}.json"

    def save(self, conv: Conversation) -> None:
        conv.updated_at = now_iso()
        tmp = self._path(conv.id).with_suffix(".tmp")
        tmp.write_text(json.dumps(conv.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self._path(conv.id))  # 저장 중 종료돼도 기존 파일이 깨지지 않게

    def load(self, conv_id: str) -> Conversation:
        return Conversation.from_dict(json.loads(self._path(conv_id).read_text(encoding="utf-8")))

    def delete(self, conv_id: str) -> None:
        self._path(conv_id).unlink(missing_ok=True)

    def list(self) -> list[Conversation]:
        """최근 수정 순. 깨진 파일은 건너뛴다."""
        items = []
        for p in self.dir.glob("*.json"):
            try:
                items.append(Conversation.from_dict(json.loads(p.read_text(encoding="utf-8"))))
            except (OSError, ValueError, TypeError):
                continue
        return sorted(items, key=lambda c: c.updated_at, reverse=True)

    @staticmethod
    def export(conv: Conversation, path: str | Path) -> None:
        Path(path).write_text(json.dumps(conv.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    def import_file(self, path: str | Path) -> Conversation:
        conv = Conversation.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
        if self._path(conv.id).exists():
            conv.id = uuid.uuid4().hex[:12]
        self.save(conv)
        return conv
