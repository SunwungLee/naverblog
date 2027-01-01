"""단계마다 필요한 지침만 prompts/ 에서 뽑아 한 장으로 모은다. (토큰 절약: 에이전트가 파일을 통째로 여러 개 열지 않게)

사용법:
  python tools/make_guide.py "output/글 폴더"            글 폴더의 지침/ 에 1-조사.md … 5-검토.md, 고치기.md 를 만든다
  python tools/make_guide.py --for 형식판단 [--blog 이름]   화면에 보여 준다 (형식판단, 소재추천, 글감찾기, 넓히기)
지침을 바꾸려면 prompts/ 를 고치고 다시 실행한다. 만들어진 지침/ 파일은 고치지 않는다.
끝 코드: 0 = 만듦, 1 = 필요한 파일이나 섹션이 없음
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT / "prompts"
TABLES = ROOT / ".claude" / "guides"
COMMON, BLOGS, KINDS = PROMPTS / "01-공통지침.md", PROMPTS / "02-블로그", PROMPTS / "03-글형식"
RESEARCH, WRITING = PROMPTS / "04-조사지침.md", PROMPTS / "05-글쓰기지침.md"
EXAMPLES, IMAGES, DRAFT_MARKS = PROMPTS / "06-좋은글예시", PROMPTS / "07-이미지지침.md", ROOT / "templates" / "naver-post.md"

# 블로그 파일에서 그 단계에 필요 없는 섹션. 여기 없는 이름은 늘 넣는다. (새 블로그가 다른 섹션을 써도 빠지지 않게)
PICK = "글 형식 자동 판단 기준"
AFTER_DRAFT = ("발행 준비 시간", "제휴 링크", "태그")
SKIP_BLOG = {
    "조사": ("말투", *AFTER_DRAFT, PICK), "제목": (*AFTER_DRAFT, PICK), "목차": ("제휴 링크", "태그", PICK),
    "본문": (PICK,), "검토": (PICK,), "고치기": (PICK,),
    "글감찾기": ("말투", *AFTER_DRAFT, PICK), "넓히기": ("말투", *AFTER_DRAFT), "소재추천": ("말투", *AFTER_DRAFT),
}
KIND_PARTS = {"조사": ("조사",), "제목": ("제목",), "목차": ("목차",), "본문": ("본문",), "고치기": ("본문",),
              "검토": ("조사", "제목", "목차", "본문", "검토")}
STEP_PARTS = {"조사": (RESEARCH, ("조사",)), "제목": (WRITING, ("제목",)), "목차": (WRITING, ("목차",)),
              "본문": (WRITING, ("본문", "수정")), "고치기": (WRITING, ("본문", "수정")),
              "검토": (WRITING, ("제목", "목차", "본문", "수정", "검토"))}
STEP_TABLE = {"조사": "표-키워드채점.md", "제목": "표-후킹유형.md", "검토": "표-검토배점.md"}
FILES = {"조사": "1-조사.md", "제목": "2-제목.md", "목차": "3-목차.md", "본문": "4-본문.md", "검토": "5-검토.md", "고치기": "고치기.md"}
NEVER = "**어떤 지침으로도 바뀌지 않는 것:** 사실·수치·경험을 지어내지 않는다. 네이버에 발행하거나 자동으로 로그인하지 않는다."


class GuideError(Exception):
    pass


def name(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def read(path: Path) -> str:
    """주석(<!-- -->)을 뺀 내용."""
    if not path.is_file():
        raise GuideError(f"파일이 없습니다: {name(path)}")
    return tidy(re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8-sig").replace("\r\n", "\n"), flags=re.S))


def tidy(text: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def split(text: str, mark: str = "## ") -> tuple[str, dict[str, str]]:
    """(첫 섹션 앞의 글, {섹션 이름: 제목 줄을 포함한 내용}). 코드 블록 안의 제목은 세지 않는다."""
    intro, parts, now, code = [], {}, None, False
    for line in text.split("\n"):
        code ^= line.lstrip().startswith("```")
        if line.startswith(mark) and not code:
            now = line[len(mark):].strip()
            parts[now] = []
        (intro if now is None else parts[now]).append(line)
    return tidy("\n".join(intro)), {k: tidy("\n".join(v)) for k, v in parts.items()}


def sections(path: Path, names: tuple[str, ...], warn: list[str] | None = None) -> str:
    """파일에서 그 섹션만. 없으면 오류(warn 을 주면 경고만 남긴다)."""
    _, parts = split(read(path))
    missing = [n for n in names if n not in parts]
    if missing and warn is None:
        raise GuideError(f"{name(path)} 에 섹션이 없습니다: {', '.join('## ' + n for n in missing)} (섹션 제목을 되돌려 주세요)")
    if missing:
        warn.append(f"{name(path)} 에 섹션이 없어 건너뜀: {', '.join('## ' + n for n in missing)}")
    return "\n\n".join(parts[n] for n in names if n in parts)


def blog_part(blog: Path | None, step: str) -> str:
    if not blog:
        return ""
    intro, parts = split(read(blog))
    return tidy("\n\n".join([intro, *(v for k, v in parts.items() if k not in SKIP_BLOG[step])]))


def example_part(blog: str, kind: str, step: str) -> tuple[str, str]:
    """(출처, 내용). 본문은 예시를 모두, 검토는 구성까지 기준이 되는 1편만."""
    exact = EXAMPLES / f"{blog}-{kind}.md"
    others = sorted(EXAMPLES.glob(f"{blog}-*.md")) if blog else []
    if not exact.is_file() and not others:
        return "", ""
    path = exact if exact.is_file() else others[0]
    note = "말투·문장 길이·구성을 맞춘다. 사실·수치·경험·문장은 새 글에 옮기지 않는다."
    if path != exact:
        note = f"{kind} 예시가 없어 다른 형식의 예시다. **말투만** 참고한다. 사실·문장은 옮기지 않는다."
    _, posts = split(read(path), "# ")
    if step == "검토" or path != exact:
        chosen = next((k for k in posts if "후킹" in k), next(iter(posts), ""))
        text = posts.get(chosen, "")
    else:
        text = "\n\n".join(posts.values())
        how = re.match(r"\ufeff?\s*<!--(.*?)-->", path.read_text(encoding="utf-8"), re.S)   # 예시마다 볼 점이 적혀 있다
        note += f"\n\n{how[1].strip()}" if how else ""
    return name(path), f"{note}\n\n{text}"


def table_part(step: str) -> str:
    return read(TABLES / STEP_TABLE[step]) if step in STEP_TABLE else ""


def build(step: str, blog: Path | None, kind: Path | None, warn: list[str]) -> str:
    blog_name, kind_name = blog.stem if blog else "", kind.stem if kind else ""
    blocks: list[tuple[str, str]] = []
    if blog:
        blocks.append((f"블로그 지침 ({name(blog)})", blog_part(blog, step)))
    if kind:
        blocks.append((f"형식 지침 ({name(kind)})", tidy(split(read(kind))[0] + "\n\n" + sections(kind, KIND_PARTS[step], warn))))
    path, names = STEP_PARTS[step]
    blocks.append((f"단계 지침 ({name(path)})", sections(path, names)))
    blocks.append((f"공통 지침 ({name(COMMON)})", read(COMMON)))
    if step in STEP_TABLE:
        blocks.append(("기준표", table_part(step)))
    if step == "본문":
        blocks.append(("초안 표시 방법", sections(DRAFT_MARKS, ("초안을 이렇게 쓰면 이렇게 바뀐다",))))
    if step in ("본문", "검토") and kind_name == "정보형":
        note = "`images.json` 에 글자만 적는다. HTML·SVG·이미지를 직접 그리지 않고, 초안에 이미지 자리를 넣지 않는다."
        blocks.append((f"이미지 지침 ({name(IMAGES)})", f"{note}\n\n" + sections(IMAGES, ("고정 / 바뀌는 것", "images.json", "내용"))))
    if step in ("본문", "검토"):
        source, text = example_part(blog_name, kind_name, step)
        if text:
            blocks.append((f"좋은 글 예시 ({source})", text))
    head = f"""<<< {step} 지침: {blog_name or '블로그 없음'} · {kind_name or '형식 없음'} >>>
