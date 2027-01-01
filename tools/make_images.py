"""정보형 글의 대표 이미지와 인포그래픽(1080×1080 PNG)을 만든다.

    python tools/make_images.py "output/글 폴더"          # 폴더의 images.json → 같은 폴더의 00-대표.png, 01-본문.png …

images.json 에 "근거" 가 있으면 공식 PDF 의 해당 부분도 01-출처.png … 로 만든다. (capture_pdf.py)
틀(위치·크기·글꼴·색)은 이 파일에 고정되어 있고, images.json 에는 글자만 적는다.
쓰는 법은 prompts/07-이미지지침.md. Chrome 이나 Edge 가 있으면 된다. ("근거" 캡처에는 poppler 도 필요)
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture_pdf  # noqa: E402

FONTS = Path(__file__).resolve().parent.parent / "templates" / "images" / "fonts"
SIZE = 1080

# ── 고정 값 ──────────────────────────────────────────────
SERIES = {"글로리파파": "아빠의 육아 노트"}  # 블로그별 대표 머리글. 없는 블로그는 분류만 적는다
# 색은 라벤더 하나로 통일 (블로그 대문 색). 분류가 달라도 바꾸지 않는다
ACCENT, MARKER = "#7D63A8", "#E0D3F0"  # 글자·선 강조색, 형광펜
COVER_BG, BODY_BG = "#D4C4E4", "#F4F0F9"
DOTS = ("#B9A3D6", "#E9E0F5")  # 대표의 동그라미
# 펜 그림 (320×240, 선 굵기 5). {c} = 강조색
DRAWINGS = {
    "달력": '<path d="M40 52Q150 44 266 54L262 204Q150 212 44 202Z"/><path d="M41 92Q150 86 265 93M90 34 88 66M214 36 216 68M78 124h24M136 123h24M194 125h24M78 164h24M194 163h24"/><ellipse cx="149" cy="164" rx="32" ry="24" stroke="{c}" stroke-width="7" transform="rotate(-9 149 164)"/>',
    "동전": '<ellipse cx="118" cy="170" rx="72" ry="24"/><path d="M46 170v30c2 30 142 32 144 0v-30M46 140v30M190 140v30"/><ellipse cx="118" cy="140" rx="72" ry="24"/><circle cx="220" cy="92" r="54" stroke="{c}" stroke-width="7"/><path d="M200 78l10 30 10-26 10 26 10-30M196 90h48" stroke="{c}"/>',
    "젖병": '<path d="M122 84Q116 206 128 214Q160 222 192 212Q204 204 198 84Z"/><path d="M116 64h88v20h-88zM140 64Q136 44 150 38Q148 18 160 18Q172 18 170 38Q184 44 180 64"/><path d="M124 118h24M123 146h16M124 174h24"/><path d="M122 140Q160 128 198 142" stroke="{c}" stroke-width="7"/>',
    "양말": '<path d="M70 40h62l-4 98Q130 190 92 204Q44 214 40 184Q38 160 72 140Z"/><path d="M188 58h62l4 98Q262 180 288 190Q292 220 252 220Q204 214 192 180Z"/><path d="M70 66h61M188 84h63" stroke="{c}" stroke-width="7"/>',
    "체온계": '<path d="M84 206Q62 188 76 166L210 40Q236 24 252 46Q266 68 244 86L114 208Q100 220 84 206Z"/><path d="M150 118l14 14M174 96l14 14M198 74l14 14"/><path d="M98 186l60-56" stroke="{c}" stroke-width="9"/>',
    "시계": '<circle cx="160" cy="128" r="88"/><path d="M160 52v14M160 190v14M84 128h14M222 128h14M88 56 62 82M232 56l26 26"/><path d="M160 80v50l36 24" stroke="{c}" stroke-width="8"/>',
    "서류": '<path d="M84 30h112l42 44v140q-80 6-156 0Z"/><path d="M196 30v44h42M112 98h70M112 130h100M112 162h56"/><path d="M168 182l18 18 44-50" stroke="{c}" stroke-width="9"/>',
    "집": '<path d="M44 122 160 36l118 88M72 106v104q90 6 178 0V108M214 76V46h28v52"/><path d="M134 212v-64h52v64" stroke="{c}" stroke-width="7"/>',
}
# ─────────────────────────────────────────────────────────

errors: list[str] = []


def text(data: dict, key: str, limit: int, where: str, required: bool = True) -> str:
    v = data.get(key, "")
    if not isinstance(v, str):
        errors.append(f"{where} '{key}': 따옴표로 묶은 글자를 넣어 주세요 (지금: {json.dumps(v, ensure_ascii=False)})")
        return ""
    v = v.strip()
    if required and not v:
        errors.append(f"{where} '{key}': 칸이 비었어요")
    if len(v) > limit:
        errors.append(f"{where} '{key}': {limit}자 이내로 써 주세요 (지금 {len(v)}자: {v})")
    return html.escape(v)


def items(data: dict, key: str, low: int, high: int, where: str) -> list:
    v = data.get(key, [])
    if not isinstance(v, list):
        errors.append(f"{where} '{key}': [ ] 로 묶은 목록이어야 해요")
        return []
    if not low <= len(v) <= high:
        errors.append(f"{where} '{key}': {low}~{high}개여야 해요 (지금 {len(v)}개)")
    return v[:high]


def cells(row, limits: list, where: str) -> tuple[list, bool]:
    """항목 한 줄 [글자, …, 강조(선택)] 을 확인해 (글자들, 강조) 를 돌려준다."""
    n = len(limits)
    if not (isinstance(row, list) and len(row) in (n, n + 1) and (len(row) == n or isinstance(row[n], bool))):
        shape = ", ".join(name for name, _ in limits)
        errors.append(f"{where} '항목': 한 줄은 [{shape}] 또는 [{shape}, true] 여야 해요 (지금: {json.dumps(row, ensure_ascii=False)})")
        return [""] * n, False
    return [text({name: row[i]}, name, limit, where) for i, (name, limit) in enumerate(limits)], len(row) > n and row[n]


def box(x: int, y: int, w: int, body: str, style: str = "", cls: str = "fit") -> str:
    return f'<div class="a {cls}" style="left:{x}px;top:{y}px;width:{w}px;{style}">{body}</div>'


def page(body: str, blog: str, basis: str, is_cover: bool) -> str:
    faces = "".join(
        f"@font-face{{font-family:{fam};font-weight:{w};src:url('{(FONTS / f).as_uri()}')}}"
        for fam, w, f in (("P", 400, "Pretendard-Regular.woff2"), ("P", 800, "Pretendard-ExtraBold.woff2"),
                          ("G", 700, "gaegu-latin-700-normal.woff2"), ("K", 700, "gaegu-korean-700-normal.woff2"))
    )
    css = faces + f"""*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{SIZE}px;height:{SIZE}px;overflow:hidden;background:{COVER_BG if is_cover else BODY_BG};color:#2B2A28;font-family:P;word-break:keep-all}}
