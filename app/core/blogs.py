"""블로그 목록과 Claude 명령.

- prompts/02-블로그/<이름>.md : 파일 이름이 블로그 이름이자 시트의 글감 탭 이름이다.
- 앱이 부르는 명령은 /app-fix 하나다. 내용은 .claude/commands/app-fix.md 에 있다.
"""
from __future__ import annotations

from .paths import BLOGS_DIR


def list_blogs() -> list[str]:
    if not BLOGS_DIR.is_dir():
        return []
    return sorted(p.stem for p in BLOGS_DIR.glob("*.md") if not p.name.startswith(("_", ".")))


def fix_command(folder: str, message: str) -> str:
    return f"/app-fix [폴더: {folder}]\n\n{message}"
