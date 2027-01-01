"""04-draft.md 를 템플릿에 넣어 최종본(06-final.html)을 만든다. AI 가 HTML 을 옮겨 적지 않게 하는 도구다. (토큰 절약)

혼자 쓰지 않고 check_post.py --finish 가 부른다. 모양(style)은 templates/naver-post.html 의 부품 주석에서 가져온다.
초안 규칙: 첫 줄 "# 제목", "■ 소제목", 빈 줄로 문단, "- "·"1. " 목록, 마크다운 표, **굵게**, [글자](https://주소), "---" 아래 "태그: #a #b"
"""
from __future__ import annotations

import html
import re
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "naver-post.html"
LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
MARK = re.compile(r"\[(?:✍️|🖼️|🔗|확인 필요|자료 필요)[^\]]*\]")
ITEM = re.compile(r"^(?:[-·•]\s+|(\d+)[.)]\s+)(.+)$")
RULE = re.compile(r"^\|[\s:|-]+\|\s*$")
END = re.compile(r"""[.!?…](?:\*\*)?["'”’]?(?:\s*\([^)]*\)|\s*\[\d+\])*$""")  # 문장이 끝난 줄


def _sentences(lines: list[str]) -> list[list[str]]:
    """줄들을 문장 단위로 묶는다. 문장 사이에 빈 줄을 넣기 위해서다."""
    out: list[list[str]] = [[]]
    for line in lines:
        out[-1].append(line)
        if END.search(line) and len(line) >= 8:  # "안녕하세요." 같은 짧은 말은 다음 줄과 붙인다
            out.append([])
    return [x for x in out if x]


def _part(t: str, sample: str) -> str:
    """템플릿 부품 주석에서 예시 글자가 든 줄을 찾아 {} 자리를 만든다."""
    parts = t[t.index("섹션 부품 (글 순서대로 반복)"):]
    line = next(x for x in parts.split("\n") if sample in x)
    return line.strip().replace(sample, "{}")


def _inline(s: str, mark: str) -> str:
    s = re.sub(r"\s*\[\d+\]", "", s)  # 출처 번호
    s = html.escape(s, quote=False)
    s = LINK.sub(lambda m: f'<a href="{m[2].replace(chr(34), "%22")}">{m[1]}</a>', s)  # 주소가 href 밖으로 나가지 않게
    s = MARK.sub(lambda m: mark.format(m[0]), s)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)


def _table(lines: list[str], t: str, mark: str) -> str:
    head, cell = _part(t, ">제목칸<").replace("{}", ">{}<"), _part(t, ">값<").replace("{}", ">{}<")
    out = ["<table" + _part(t, "<table").replace("{}", "")]
    for n, line in enumerate(x for x in lines if not RULE.match(x)):
        cells = [_inline(c.strip(), mark) for c in line.strip().strip("|").split("|")]
        out.append("  <tr>" + "".join((cell if n else head).format(c) for c in cells) + "</tr>")
    return "\n".join(out + ["</table>"])


def _body(text: str, t: str) -> str:
    para, item, notice, mark = _part(t, "문장</p>"), _part(t, "· 항목"), _part(t, "고지 문장"), _part(t, "[확인 필요]")
    para = para.replace("{}", "{}</p>")
    blank = _part(t, "&nbsp;</p>").replace("{}", "&nbsp;</p>")  # 네이버는 여백(margin)을 버린다. 빈 줄을 실제 문단으로 넣는다
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [x.strip() for x in block.split("\n") if x.strip()]
        while lines:
            kind = lambda x: "표" if x.startswith("|") else "목록" if ITEM.match(x) else "글"
            n = next((i for i, x in enumerate(lines) if kind(x) != kind(lines[0])), len(lines))
            run, now, lines = lines[:n], kind(lines[0]), lines[n:]
            if now == "표":
                out += [_table(run, t, mark), blank]
            elif now == "목록":
                rows = [(f"{m[1]}. " if m[1] else "· ") + _inline(m[2], mark) for m in map(ITEM.match, run)]
                out += [item.format(r) for r in rows] + [blank]
            elif not out and len(run) == 1 and re.fullmatch(r"\*\*[^*]+\*\*", run[0]) and re.search("수수료|협찬|제공받|대가", run[0]):
                out += [notice.format(_inline(run[0].strip("*"), mark)), blank]
            else:
                for one in _sentences(run):
                    out += [para.format("<br>".join(_inline(x, mark) for x in one)), blank]
    return "\n".join(out[:-1] if out and out[-1] == blank else out)


