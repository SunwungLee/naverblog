"""앱 설정. app/data/settings.json 에 저장한다. (git 제외 — 시트 연결 키가 들어 있다)"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields

from .paths import SETTINGS_FILE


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
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})

    def save(self) -> None:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
