"""output/ 폴더의 블로그 작업 결과 목록."""
from __future__ import annotations

from pathlib import Path

from .paths import OUTPUT_DIR

FINAL_FILE = "06-final.html"  # 만드는 중의 이름. 통과하면 "글 제목.html" 로 바뀐다


def find_final(folder: Path) -> Path | None:
    """최종본 (제목이 붙은 html. 예전 글은 06-final.html)."""
    return max(folder.glob("*.html"), key=lambda p: p.stat().st_mtime, default=None)


def list_post_folders() -> list[Path]:
    """수정 시각이 최근인 순서 (CLAUDE.md 의 '작업 폴더' 규칙과 같은 기준)."""
    if not OUTPUT_DIR.is_dir():
        return []
    folders = [p for p in OUTPUT_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")]
    return sorted(folders, key=lambda p: p.stat().st_mtime, reverse=True)


def list_files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file())
