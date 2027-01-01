"""정보형 글의 대표 이미지와 인포그래픽(1080×1080 PNG)을 만든다.

    python tools/make_images.py "output/글 폴더"          # 폴더의 images.json → 폴더의 images/*.png

틀(위치·크기·글꼴·색)은 이 파일에 고정되어 있고, images.json 에는 글자만 적는다.
쓰는 법은 prompts/07-이미지지침.md. 설치할 것은 없고 Chrome 이나 Edge 가 있으면 된다.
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

FONTS = Path(__file__).resolve().parent.parent / "templates" / "images" / "fonts"
SIZE = 1080

# ── 고정 값 ──────────────────────────────────────────────
SERIES = "아빠의 육아 노트"
SIGN = "GloryPAPA 영광아빠"
COLORS = {  # 분류 → (강조색, 형광펜, 대표 바탕, 본문 바탕). 블로그 대문의 파스텔 톤
    "지원제도": ("#7D63A8", "#E0D3F0", "#D4C4E4", "#F4F0F9"),  # 라벤더
    "건강·발달": ("#4F8562", "#D3E8D2", "#BEDBC0", "#EFF6EF"),  # 세이지
    "시기·방법": ("#327C95", "#CBE8F1", "#BCE0EC", "#EEF7FA"),  # 하늘
}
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
    v = str(data.get(key, "")).strip()
    if required and not v:
        errors.append(f"{where}: '{key}' 칸이 비었어요")
    if len(v) > limit:
        errors.append(f"{where}: '{key}' 는 {limit}자 이내 (지금 {len(v)}자: {v})")
    return html.escape(v)


def items(data: dict, key: str, low: int, high: int, where: str) -> list:
    v = data.get(key) or []
    if not low <= len(v) <= high:
        errors.append(f"{where}: '{key}' 는 {low}~{high}개 (지금 {len(v)}개)")
    return v[:high]


def box(x: int, y: int, w: int, body: str, style: str = "", cls: str = "fit") -> str:
    return f'<div class="a {cls}" style="left:{x}px;top:{y}px;width:{w}px;{style}">{body}</div>'


def page(kind: str, body: str, basis: str, is_cover: bool) -> str:
    accent, marker, cover_bg, body_bg = COLORS[kind]
    faces = "".join(
        f"@font-face{{font-family:{fam};font-weight:{w};src:url('{(FONTS / f).as_uri()}')}}"
        for fam, w, f in (("P", 400, "Pretendard-Regular.woff2"), ("P", 800, "Pretendard-ExtraBold.woff2"),
                          ("G", 700, "gaegu-latin-700-normal.woff2"), ("K", 700, "gaegu-korean-700-normal.woff2"))
    )
    css = faces + f"""*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{SIZE}px;height:{SIZE}px;overflow:hidden;background:{cover_bg if is_cover else body_bg};color:#2B2A28;font-family:P;word-break:keep-all}}
