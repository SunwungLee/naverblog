"""앱 설정.

- 화면 설정: app/data/settings.json
- 남에게 보이면 안 되는 값(SECRET_FIELDS): app/data/secrets.json (git 제외)
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields

from .paths import SECRETS_FILE, SETTINGS_FILE

SECRET_FIELDS = ("sheet_url", "sheet_key", "last_email")


def _read(path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


@dataclass
class AppSettings:
    theme: str = "dark"            # "dark" | "light"
    chat_model: str = "sonnet"     # 제목·글쓰기 대화 모델. 빈 값이면 Claude Code 기본값. (검토는 .claude/agents/reviewer.md 의 model:)
    claude_path: str = ""          # 비우면 자동 탐색
    last_email: str = ""           # 로그인 화면에 미리 채울 이메일 (비밀번호는 저장하지 않음)
    last_blog: str = ""            # 마지막으로 고른 블로그 = 시트 탭 이름
    sheet_url: str = ""            # 시트에 붙인 앱스 스크립트의 웹 앱 주소
    sheet_key: str = ""            # 앱 연결 키 (시트 메뉴에서 만든 값)

    @classmethod
    def load(cls) -> "AppSettings":
        plain = _read(SETTINGS_FILE)
        data = {**plain, **{k: v for k, v in _read(SECRETS_FILE).items() if v != ""}}   # 빈 예시 값은 무시
        known = {f.name for f in fields(cls)}
        settings = cls(**{k: v for k, v in data.items() if k in known})
        if any(k in plain for k in SECRET_FIELDS):     # 예전 위치에 남은 값은 옮기고 지운다
            settings.save()
        return settings

    def save(self) -> None:
        data = asdict(self)
        _write(SECRETS_FILE, {k: data.pop(k) for k in SECRET_FIELDS})
        _write(SETTINGS_FILE, data)