def captures(memo: str) -> list[list[str]]:
    """'---' 아래 '## 캡처할 곳' 의 '- 소제목 | 기관 「자료」 | 주소 | 찾을 곳' 줄들."""
    part = re.search(r"^##\s*캡처할 곳[ \t]*\n(.*?)(?=^##\s|\Z)", memo, re.M | re.S)
    return [[c.strip() for c in m[1].split("|")] for m in re.finditer(r"^-\s+(.+)$", part[1] if part else "", re.M)]


def _proof(memo: str, t: str) -> str:
    """사람이 직접 캡처하러 갈 곳 목록. 본문(#content) 밖에 두어 복사되지 않는다."""
    rows = [r for r in captures(memo) if len(r) == 4]
    if not rows:
        return ""
    item = re.search(r'^<li>.*</li>$', t, re.M)[0]
    out = []
    for where, source, url, spot in rows:
        url = html.escape(url if url.startswith(("https://", "http://")) else "")
        out.append(item.replace("{소제목}", html.escape(where)).replace("{자료}", html.escape(source))
                   .replace("{주소}", url).replace("{찾을 곳}", html.escape(spot)))
    head = re.search(r'^<div class="proof">.*$', t, re.M)[0]
    return head + "\n<ol>\n" + "\n".join(out) + "\n</ol>\n</div>"


def build(folder: Path) -> Path:
    t = TEMPLATE.read_text(encoding="utf-8")
    raw = (folder / "04-draft.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    body, _, memo = raw.partition("\n---")
    first, _, rest = body.strip().partition("\n")
    title = html.escape(first.lstrip("# ").strip(), quote=False)
    tags = re.search(r"^\**태그\**:\**\s*(#.+)$", memo, re.M)
    if not first.startswith("#") or not tags:
        raise SystemExit("❌ 04-draft.md 첫 줄이 '# 제목' 이 아니거나, '---' 아래에 '태그: #…' 줄이 없습니다.")
    intro, *parts = re.split(r"^■\s*", rest, flags=re.M)
    secs = [("", intro)] if intro.strip() else []
    secs += [(p.partition("\n")[0].strip(), p.partition("\n")[2]) for p in parts]
    blocks = []
    for h, b in secs:
        h = html.escape(re.sub(r"\*\*|\s*\[\d+\]", "", h), quote=False)
        head = f'  <div class="sec-title">{h}</div>\n' if h else ""
        blocks.append(f'<div class="sec">\n{head}  <div class="sec-body">\n{_body(b, t)}\n  </div>\n</div>')
    content = "\n\n".join(blocks)
    version = re.search(r"<!-- naver-post-template v\d+ -->", t)[0]
    page = re.sub(r"<!--.*?-->\n?", "", t, flags=re.S).replace("<!DOCTYPE html>\n", f"<!DOCTYPE html>\n{version}\n", 1)
    page = page.replace("{{제목}}", title).replace("{{섹션들}}", content).replace("{{캡처목록}}", _proof(memo, t))
    page = re.sub(r"\{\{#태그[^}]*\}\}", lambda _: html.escape(tags[1].strip(), quote=False), page)
    out = folder / "06-final.html"
    out.write_text(page, encoding="utf-8")
    return out


def mark_stale(final: Path, reason: str) -> None:
    """이미 있는 최종본 맨 위에 경고 줄을 단다. (다시 --finish 하면 새 파일로 바뀌어 사라진다)"""
    page = final.read_text(encoding="utf-8")
    line = _part(TEMPLATE.read_text(encoding="utf-8"), "⚠️ 이전 버전입니다. 최신 검토 불합격 — 발행하지 마세요.").format("⚠️ 이전 버전입니다. " + html.escape(reason))
    page = re.sub(r'<p style="background:#ffe0e0[^\n]*\n', "", page)
    final.write_text(page.replace('<div class="bar">', line + '\n<div class="bar">', 1), encoding="utf-8")
