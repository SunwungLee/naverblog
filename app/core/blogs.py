"""블로그·글 형식 목록과 Claude 명령 만들기.

- prompts/02-블로그/<이름>.md : 블로그별 지침. 파일 이름이 블로그 이름.
- prompts/03-글형식/<형식>.md : 글 형식별 지침. 고르지 않으면 Claude 가 주제를 보고 자동으로 정한다.
- 명령: /research (조사 모드), /topics (소재 추천), /blog-write (글쓰기 모드). 터미널용 /blog·/blog-step 은 그대로 있다.
"""
from __future__ import annotations

from pathlib import Path

from .paths import BLOGS_DIR, TYPES_DIR


def _names(folder: Path) -> list[str]:
    if not folder.is_dir():
        return []
    return sorted(p.stem for p in folder.glob("*.md") if not p.name.startswith(("_", ".")))


def list_blogs() -> list[str]:
    return _names(BLOGS_DIR)


def list_types() -> list[str]:
    return _names(TYPES_DIR)


def _clean(text: str) -> str:
    """명령의 [칸: 값] 구분을 깨지 않게 대괄호·줄바꿈을 바꾼다."""
    return " ".join(str(text).replace("[", "(").replace("]", ")").split())


def research_command(topic: str, blog: str, kind: str, folder: str, research_id: str, memo: str = "") -> str:
    """조사 모드: 1단계 조사만. 결과는 folder 의 01-research.md + summary.json."""
    parts = ["/research", f"[블로그: {_clean(blog) or '없음'}]"]
    if kind:
        parts.append(f"[형식: {_clean(kind)}]")
    parts += [f"[폴더: {folder}]", f"[ID: {research_id}]"]
    if memo:
        parts.append(f"[메모: {_clean(memo)}]")
    parts.append(_clean(topic))
    return " ".join(parts)


def blog_write_command(folder: str, auto: bool) -> str:
    """글쓰기 모드: 준비된 글 폴더(00·01 복사본)로 2단계 제목부터."""
    return f"/blog-write [폴더: {folder}] [진행: {'끝까지' if auto else '제목에서 멈춤'}]"


def topics_command(blog: str, count: int, save_to: str, existing: list[str]) -> str:
    """조사 모드 소재 추천: 결과를 save_to(JSON)에 저장한다."""
    head = f"/topics [블로그: {_clean(blog) or '없음'}] [개수: {count}] [저장: {save_to}]"
    if not existing:
        return head + "\n이미 조사했거나 대기 중인 주제: 없음"
    lines = "\n".join(f"- {_clean(t)}" for t in existing[:80])
    return head + "\n이미 조사했거나 대기 중인 주제 (겹치지 않게):\n" + lines
