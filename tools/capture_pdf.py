"""공식 자료 PDF 에서 근거 문장·표가 있는 부분만 잘라 출처를 붙인 이미지의 재료를 만든다.

혼자 쓰지 않고 make_images.py 가 images.json 의 "근거" 를 읽어 부른다. 쓰는 법은 prompts/07-이미지지침.md.
PDF 를 읽으려면 poppler(pdftoppm, pdftotext, pdftohtml)가 필요하다.
"""
from __future__ import annotations

import html
import re
import shutil
import subprocess
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

import fetch_source

WIDTH, MARGIN = 1080, 40
MAX_PART = 0.45          # 한 쪽 높이의 이 비율까지만 자른다 (쪽 전체를 옮기지 않는다)
LICENSES = ("공공누리 1유형",)
POPPLER = ("pdftoppm", "pdftotext", "pdftohtml")


class Skip(Exception):
    """이 PC 에 도구가 없거나 자료를 못 받음. 전에 만든 이미지가 있으면 그대로 둔다."""


def official(url: str) -> bool:
    p = urllib.parse.urlsplit(url)
    host = (p.hostname or "").lower()
    return p.scheme == "https" and (host in ("korea.kr", "eiec.kdi.re.kr") or host.endswith((".go.kr", ".korea.kr")))


def squash(s: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s))


def run(*cmd: str) -> bytes:
    r = subprocess.run(cmd, capture_output=True, timeout=90)
    if r.returncode:
        raise ValueError(f"PDF 를 읽지 못했어요 ({cmd[0]})")
    return r.stdout


def read_pages(pdf: Path) -> list[dict]:
    """쪽마다 {w, h, words: [(x0, y0, x1, y1, 줄 번호, 글자)]}"""
    raw = run("pdftotext", "-bbox-layout", str(pdf), "-").decode("utf-8", "replace")
    raw = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", raw)  # 한글 문서 PDF 에 섞인 제어 문자
    ns = "{http://www.w3.org/1999/xhtml}"
    pages = []
    for page in ET.fromstring(raw).iter(f"{ns}page"):
        words = []
        for n, line in enumerate(page.iter(f"{ns}line")):
            for w in line.iter(f"{ns}word"):
                box = [float(w.get(k)) for k in ("xMin", "yMin", "xMax", "yMax")]
                words.append((*box, n, squash(w.text or "")))
        pages.append({"w": float(page.get("width")), "h": float(page.get("height")), "words": words})
    return pages


def find(words: list, phrase: str, min_y: float = -1) -> list | None:
    """띄어쓰기·줄바꿈을 무시하고 phrase 가 걸친 낱말들. min_y 아래에서 처음 나온 곳."""
    text, owner = "", []
    for w in words:
        if w[3] < min_y:
            continue
        text += w[5]
        owner += [w] * len(w[5])
    i = text.find(squash(phrase))
    if i < 0:
        return None
    return list(dict.fromkeys(owner[i:i + len(squash(phrase))]))


def pictures(pdf: Path, page: int, width: float, tmp: Path) -> list[tuple]:
    """그 쪽의 사진·로고 위치 (PDF 단위). 아주 작은 글머리 그림은 뺀다."""
    out = tmp / "pictures.xml"
    run("pdftohtml", "-xml", "-f", str(page), "-l", str(page), str(pdf), str(out))
    raw = out.read_text(encoding="utf-8", errors="replace")
    size = re.search(r'<page number="\d+"[^>]*\bwidth="(\d+)"', raw)
    scale = width / float(size[1]) if size else 1.0
    found = []
    for m in re.finditer(r"<image ([^>]*)>", raw):
        a = dict(re.findall(r'(\w+)="(-?\d+)"', m[1]))
        x, y, w, h = (int(a.get(k, 0)) * scale for k in ("left", "top", "width", "height"))
        if min(w, h) > 12:
            found.append((x, y, x + w, y + h))
    return found


