"""앱 설정 (테마, 메인 모델, Claude 경로).

단계별 모델은 여기 저장하지 않는다. 기준은 .claude/agents/*.md 의 `model:` 이다. (agent_models.py)
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields

from .paths import SETTINGS_FILE


@dataclass
class AppSettings:
    theme: str = "dark"            # "dark" | "light"
    main_model: str = "haiku"      # 메인 대화 모델. 시스템 개발 단계라 가장 저렴한 모델이 기본. 빈 값이면 Claude Code 기본값
    claude_path: str = ""          # 비우면 자동 탐색
    chat_guard: bool = True        # 일반 대화 모드에서 블로그 단계를 마음대로 실행하지 않게 안내
    last_email: str = ""           # 로그인 화면에 미리 채울 이메일 (비밀번호는 저장하지 않음)
    last_blog: str = ""            # 헤더에서 마지막으로 고른 블로그 (prompts/02-블로그/이름.md)
    last_mode: str = "research"    # 마지막으로 쓴 모드: "research"(조사·키워드) | "writing"(제목·글쓰기)
    research_workbook: str = ""    # 조사 엑셀 경로. 비우면 research/research-library.xlsx
    research_parallel: int = 1     # 조사 모드 동시 실행 수 (1~2)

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
