"""글 폴더(output/날짜-주제/) 읽기·완성과, 드라이브에서 받은 글의 보관 목록.

글은 클라우드(/sheet)가 쓴다. 앱은 작업 파일을 받아 보여 주고, 고친 뒤 최종본(HTML)과 zip 을 tools/ 의 도구로 만든다.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

from .paths import DATA_DIR, OUTPUT_DIR, PROJECT_ROOT, TOOLS_DIR

DRAFT, REVIEW = "04-draft.md", "05-review.md"
LIBRARY = DATA_DIR / "posts.json"     # 글감 → 이 PC 의 글 폴더, 받을 때의 완성본 링크, 받을 때의 내용


class PostError(Exception):
    pass


def _tools():
    if str(TOOLS_DIR) not in sys.path:
        sys.path.insert(0, str(TOOLS_DIR))
    import check_post
    import pack_post
    return check_post, pack_post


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


def make_guide(folder: Path) -> None:
    """고치기 대화가 읽을 지침 한 장(지침/고치기.md). 만들지 못하면 지운다. (없으면 Claude 가 prompts/ 를 직접 읽는다)"""
    _tools()
    import make_guide as tool
    try:
        tool.make(folder, ("고치기",))
    except (tool.GuideError, OSError, ValueError):
        (folder / "지침" / "고치기.md").unlink(missing_ok=True)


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


def final_html(folder: Path) -> Path | None:
    found = [p for p in folder.glob("*.html") if p.name != "06-final.html"]
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


def images_zip(folder: Path) -> Path | None:
    """정보형의 이미지 묶음. 이미지가 없으면 None."""
    pngs = [p for p in sorted(folder.glob("*.png")) if re.fullmatch(r"\d\d-(대표|본문)\.png", p.name)]
    if not pngs:
        return None
    target = OUTPUT_DIR / f"{folder.name}-images.zip"
    with zipfile.ZipFile(target, "w") as z:
        for p in pngs:
            z.write(p, p.name)
    return target


# ---- 이 PC 에 받아 둔 글 -----------------------------------------
def _fingerprint(folder: Path) -> str:
    text = _read(folder / DRAFT) + "\0" + _read(folder / "images.json")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Library:
    def __init__(self, path: Path = LIBRARY):
        self.path = path
        try:
            self.items = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.items = {}

    def _item(self, blog: str, row_id: str) -> dict:
        return self.items.get(f"{blog}|{row_id}", {})

    def folder(self, blog: str, row_id: str) -> Path | None:
        name = self._item(blog, row_id).get("folder")
        path = OUTPUT_DIR / Path(name).name if name else None
        return path if path and (path / DRAFT).exists() else None

    def base(self, blog: str, row_id: str) -> str:
        return self._item(blog, row_id).get("base", "")

    def edited(self, blog: str, row_id: str) -> bool:
        """받은 뒤(또는 마지막으로 저장한 뒤) 이 PC 에서 글이 바뀌었는지."""
        folder = self.folder(blog, row_id)
        return bool(folder) and _fingerprint(folder) != self._item(blog, row_id).get("synced")

    def record(self, blog: str, row_id: str, folder: Path, base: str) -> None:
        self.items[f"{blog}|{row_id}"] = {"folder": folder.name, "base": base, "synced": _fingerprint(folder)}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)


def extract(data: bytes) -> Path:
    """내려받은 작업 파일(zip)을 output/ 에 푼다. 같은 이름 폴더가 있으면 새 이름으로."""
    _, pack_post = _tools()
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "work.zip"
        archive.write_bytes(data)
        try:
            folder = pack_post.extract(archive, suffix=True)
        except (ValueError, OSError, zipfile.BadZipFile) as e:
            raise PostError(f"작업 파일을 풀지 못했습니다: {e}") from e
    if not (folder / DRAFT).exists():
        raise PostError("작업 파일에 초안이 없습니다.")
    return folder
