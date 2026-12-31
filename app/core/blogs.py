"""블로그 목록과 Claude 명령 만들기.

- prompts/02-블로그/<이름>.md : 파일 이름이 블로그 이름이자 시트의 글감 탭 이름이다.
- 명령: /app-title (제목 상의), /app-write (글쓰기 대화), /app-score (마지막 검토). 내용은 .claude/commands/ 에 있다.
"""
from __future__ import annotations

import re

from .paths import BLOGS_DIR
from .sheet import SheetRow

KINDS = ("리뷰형", "체험형")
MAX_KNOWN = 60   # AI 에게 알려 줄 기존 글감 수 (토큰 절약)


def list_blogs() -> list[str]:
    if not BLOGS_DIR.is_dir():
        return []
    return sorted(p.stem for p in BLOGS_DIR.glob("*.md") if not p.name.startswith(("_", ".")))


def _clean(text: str) -> str:
    """명령의 [칸: 값] 구분을 깨지 않게 대괄호·줄바꿈을 바꾼다."""
    return " ".join(str(text).replace("[", "(").replace("]", ")").split())


def title_command(blog: str, row: SheetRow, known: list[str]) -> str:
    lines = [f"/app-title [블로그: {_clean(blog)}] [형식: {_clean(row.kind)}] [키워드: {_clean(row.keyword)}]"]
    if row.title:
        lines.append(f"지금 제목: {_clean(row.title)}")
    lines += ["", "## 글쓴이 메모", row.memo.strip() or "(없음)", "", "## 이미 있는 글감·제목 (겹치지 않게)"]
    lines += [f"- {_clean(k)}" for k in known[-MAX_KNOWN:]] or ["(없음)"]
    return "\n".join(lines)


def write_command(folder: str) -> str:
    return f"/app-write [폴더: {folder}]"


def score_command(folder: str) -> str:
    return f"/app-score [폴더: {folder}]"


def parse_titles(answer: str) -> list[str]:
    """답변의 마지막 '제목 후보' 아래 번호 목록. 없으면 빈 목록."""
    parts = re.split(r"^[#*\s]*제목 후보.*$", answer, flags=re.M)
    if len(parts) < 2:
        return []
    found = []
    for line in parts[-1].splitlines():
        m = re.match(r"^\s*\d+[.)]\s+(.+)$", line)
        if m:
            found.append(m[1].strip().strip("*\"“” ").strip())
        elif found and line.strip() and not line.startswith((" ", "\t")):
            break   # 목록이 끝남 (들여 쓴 줄은 후보 설명)
    return [t for t in found if t][:7]