def capture(item: dict, blog: str, tmp: Path, font: str) -> tuple[str, int]:
    """(1080px 폭 HTML, 높이). 틀린 값은 ValueError, 도구·접속 문제는 Skip."""
    url, start = str(item.get("주소", "")).strip(), str(item.get("시작", "")).strip()
    end = str(item.get("끝", "")).strip() or start
    org, title, date = (str(item.get(k, "")).strip() for k in ("기관", "자료", "날짜"))
    marks = item.get("강조", [])
    if not all((url, start, org, title, date)):
        raise ValueError("주소, 시작, 기관, 자료, 날짜를 모두 적어 주세요")
    if not official(url):
        raise ValueError(f"정부·공공기관 주소의 PDF 만 캡처해요 ({url})")
    if item.get("이용조건") not in LICENSES:
        raise ValueError(f"'이용조건' 이 {', '.join(LICENSES)} 로 확인된 자료만 캡처해요. 확인이 안 되면 이 항목을 빼고 링크만 거세요")
    if not isinstance(marks, list) or not all(isinstance(x, str) and x.strip() for x in marks):
        raise ValueError("'강조' 는 [\"낱말\"] 모양이어야 해요")
    if any(shutil.which(x) is None for x in POPPLER):
        raise Skip("이 PC 에 PDF 도구(poppler)가 없어요")
    try:
        raw = fetch_source.get(url)
    except SystemExit:
        raise Skip(f"자료를 받지 못했어요 ({url})")
    if not raw.startswith(b"%PDF"):
        raise ValueError("PDF 파일이 아니에요. 첨부파일의 PDF 주소를 적어 주세요")
    pdf = tmp / "source.pdf"
    pdf.write_bytes(raw)

    pages = read_pages(pdf)
    wanted = item.get("쪽")
    for number, page in enumerate(pages, 1):
        if wanted and number != wanted:
            continue
        first = find(page["words"], start)
        if first:
            break
    else:
        raise ValueError(f"'시작' 문구를 PDF 에서 찾지 못했어요: {start}")
    top_word = min(w[1] for w in first)
    last = find(page["words"], end, top_word - 1)
    if not last:
        raise ValueError(f"'끝' 문구가 {number}쪽의 '시작' 아래에 없어요: {end}")

    top = max(0, top_word - 8)
    bottom = min(page["h"], max(w[3] for w in last) + 8)
    if bottom - top > page["h"] * MAX_PART:
        raise ValueError(f"자를 부분이 너무 커요 (쪽의 {round((bottom - top) / page['h'] * 100)}%). 핵심 문장·표만 남게 '시작'·'끝' 을 좁혀 주세요")
    left = max(0, min(w[0] for w in page["words"]) - 10)
    right = min(page["w"], max(w[2] for w in page["words"]) + 10)
    if any(x0 < right and x1 > left and y0 < bottom and y1 > top
           for x0, y0, x1, y1 in pictures(pdf, number, page["w"], tmp)):
        raise ValueError("자를 부분에 사진·로고가 있어요. 글과 표만 들어가게 '시작'·'끝' 을 바꿔 주세요")

    scale = (WIDTH - 2 * MARGIN) / (right - left)
    px = lambda v: round(v * scale)
    w, h = WIDTH - 2 * MARGIN, px(bottom - top)
    run("pdftoppm", "-png", "-singlefile", "-f", str(number), "-l", str(number), "-r", f"{72 * scale:.3f}",
        "-x", str(px(left)), "-y", str(px(top)), "-W", str(w), "-H", str(h), str(pdf), str(tmp / "crop"))

    boxes = ""
    for phrase in marks:
        hit = find([x for x in page["words"] if x[1] >= top - 1 and x[3] <= bottom + 1], phrase)
        if not hit:
            raise ValueError(f"'강조' 문구가 자른 부분에 없어요: {phrase}")
        for line in {x[4] for x in hit}:
            row = [x for x in hit if x[4] == line]
            x0, y0, x1, y1 = min(x[0] for x in row), min(x[1] for x in row), max(x[2] for x in row), max(x[3] for x in row)
            boxes += (f'<i style="left:{MARGIN + px(x0 - left) - 3}px;top:{MARGIN + px(y0 - top)}px;'
                      f'width:{px(x1 - x0) + 6}px;height:{px(y1 - y0)}px"></i>')

    height = MARGIN + h + 150
    credit = f"출처: {org} 「{title}」 ({date})"
    page_html = f"""<!doctype html><meta charset="utf-8"><style>@font-face{{font-family:P;src:url('{font}')}}
*{{margin:0;padding:0;box-sizing:border-box}}html,body{{width:{WIDTH}px;height:{height}px;overflow:hidden;background:#fff;font-family:P;word-break:keep-all}}
img,i,div{{position:absolute}}i{{background:#E0D3F0;mix-blend-mode:multiply}}</style><body>
<img src="{(tmp / 'crop.png').as_uri()}" style="left:{MARGIN}px;top:{MARGIN}px;width:{w}px;height:{h}px">{boxes}
<div style="left:{MARGIN}px;top:{MARGIN + h + 20}px;width:{w}px;border-top:2px solid #D8D0C0;padding-top:12px;font-size:25px;line-height:1.4;color:#4A463F">{html.escape(credit)}<br>
<span style="color:#8B8478">공공누리 1유형 · 원문 {number}쪽 일부 발췌, 형광 표시 추가 · {html.escape(blog)}</span></div></body>"""
    return page_html, height
