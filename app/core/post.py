"""글 폴더(output/날짜-주제/) 준비와 완성.

최종본(HTML)과 보관용 zip 은 tools/ 의 도구를 그대로 불러 만든다. AI 를 쓰지 않는다.
"""
from __future__ import annotations

import contextlib
import io
import re
import sys
from datetime import date
from pathlib import Path

from .paths import OUTPUT_DIR, PROJECT_ROOT, TOOLS_DIR
from .sheet import SheetRow

DRAFT, REVIEW, MEMO = "04-draft.md", "05-review.md", "00-memo.md"


class PostError(Exception):
    pass


def _tools():
    if str(TOOLS_DIR) not in sys.path:
        sys.path.insert(0, str(TOOLS_DIR))
    import check_post
    import pack_post
    return check_post, pack_post


# ---- 시작 ---------------------------------------------------------
def folder_slug(text: str, limit: int = 30) -> str:
    s = "".join(ch for ch in text if ch not in '\\/:*?"<>|[]')
    s = re.sub(r"[\s-]+", "-", s.strip()).strip("-.")
    return s[:limit].rstrip("-.") or "글"


def split_memo(memo: str) -> tuple[str, list[str]]:
    """시트 메모를 (답이 있는 부분 그대로, 비워 둔 항목 이름) 으로 나눈다.

    '항목: 답' 줄과 ★ 줄이 새 항목이다. 그 밖의 줄(1) 2) … 사진 목록, 자유 글)은 바로 위 항목의 답이다.
    """
    items: list[tuple[str, list[str]]] = []     # (빈 항목 이름, 줄들)
    for raw in memo.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line or line.startswith("[아래는") or line.startswith("[모두 비워도") or re.fullmatch(r"\d+[).]", line):
            continue
        numbered = re.match(r"\d+[).]\s", line)
        m = re.match(r"((?:\([^()]*\)|[^:(])*)(:?)(.*)", line)      # 괄호 안의 콜론 "(예: 6개월째)" 은 건너뛴다
        label, colon, answer = m.groups()
        if line.startswith("★") and not answer.strip() or (colon and not answer.strip() and not numbered):
            items.append((re.sub(r"\s*\(.*", "", label.lstrip("★ ")).strip(), [line]))
        elif (line.startswith("★") or colon) and not numbered:
            items.append(("", [line]))
        elif items:
            items[-1][1].append(line)
        else:
            items.append(("", [line]))
    answers = [ln for name, lines in items if not name or len(lines) > 1 for ln in lines]
    blanks = [name for name, lines in items if name and len(lines) == 1]
    return "\n".join(answers), blanks


def create_folder(blog: str, row: SheetRow, today: date | None = None) -> Path:
    base = f"{today or date.today():%Y-%m-%d}-{folder_slug(row.keyword)}"
    folder, n = OUTPUT_DIR / base, 2
    while folder.exists():
        folder, n = OUTPUT_DIR / f"{base}-{n}", n + 1
    answers, blanks = split_memo(row.memo)
    files = {
        "00-blog.md": f"블로그: {blog}\n지침 파일: prompts/02-블로그/{blog}.md\n"
                      f"형식: {row.kind} (지정)\n형식 파일: prompts/03-글형식/{row.kind}.md\n"
                      f"핵심 키워드: {row.keyword}\n작성: 앱 대화 (글감 시트 {blog} 탭)\n",
        MEMO: "## 글쓴이 답\n" + (answers or f"키워드만 적음: {row.keyword}") + "\n\n## 비워 둔 항목\n"
              + ("\n".join(f"- {b}" for b in blanks) or "(없음)") + "\n",
        "02-titles.md": f"## 사용자 선택\n{row.title}\n",
    }
    try:
        folder.mkdir(parents=True)
        for name, content in files.items():
            (folder / name).write_text(content, encoding="utf-8")
    except OSError as e:
        raise PostError(f"글 폴더를 만들지 못했습니다: {e}") from e
    return folder


def rel(folder: Path) -> str:
    return folder.relative_to(PROJECT_ROOT).as_posix()