.a{{position:absolute}}.fit{{white-space:nowrap;overflow:hidden}}.h{{font-family:G,K;font-weight:700}}
.c{{color:{ACCENT}}}.b{{font-weight:800}}
.hl{{background:linear-gradient(transparent 58%,{MARKER} 58%,{MARKER} 94%,transparent 94%);padding:0 6px;margin:0 -6px}}"""
    paper = '<div class="a" style="left:64px;top:76px;width:952px;height:940px;background:#FFFEFC;box-shadow:0 6px 24px rgba(50,45,60,.10)"></div>'
    if is_cover:  # 테이프와 동그라미는 대표에만. 동그라미는 다른 두 분류의 바탕색
        paper += (f'<div class="a" style="left:430px;top:52px;width:220px;height:54px;background:{ACCENT};opacity:.35;transform:rotate(-2.5deg)"></div>'
                  f'<div class="a" style="left:958px;top:118px;width:96px;height:96px;border-radius:50%;background:{DOTS[0]}"></div>'
                  f'<div class="a" style="left:28px;top:790px;width:72px;height:72px;border-radius:50%;background:{DOTS[1]}"></div>')
    sign = box(128, 945, 480, html.escape(blog), "font-size:36px;line-height:1.2", "fit h")  # 모든 이미지에 블로그 이름
    stamp = box(628, 946, 324, f"{basis} 기준", "font-size:26px;color:#8B8478;text-align:right")
    # 글자가 칸을 넘으면 body 에 표시를 남긴다
    check = """<script>document.fonts.ready.then(()=>{const o=[...document.querySelectorAll('.fit')]
.filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>e.innerText.trim().replace(/\\s+/g,' '));
document.body.setAttribute('data-over',encodeURIComponent(o.join(' / ')))})</script>"""
    return f'<!doctype html><meta charset="utf-8"><style>{css}</style><body>{paper}{body}{sign}{stamp}{check}</body>'


def marked(d: dict, where: str) -> str:
    """제목에서 '강조' 낱말에 형광펜. 글자로 바꾸기 전에 나눠야 & 같은 기호가 깨지지 않는다."""
    title = html.unescape(text(d, "제목", 16, where))
    word = html.unescape(text(d, "강조", 16, where, required=False))
    if not word:
        return html.escape(title)
    if word not in title:
        errors.append(f"{where} '강조': 제목에 없는 말이에요 ({word})")
        return html.escape(title)
    head, _, tail = title.partition(word)
    return f'{html.escape(head)}<span class="hl">{html.escape(word)}</span>{html.escape(tail)}'


def cover(d: dict, kind: str, blog: str) -> str:
    w = "대표"
    lines = [text({"제목 줄": x}, "제목 줄", 10, w) for x in items(d, "제목", 3, 3, w)]
    if len(lines) == 3:
        lines[1] = f'<span class="hl">{lines[1]}</span>'
    drawing = DRAWINGS.get(str(d.get("그림", "")))
    if not drawing:
        errors.append(f"{w} '그림': {', '.join(DRAWINGS)} 중 하나")
    return (box(128, 150, 824, " · ".join(x for x in (SERIES.get(blog), kind) if x), "font-size:42px", "fit h c")
            + box(128, 250, 824, "<br>".join(lines), "font-size:104px;line-height:1.28;letter-spacing:-3px", "fit b")
            + box(128, 710, 500, text(d, "설명", 18, w), "font-size:40px;color:#6D675D")
            + f'<svg class="a" style="left:640px;top:690px" width="320" height="240" viewBox="0 0 320 240" fill="none" stroke="#2B2A28" stroke-width="5" stroke-linecap="round" stroke-linejoin="round">{(drawing or "").replace("{c}", ACCENT)}</svg>')


def info(d: dict, w: str) -> str:
    shape = d.get("모양", "")
    title = marked(d, w)
    out = (box(128, 152, 824, text(d, "머리말", 16, w), "font-size:42px", "fit h c")
           + box(128, 224, 824, title, "font-size:64px;letter-spacing:-2px", "fit b"))
    memo = [text({"메모": x}, "메모", 22, w) for x in items(d, "메모", 0, 2, w)]
    if memo:
        out += box(128, 815, 824, "<br>".join(memo), "font-size:40px;line-height:1.3;transform:rotate(-1.5deg)", "fit h")
    top, height = 360, 435
    line = "border-bottom:3px dashed #D8D0C0;"

    if shape == "줄표":  # 항목: [왼쪽, 오른쪽, 강조?]
        rows = items(d, "항목", 2, 4, w)
        h = height // max(len(rows), 1)
        for i, r in enumerate(rows):
            (left, right), on = cells(r, [("왼쪽", 16), ("오른쪽", 9)], w)
            out += box(128, top + i * h, 824, f'<span>{left}</span><span class="b {"c" if on else ""}" style="{"" if on else "color:#A49D92"}">{right}</span>',
                       f"height:{h}px;{line}display:flex;align-items:center;justify-content:space-between;font-size:42px")
    elif shape == "흐름":  # 항목: [때, 할 일, 강조?]
        rows = items(d, "항목", 2, 4, w)
        h = height // max(len(rows), 1)
        out += f'<div class="a" style="left:146px;top:{top + h // 2}px;width:4px;height:{h * (len(rows) - 1)}px;background:#D8D0C0"></div>'
        for i, r in enumerate(rows):
            (when, todo), on = cells(r, [("때", 10), ("할 일", 13)], w)
            y = top + i * h + h // 2
            out += f'<div class="a" style="left:132px;top:{y - 16}px;width:32px;height:32px;border-radius:50%;border:5px solid #2B2A28;background:{"var(--c)" if on else "#FFFDF8"}"></div>'
            out += box(200, y - 30, 270, when, "font-size:40px", "fit b c" if on else "fit b")
            out += box(490, y - 28, 462, todo, "font-size:38px")
    elif shape == "체크":  # 항목: 문장
        rows = items(d, "항목", 2, 4, w)
        h = height // max(len(rows), 1)
        for i, r in enumerate(rows):
            y = top + i * h + h // 2
            out += f'<svg class="a" style="left:128px;top:{y - 36}px" width="72" height="72" fill="none" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"><path d="M12 18h44l-2 44H14Z" stroke="#2B2A28"/><path d="M22 38l13 14L66 10" stroke="var(--c)" stroke-width="8"/></svg>'
            out += box(230, y - 28, 722, text({"항목": r}, "항목", 19, w), "font-size:40px")
    elif shape == "비교":  # 항목: [이름, 큰 값, 설명, 강조?] 2개
        out += f'<div class="a" style="left:540px;top:{top + 20}px;width:0;height:400px;border-left:3px dashed #D8D0C0"></div>'
        for i, r in enumerate(items(d, "항목", 2, 2, w)):
            (name, value, note), on = cells(r, [("이름", 10), ("값", 6), ("설명", 12)], w)
            x = 128 + i * 440
            out += box(x, top + 70, 384, name, "font-size:40px;text-align:center")
            out += box(x, top + 160, 384, value, "font-size:80px;text-align:center", "fit b c" if on else "fit b")
            out += box(x, top + 300, 384, note, "font-size:36px;text-align:center;color:#6D675D")
    elif shape == "큰숫자":  # 값, 설명(2줄까지)
        out += box(128, top + 50, 824, f'<span class="hl">{text(d, "값", 8, w)}</span>', "font-size:170px;line-height:1.2;letter-spacing:-4px", "fit b")
        sub = [text({"설명": x}, "설명", 20, w) for x in items(d, "설명", 1, 2, w)]
        out += box(128, top + 300, 824, "<br>".join(sub), "font-size:44px;line-height:1.5")
    else:
        errors.append(f"{w}: '모양' 은 줄표, 흐름, 체크, 비교, 큰숫자 중 하나")
    return out


def blog_name(folder: Path, data: dict) -> str:
    """글 폴더 00-blog.md 의 '블로그: 이름'. 그 파일이 없을 때만 images.json 의 '블로그'."""
    f = folder / "00-blog.md"
    if f.is_file():
        m = re.search(r"^블로그:[ \t]*(.+?)[ \t]*$", f.read_text(encoding="utf-8-sig"), re.M)
        name = m[1] if m else ""
    else:
        name = str(data.get("블로그", "")).strip()
    if not name or name == "없음" or len(name) > 14:
        errors.append("블로그 이름을 알 수 없어요. 00-blog.md 의 '블로그: 이름' (14자 이내)을 확인해 주세요")
    return name


def find_browser() -> str:
    tries = [os.environ.get("CHROME_PATH"), "/opt/pw-browsers/chromium"]
    tries += [shutil.which(n) for n in ("chrome", "google-chrome", "chromium", "msedge")]
    for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if os.environ.get(base):
            tries += [os.path.join(os.environ[base], p) for p in
                      (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe")]
    tries.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    for t in tries:
        if t and os.path.isfile(t):
            return t
    sys.exit("Chrome 이나 Edge 를 찾지 못했어요. CHROME_PATH 에 실행 파일 위치를 넣어 주세요.")


def run(browser: str, profile: str, src: Path, *args: str, height: int = SIZE) -> str:
    cmd = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
           f"--user-data-dir={profile}", f"--window-size={SIZE},{height}", "--virtual-time-budget=5000"]
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        cmd.append("--no-sandbox")
    r = subprocess.run(cmd + [*args, src.as_uri()], capture_output=True, timeout=90)
    return r.stdout.decode("utf-8", "replace")


def captures(data: dict, sections: int, blog: str, out: Path, tmp: Path) -> tuple[list, set]:
    """"근거" 항목을 (이름, HTML 파일, 높이) 로. 둘째 값은 새로 못 만들어 남겨 둘 예전 이미지 이름."""
    made, keep, used = [], set(), set()
    font = (FONTS / "Pretendard-Regular.woff2").as_uri()
    for i, item in enumerate(items(data, "근거", 0, 3, "공통"), 1):
        where = f"근거 {i}"
        n = item.get("번호") if isinstance(item, dict) else None
        if type(n) is not int or not 1 <= n <= sections or n in used:
            errors.append(f"{where} '번호': 1~{sections} 의 소제목 번호를 겹치지 않게 적어 주세요")
            continue
        used.add(n)
        name = f"{n:02d}-출처"
        work = tmp / name
        work.mkdir()
        try:
            content, height = capture_pdf.capture(item, blog, work, font)
        except capture_pdf.Skip as e:
            if (out / f"{name}.png").is_file():
                keep.add(f"{name}.png")
                print(f"⚠️ {where}: {e}. 전에 만든 {name}.png 를 그대로 둬요")
            else:
                errors.append(f"{where}: {e}")
            continue
        except ValueError as e:
            errors.append(f"{where}: {e}")
            continue
        src = work / "page.html"
        src.write_text(content, encoding="utf-8")
        made.append((name, src, height))
    return made, keep


def main() -> None:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    folder = Path(sys.argv[1]).resolve()
    try:
        data = json.loads((folder / "images.json").read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        sys.exit(f"{folder / 'images.json'} 파일이 없어요")
    except json.JSONDecodeError as e:
        sys.exit(f"images.json {e.lineno}번째 줄의 형식이 틀렸어요. 쉼표·따옴표·괄호를 확인해 주세요")
    if not (isinstance(data, dict) and isinstance(data.get("대표"), dict)
            and isinstance(data.get("본문"), list) and all(isinstance(x, dict) for x in data["본문"])):
        sys.exit('images.json 은 {"분류": …, "기준": …, "대표": {…}, "본문": [{…}]} 모양이어야 해요')
    kind = text(data, "분류", 8, "공통")
    blog = blog_name(folder, data)
    basis = text(data, "기준", 14, "공통").removesuffix("기준").strip()
    pages = [("00-대표", cover(data["대표"], kind, blog))]
    body = items(data, "본문", 1, 5, "공통")
    pages += [(f"{i:02d}-본문", info(d, f"본문 {i}")) for i, d in enumerate(body, 1)]
    for a, b in zip(body, body[1:]):
        if a.get("모양") == b.get("모양"):
            errors.append(f"'{a.get('모양', '')}' 모양이 연달아 나와요. 하나를 다른 모양으로 바꿔 주세요")
    if errors:
        sys.exit("\n".join(errors))

    browser = find_browser()
    out = folder  # 최종본 HTML 과 같은 곳
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        made = []
        for name, content in pages:
            src = Path(tmp) / f"{name}.html"
            src.write_text(page(content, blog, basis, name.endswith("대표")).replace("var(--c)", ACCENT), encoding="utf-8")
            over = re.search(r'data-over="([^"]*)"', run(browser, tmp, src, "--dump-dom"))
            if not over:
                sys.exit(f"{name}: 브라우저가 화면을 그리지 못했어요")
            if over[1]:
                from urllib.parse import unquote
                errors.append(f"{name}: 글자가 칸을 넘어요. 더 짧게 써 주세요 → {unquote(over[1])}")
            made.append((name, src, SIZE))
        proofs, keep = captures(data, len(body), blog, out, Path(tmp))
        made += proofs
        if errors:
            sys.exit("\n".join(errors))
        for old in out.glob("*.png"):
            if re.fullmatch(r"\d\d-(대표|본문|출처)\.png", old.name) and old.name not in keep:
                old.unlink()
        for name, src, height in made:
            png = out / f"{name}.png"
            run(browser, tmp, src, f"--screenshot={png}", height=height)
            if not png.is_file():
                sys.exit(f"{name}: PNG 를 저장하지 못했어요")
            print(png)


if __name__ == "__main__":
    main()
