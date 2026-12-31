"""글쓰기 모드: 조사 자료(엑셀 행 + 조사 폴더)로 새 글 폴더를 준비하고, 글 진행 상태를 읽는다.

글 폴더의 00-blog.md·01-research.md 는 조사 폴더의 **복사본(스냅샷)** 이다.
그래서 기존 2~5단계를 그대로 쓰고, 나중에 조사 자료가 바뀌어도 이미 쓴 글의 근거가 남는다.
"""
from __future__ import annotations

import re
import shutil
from datetime import date
from pathlib import Path

from .blog_output import find_final
from .paths import OUTPUT_DIR, PROJECT_ROOT
from .research_result import BLOG_FILE, RESEARCH_FILE, rel
from .research_store import POST_DONE, POST_WRITING, ResearchRecord

STALE_DAYS = {"높음": 90, "중간": 180}   # 변동성별로 이 기간이 지나면 재조사를 권한다
OUTDATED_MARK = "⚠️ 이전 버전입니다"
REF_PREFIX = "조사 자료:"


class WritingError(Exception):
    pass


def folder_slug(text: str, limit: int = 30) -> str:
    s = "".join(ch for ch in text if ch not in '\\/:*?"<>|')
    s = re.sub(r"\s+", "-", s.strip())
    s = re.sub(r"-{2,}", "-", s).strip("-.")
    return s[:limit].rstrip("-.") or "글"


def unique_post_folder(topic: str, today: date | None = None) -> Path:
    base = f"{(today or date.today()):%Y-%m-%d}-{folder_slug(topic)}"
    path, n = OUTPUT_DIR / base, 2
    while path.exists():
        path, n = OUTPUT_DIR / f"{base}-{n}", n + 1
    return path


def research_path(rec: ResearchRecord) -> Path:
    p = Path(rec.research_dir)
    return p if p.is_absolute() else PROJECT_ROOT / p


def _blog_header(rec: ResearchRecord, blog: str, src: Path) -> str:
    src_blog = src / BLOG_FILE
    if src_blog.exists():
        lines = [ln for ln in src_blog.read_text(encoding="utf-8", errors="replace").splitlines()
                 if ln.strip() and not ln.startswith((REF_PREFIX, "조사 ID:"))]
        return "\n".join(lines)
    kind = rec.kind.split(" (")[0].strip()
    head = [f"블로그: {blog}", f"지침 파일: prompts/02-블로그/{blog}.md"] if blog else ["블로그: 없음"]
    if kind:
        head += [f"형식: {kind} (조사 모드에서 정함)", f"형식 파일: prompts/03-글형식/{kind}.md"]
    else:
        head.append("형식: 없음")
    return "\n".join(head)


def prepare_post_folder(rec: ResearchRecord, blog: str) -> Path:
    src = research_path(rec)
    if not (src / RESEARCH_FILE).exists():
        raise WritingError(f"조사 파일이 없습니다: {rel(src / RESEARCH_FILE)}\n조사 모드에서 다시 조사하세요.")
    folder = unique_post_folder(rec.topic or rec.core_keyword or rec.id)
    folder.mkdir(parents=True)
    try:
        shutil.copy2(src / RESEARCH_FILE, folder / RESEARCH_FILE)
        if (src / "00-memo.md").exists():  # 글쓴이의 경험 메모
            shutil.copy2(src / "00-memo.md", folder / "00-memo.md")
        ref = f"{REF_PREFIX} {rel(src)}/ (ID: {rec.id}, 조사 기준일: {rec.as_of or '미정'}) — 1단계 조사를 다시 하지 않는다"
        (folder / BLOG_FILE).write_text(_blog_header(rec, blog, src) + "\n" + ref + "\n", encoding="utf-8")
    except OSError as e:
        shutil.rmtree(folder, ignore_errors=True)
        raise WritingError(f"글 폴더를 만들지 못했습니다: {e}") from e
    return folder


def stale_reason(rec: ResearchRecord, today: date | None = None) -> str:
    """변동성이 큰데 조사한 지 오래됐으면 이유를 돌려준다."""
    limit = STALE_DAYS.get(rec.volatility.strip())
    if not limit:
        return ""
    m = re.search(r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?", rec.researched_at or rec.as_of)
    if not m:
        return f"변동성 {rec.volatility} 인데 조사 기준일을 알 수 없습니다."
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3) or 1)
    try:
        days = ((today or date.today()) - date(y, mo, d)).days
    except ValueError:
        return ""
    if days > limit:
        return f"변동성 {rec.volatility} · 조사한 지 {days}일 지남 (권장 {limit}일 이내)"
    return ""


def selected_title(folder: Path) -> str:
    """02-titles.md 의 '## 사용자 선택' 아래 첫 줄."""
    path = folder / "02-titles.md"
    if not path.exists():
        return ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    for i, line in enumerate(lines):
        if line.strip().startswith("## 사용자 선택"):
            for nxt in lines[i + 1:]:
                t = nxt.strip()
                if t.startswith("#"):
                    break
                t = re.sub(r"^[-*>\d.)\s]+", "", t).strip().strip('"“”*').strip()
                if t:
                    return t
    return ""


def post_progress(folder: Path) -> dict[str, str]:
    """엑셀 '글 상태'·'선택 제목' 칸에 넣을 값."""
    final = find_final(folder)
    done = final is not None and OUTDATED_MARK not in final.read_text(encoding="utf-8", errors="replace")[:20000]
    values = {"post_status": POST_DONE if done else POST_WRITING}
    title = selected_title(folder)
    if title:
        values["post_title"] = title
    return values