# ---- 읽기 ---------------------------------------------------------
def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def draft_preview(folder: Path) -> tuple[str, int]:
    """(미리보기 HTML, 글자 수). 줄 나눔은 최종본(tools/build_post.py)과, 글자 수는 점검(check_post.py)과 같게 센다."""
    raw = _read(folder / DRAFT).replace("\r\n", "\n")
    body, _, memo = raw.partition("\n---")
    if not body.strip():
        return "", 0
    check_post, _ = _tools()
    import build_post
    mark = '<span style="background-color:#fff3a3; color:#333333;">{}</span>'
    inline = lambda s: build_post._inline(s, mark)
    para = lambda s, extra="": f'<p style="margin:0 0 14px 0; {extra}">{s}</p>'

    first, _, rest = body.strip().partition("\n")
    if first.startswith("#"):
        out = [para(inline(first.lstrip("# ")), "font-size:17px; font-weight:700;")]
    else:
        out, rest = [], body.strip()
    for block in re.split(r"\n\s*\n", rest.strip()):
        lines = [x.strip() for x in block.split("\n") if x.strip()]
        while lines:
            kind = lambda x: "소제목" if x.startswith("■") else "표" if x.startswith("|") else \
                             "목록" if build_post.ITEM.match(x) else "글"
            n = next((i for i, x in enumerate(lines) if kind(x) != kind(lines[0])), len(lines))
            run, now, lines = lines[:n], kind(lines[0]), lines[n:]
            if now == "소제목":
                out += [para("■ " + inline(x.lstrip("■ ")), "margin-top:12px; font-size:15px; font-weight:700;") for x in run]
            elif now == "표":
                rows = [x.strip("|").split("|") for x in run if not build_post.RULE.match(x)]
                cells = "".join("<tr>" + "".join(f"<td>{inline(c.strip())}</td>" for c in r) + "</tr>" for r in rows)
                out += [f'<table border="1" cellspacing="0" cellpadding="6">{cells}</table>', para("")]
            elif now == "목록":
                found = [build_post.ITEM.match(x) for x in run]
                out.append(para("<br>".join((f"{m[1]}. " if m[1] else "· ") + inline(m[2]) for m in found)))
            else:
                out += [para("<br>".join(inline(x) for x in one)) for one in build_post._sentences(run)]
    tags = re.search(r"^\**태그\**:\**\s*(#.+)$", memo, re.M)
    if tags:
        out.append(para(inline(tags[1].strip()), "margin-top:12px;"))
    return "".join(out), len(re.sub(r"\[\d+\]", "", check_post.draft_body(raw)))


def draft_title(folder: Path) -> str:
    first = _read(folder / DRAFT).lstrip("\ufeff\n ").partition("\n")[0]
    return first.lstrip("# ").strip()


def review_score(folder: Path) -> tuple[int | None, bool]:
    """(점수, 검토한 뒤 글이 바뀌었는지)."""
    review, draft = folder / REVIEW, folder / DRAFT
    m = re.search(r"(\d{1,3})\s*/\s*100", _read(review))
    if not m:
        return None, False
    return int(m[1]), draft.exists() and draft.stat().st_mtime > review.stat().st_mtime


# ---- 완성 ---------------------------------------------------------
def finish(folder: Path) -> tuple[list[str], list[str], Path | None]:
    """최종본을 만든다. (고쳐야 할 것, 참고할 것, 최종본). 고쳐야 할 것이 있으면 최종본은 None."""
    if not (folder / DRAFT).exists():
        raise PostError("아직 초안이 없습니다.")
    check_post, _ = _tools()
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            notes, final = check_post.check(folder, "", True)
    except SystemExit as e:             # build_post 가 초안 모양 오류를 이렇게 알린다
        notes, final = [str(e)], None
    except OSError as e:
        raise PostError(f"최종본을 만들지 못했습니다: {e}") from e
    must = [n.lstrip("❌ ") for n in notes if n.startswith("❌")]
    hints = [n.lstrip("⚠️ ") for n in notes if not n.startswith("❌")]
    return must, hints, None if must else final


def make_zip(folder: Path) -> tuple[Path, Path]:
    _, pack_post = _tools()
    try:
        return pack_post.make_zip(folder)
    except (ValueError, OSError) as e:
        raise PostError(str(e)) from e