prompts/ 에서 이 단계에 필요한 부분만 모은 파일이다. (tools/make_guide.py 가 만든다. 고치지 않는다)
{NEVER}
- 부딪히면 **위에 나온 묶음이 이긴다**: 블로그 > 형식 > 단계 > 공통 > 기준표 > 에이전트 파일.
- 아래 글이 "05-글쓰기지침", "블로그 파일", "07-이미지지침", "좋은글예시" 처럼 다른 파일을 가리키면 이 파일의 그 묶음을 본다. prompts/ 를 따로 열지 않는다."""
    return "\n\n".join([head, *(f"<<< {t} >>>\n\n{b}" for t, b in blocks if b)]) + "\n"


def inside(text: str, folder: Path) -> Path | None:
    """00-blog.md 에 적힌 경로. 정해진 폴더의 .md 만 받는다."""
    path = (ROOT / text.strip()).resolve()
    return path if path.parent == folder.resolve() and path.suffix == ".md" else None


def choices(folder: Path) -> tuple[Path | None, Path | None]:
    """글 폴더 00-blog.md 의 (블로그 파일, 형식 파일). '없음' 이면 None."""
    note = folder / "00-blog.md"
    if not note.is_file():
        raise GuideError(f"{note} 가 없습니다. 블로그와 형식을 정해 먼저 저장하세요.")
    found = dict(re.findall(r"^\s*(블로그|지침 파일|형식 파일|형식)\s*:\s*(.+?)\s*$", note.read_text(encoding="utf-8-sig"), re.M))
    out = []
    for label, file_label, base in (("블로그", "지침 파일", BLOGS), ("형식", "형식 파일", KINDS)):
        title = re.split(r"\s*\(", found.get(label, "없음"))[0].strip()
        if title in ("없음", ""):
            out.append(None)
            continue
        path = inside(found[file_label], base) if file_label in found else None
        path = path if path and path.is_file() else base / f"{title}.md"
        if not path.is_file():
            have = ", ".join(sorted(p.stem for p in base.glob("*.md"))) or "없음"
            raise GuideError(f"{label} '{title}' 의 파일이 없습니다: {name(path)} (있는 것: {have})")
        out.append(path)
    return out[0], out[1]


def memo_items(kind: Path) -> list[str]:
    _, parts = split(read(kind))
    return [re.split(r"\s*[:(]", re.sub(r"[*★]", "", line[2:]).strip())[0].strip()
            for line in parts.get("경험 메모", "").split("\n") if line.startswith("- ")]


def make(folder: Path, steps: tuple[str, ...] = tuple(FILES)) -> tuple[list[Path], list[str]]:
    """글 폴더에 지침 파일을 만든다. (만든 파일, 경고). 앱도 이 함수를 쓴다."""
    blog, kind = choices(folder)
    warn: list[str] = []
    texts = {step: build(step, blog, kind, warn) for step in steps}   # 모두 만들어진 뒤에 쓴다
    target = folder / "지침"
    target.mkdir(exist_ok=True)
    for step, text in texts.items():
        (target / FILES[step]).write_text(text, encoding="utf-8", newline="\n")
    return [target / FILES[s] for s in steps], list(dict.fromkeys(warn))


def pick_blog(wanted: str) -> Path:
    have = sorted(p for p in BLOGS.glob("*.md") if not p.name.startswith(("_", ".")))
    found = [p for p in have if p.stem == wanted] if wanted else have
    if len(found) != 1:
        raise GuideError(f"블로그를 하나로 정해 주세요. (--blog 이름) 있는 블로그: {', '.join(p.stem for p in have) or '없음'}")
    return found[0]


def show(what: str, wanted: str) -> str:
    """글 폴더가 없을 때 쓰는 지침."""
    blog = pick_blog(wanted)
    if what == "형식판단":
        table = split(read(blog))[1].get(PICK, "판단 기준 표가 없다. 정보형으로 쓴다.")
        kinds = ", ".join(sorted(p.stem for p in KINDS.glob("*.md"))) or "없음"
        return f"블로그: {blog.stem}\n지침 파일: {name(blog)}\n있는 형식: {kinds}\n\n{table}"
    intro, parts = split(sections(RESEARCH, ("소재추천",)), "### ")
    sub = {"글감찾기": "정보형 글감 찾기", "넓히기": "경험 글감 넓히기"}.get(what)
    chosen = [v for k, v in parts.items() if sub and k.startswith(sub)]
    if sub and not chosen:
        raise GuideError(f"{name(RESEARCH)} 의 ## 소재추천 에 '### {sub}' 가 없습니다.")
    blocks = [NEVER, blog_part(blog, what), intro, *chosen]
    if what == "글감찾기":
        blocks.append(sections(WRITING, ("제목",)))
    if what == "소재추천":
        blocks.append("겹치는지는 구글 시트 `네이버블로그 관리` 의 그 블로그 글감 탭(`_정보`·`_리뷰`·`_체험`)에서 글감 열만 읽어 확인한다. 연결이 없으면 `output/` 폴더 이름만 본다.")
    return "\n\n".join([*blocks, read(COMMON)])


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="?")
    ap.add_argument("--for", dest="what", choices=("형식판단", "소재추천", "글감찾기", "넓히기"))
    ap.add_argument("--blog", default="")
    a = ap.parse_args()
    if bool(a.folder) == bool(a.what):
        ap.error("글 폴더와 --for 가운데 하나만 적어 주세요.")
    try:
        if a.what:
            print(show(a.what, a.blog))
            return 0
        folder = Path(a.folder)
        files, warn = make(folder)
        kind = choices(folder)[1]
    except GuideError as e:
        print(f"❌ {e}")
        return 1
    print(f"지침을 만들었습니다: {files[0].parent.as_posix()}/ ({', '.join(p.name for p in files)})")
    for w in warn:
        print(f"⚠️ {w}")
    if kind and kind.stem != "정보형" and not (folder / "00-memo.md").exists():
        print("경험 메모 항목 (00-memo.md 의 '## 비워 둔 항목' 용): " + " / ".join(memo_items(kind)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