.a{{position:absolute}}.fit{{white-space:nowrap;overflow:hidden}}.h{{font-family:G,K;font-weight:700}}
.c{{color:{accent}}}.b{{font-weight:800}}
.hl{{background:linear-gradient(transparent 58%,{marker} 58%,{marker} 94%,transparent 94%);padding:0 6px;margin:0 -6px}}"""
    paper = '<div class="a" style="left:64px;top:76px;width:952px;height:940px;background:#FFFEFC;box-shadow:0 6px 24px rgba(50,45,60,.10)"></div>'
    if is_cover:  # 테이프와 동그라미는 대표에만. 동그라미는 다른 두 분류의 바탕색
        dots = [c[2] for k, c in COLORS.items() if k != kind]
        paper += (f'<div class="a" style="left:430px;top:52px;width:220px;height:54px;background:{accent};opacity:.35;transform:rotate(-2.5deg)"></div>'
                  f'<div class="a" style="left:958px;top:118px;width:96px;height:96px;border-radius:50%;background:{dots[0]}"></div>'
                  f'<div class="a" style="left:28px;top:790px;width:72px;height:72px;border-radius:50%;background:{dots[1]}"></div>')
    stamp = box(628, 946, 324, f"{basis} 기준", "font-size:26px;color:#8B8478;text-align:right")
    # 글자가 칸을 넘으면 body 에 표시를 남긴다
    check = """<script>document.fonts.ready.then(()=>{const o=[...document.querySelectorAll('.fit')]
.filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>e.innerText.trim().replace(/\\s+/g,' '));
document.body.setAttribute('data-over',encodeURIComponent(o.join(' / ')))})</script>"""
    return f'<!doctype html><meta charset="utf-8"><style>{css}</style><body>{paper}{body}{stamp}{check}</body>'


def marked(s: str, word: str) -> str:
    return s.replace(word, f'<span class="hl">{word}</span>', 1) if word else s


def cover(d: dict, kind: str, accent: str) -> str:
    w = "대표"
    lines = [text({"줄": x}, "줄", 10, w) for x in items(d, "제목", 3, 3, w)]
    if len(lines) == 3:
        lines[1] = f'<span class="hl">{lines[1]}</span>'
    drawing = DRAWINGS.get(d.get("그림", ""))
    if not drawing:
        errors.append(f"{w}: '그림' 은 {', '.join(DRAWINGS)} 중 하나")
    return (box(128, 150, 824, f"{SERIES} · {kind}", "font-size:42px", "fit h c")
            + box(128, 250, 824, "<br>".join(lines), "font-size:104px;line-height:1.28;letter-spacing:-3px", "fit b")
            + box(128, 710, 500, text(d, "설명", 20, w), "font-size:40px;color:#6D675D")
            + f'<svg class="a" style="left:640px;top:690px" width="320" height="240" viewBox="0 0 320 240" fill="none" stroke="#2B2A28" stroke-width="5" stroke-linecap="round" stroke-linejoin="round">{(drawing or "").replace("{c}", accent)}</svg>'
            + box(128, 930, 480, SIGN, "font-size:36px", "fit h"))


def info(d: dict, w: str) -> str:
    shape = d.get("모양", "")
    title = marked(text(d, "제목", 16, w), html.escape(d.get("강조", "")))
    out = (box(128, 152, 824, text(d, "머리말", 16, w), "font-size:42px", "fit h c")
           + box(128, 224, 824, title, "font-size:64px;letter-spacing:-2px", "fit b"))
    memo = [text({"줄": x}, "줄", 22, w) for x in (d.get("메모") or [])[:2]]
    if memo:
        out += box(128, 850, 824, "<br>".join(memo), "font-size:40px;line-height:1.3;transform:rotate(-1.5deg)", "fit h")
    top, height = 370, 450
    line = "border-bottom:3px dashed #D8D0C0;"

    if shape == "줄표":  # 항목: [왼쪽, 오른쪽, 강조?]
        rows = items(d, "항목", 2, 4, w)
        h = height // max(len(rows), 1)
        for i, r in enumerate(rows):
            left = text({"왼쪽": r[0]}, "왼쪽", 16, w)
            right = text({"오른쪽": r[1]}, "오른쪽", 9, w)
            on = len(r) > 2 and r[2]
            out += box(128, top + i * h, 824, f'<span>{left}</span><span class="b {"c" if on else ""}" style="{"" if on else "color:#A49D92"}">{right}</span>',
                       f"height:{h}px;{line}display:flex;align-items:center;justify-content:space-between;font-size:42px")
    elif shape == "흐름":  # 항목: [때, 할 일, 강조?]
        rows = items(d, "항목", 2, 4, w)
        h = height // max(len(rows), 1)
        out += f'<div class="a" style="left:146px;top:{top + h // 2}px;width:4px;height:{h * (len(rows) - 1)}px;background:#D8D0C0"></div>'
        for i, r in enumerate(rows):
            y, on = top + i * h + h // 2, len(r) > 2 and r[2]
            out += f'<div class="a" style="left:132px;top:{y - 16}px;width:32px;height:32px;border-radius:50%;border:5px solid #2B2A28;background:{"var(--c)" if on else "#FFFDF8"}"></div>'
            out += box(200, y - 30, 270, text({"때": r[0]}, "때", 11, w), "font-size:40px", "fit b c" if on else "fit b")
            out += box(490, y - 28, 462, text({"할 일": r[1]}, "할 일", 13, w), "font-size:38px")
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
            x, on = 128 + i * 440, len(r) > 3 and r[3]
            out += box(x, top + 70, 384, text({"이름": r[0]}, "이름", 10, w), "font-size:40px;text-align:center")
            out += box(x, top + 160, 384, text({"값": r[1]}, "값", 6, w), "font-size:80px;text-align:center", "fit b c" if on else "fit b")
            out += box(x, top + 300, 384, text({"설명": r[2]}, "설명", 12, w), "font-size:36px;text-align:center;color:#6D675D")
    elif shape == "큰숫자":  # 값, 설명(2줄까지)
        out += box(128, top + 50, 824, f'<span class="hl">{text(d, "값", 8, w)}</span>', "font-size:170px;line-height:1.2;letter-spacing:-4px", "fit b")
        sub = [text({"설명": x}, "설명", 20, w) for x in items(d, "설명", 1, 2, w)]
        out += box(128, top + 300, 824, "<br>".join(sub), "font-size:44px;line-height:1.5")
    else:
        errors.append(f"{w}: '모양' 은 줄표, 흐름, 체크, 비교, 큰숫자 중 하나")
    return out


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


def run(browser: str, profile: str, src: Path, *args: str) -> str:
    cmd = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
           f"--user-data-dir={profile}", f"--window-size={SIZE},{SIZE}", "--virtual-time-budget=5000"]
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        cmd.append("--no-sandbox")
    r = subprocess.run(cmd + [*args, src.as_uri()], capture_output=True, timeout=90)
    return r.stdout.decode("utf-8", "replace")


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    folder = Path(sys.argv[1]).resolve()
    data = json.loads((folder / "images.json").read_text(encoding="utf-8-sig"))
    kind = data.get("분류", "")
    if kind not in COLORS:
        sys.exit(f"'분류' 는 {', '.join(COLORS)} 중 하나")
    accent = COLORS[kind][0]
    basis = text(data, "기준", 14, "공통")
    pages = [("00-대표", cover(data.get("대표") or {}, kind, accent))]
    body = items(data, "본문", 1, 5, "공통")
    pages += [(f"{i:02d}-본문", info(d, f"본문 {i}")) for i, d in enumerate(body, 1)]
    for a, b in zip(body, body[1:]):
        if a.get("모양") == b.get("모양"):
            errors.append(f"'{a.get('모양')}' 모양이 연달아 나와요. 하나를 다른 모양으로 바꿔 주세요")
    if errors:
        sys.exit("\n".join(errors))

    browser = find_browser()
    out = folder / "images"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        made = []
        for name, content in pages:
            src = Path(tmp) / f"{name}.html"
            src.write_text(page(kind, content, basis, name.endswith("대표")).replace("var(--c)", accent), encoding="utf-8")
            over = re.search(r'data-over="([^"]*)"', run(browser, tmp, src, "--dump-dom"))
            if not over:
                sys.exit(f"{name}: 브라우저가 화면을 그리지 못했어요")
            if over[1]:
                from urllib.parse import unquote
                errors.append(f"{name}: 글자가 칸을 넘어요. 더 짧게 써 주세요 → {unquote(over[1])}")
            made.append((name, src))
        if errors:
            sys.exit("\n".join(errors))
        out.mkdir(exist_ok=True)
        for old in out.glob("*.png"):
            if re.fullmatch(r"\d\d-(대표|본문)\.png", old.name):
                old.unlink()
        for name, src in made:
            png = out / f"{name}.png"
            run(browser, tmp, src, f"--screenshot={png}")
            if not png.is_file():
                sys.exit(f"{name}: PNG 를 저장하지 못했어요")
            print(png)


if __name__ == "__main__":
    main()
