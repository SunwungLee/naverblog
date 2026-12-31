"""공식 자료 원문 읽기. 조사(1단계) 담당이 수치·제도를 원문과 대조할 때 쓴다.

사용법 (한 번에 하나씩)
  python tools/fetch_source.py <주소>                     본문 텍스트 + 첨부파일 주소
  python tools/fetch_source.py <주소> --find 단어 [단어…]  그 단어 주변만
  python tools/fetch_source.py --law 아동수당법            법령 연혁·개정이유 (국가법령정보센터)

- 정부 사이트(.go.kr, korea.kr)와 아래 EXTRA_HOSTS 만 연다. 읽기만 하고 아무것도 보내지 않는다.
- 한 번 받은 자료는 임시 폴더에 하루 동안 두고 다시 쓴다. (같은 자료를 여러 번 받다가 끊기지 않게)
- HTML, PDF, HWPX 를 텍스트로 바꾼다. (PDF 는 pdftotext 또는 pypdf 필요)
"""
from __future__ import annotations

import argparse
import hashlib
import html
import io
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

# 공식으로 인정하는 학회, 정부 보도자료 원문을 올려 두는 KDI(국세청 사이트가 막힐 때), 리뷰할 제품의 제조사
EXTRA_HOSTS = ("www.pediatrics.or.kr", "eiec.kdi.re.kr", "kokozi.com", "www.kokozi.com")
MAX_BYTES = 20_000_000
MAX_CHARS = 9_000
CACHE = Path(tempfile.gettempdir()) / "naverblog-sources"
CACHE_SECONDS = 86_400
DEADLINE = 45  # 주소 하나에 쓰는 최대 시간(초). 연결이 계속 끊겨도 여기서 멈춘다
LAW = "https://www.law.go.kr"


def allowed(url: str) -> bool:
    p = urllib.parse.urlsplit(url)
    host = (p.hostname or "").lower()
    return p.scheme == "https" and (host == "korea.kr" or host.endswith((".go.kr", ".korea.kr")) or host in EXTRA_HOSTS)


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise urllib.error.URLError(f"허용하지 않은 주소로 이동하려 해서 멈춤: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def get(url: str, tries: int = 5) -> bytes:
    url = urllib.parse.quote(url, safe=":/?&=%#+,;@()")
    if not allowed(url):
        raise SystemExit(f"❌ 공식 사이트가 아니라 열지 않습니다: {url}")
    saved = CACHE / hashlib.sha256(url.encode()).hexdigest()
    if saved.exists() and time.time() - saved.stat().st_mtime < CACHE_SECONDS:
        return saved.read_bytes()
    opener = urllib.request.build_opener(_Redirect)
    err, end = None, time.monotonic() + DEADLINE
    for i in range(tries):  # 정부 사이트는 연결이 자주 끊겨 다시 시도한다
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "ko"})
            with opener.open(req, timeout=max(3, min(15, end - time.monotonic()))) as r:
                raw = r.read(MAX_BYTES)
            CACHE.mkdir(parents=True, exist_ok=True)
            saved.write_bytes(raw)
            return raw
        except (urllib.error.URLError, OSError) as e:
            err = e
            if time.monotonic() + 1 + 2 * i > end - 3:
                break
            time.sleep(1 + 2 * i)
    raise SystemExit(f"❌ 열지 못했습니다: {url}\n   {err}\n   → 이 자료는 [확인 필요]로 두세요.")


def html_text(raw: bytes) -> str:
    enc = re.search(rb'charset=["\']?([\w-]+)', raw[:3000])
    t = raw.decode(enc[1].decode() if enc else "utf-8", "replace")
    t = re.sub(r"<(script|style|header|footer|nav)\b.*?</\1>|<!--.*?-->", " ", t, flags=re.S | re.I)
    t = re.sub(r"</t[dh]>", " | ", t, flags=re.I)
    t = re.sub(r"<br[^>]*>|</(p|div|li|tr|dd|dt|h\d)>", "\n", t, flags=re.I)
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    t = re.sub(r"[ \t\xa0\r]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


def pdf_text(raw: bytes) -> str:
    if shutil.which("pdftotext"):
        r = subprocess.run(["pdftotext", "-layout", "-", "-"], input=raw, capture_output=True, timeout=60)
        return r.stdout.decode("utf-8", "replace")
    try:
        from pypdf import PdfReader
    except ImportError:
        raise SystemExit("❌ PDF 를 읽을 도구가 없습니다. (pip install pypdf) → [확인 필요]로 두세요.")
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(raw)).pages)


def hwpx_text(raw: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        parts = sorted(n for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n))
        xml = "\n".join(z.read(n).decode("utf-8", "replace") for n in parts)
    return html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</hp:p>", "\n", xml)))


def to_text(raw: bytes) -> str:
    if raw[:5].startswith(b"%PDF"):
        return pdf_text(raw)
    if raw[:2] == b"PK":
        try:
            return hwpx_text(raw)
        except (KeyError, zipfile.BadZipFile):
            return ""
    return html_text(raw)


def attachments(raw: bytes, base: str) -> list[str]:
    if raw[:5].startswith(b"%PDF") or raw[:2] == b"PK":
        return []
    t = raw.decode("utf-8", "replace")
    out = []
    for m in re.finditer(r'href="([^"]*(?:[Dd]own[Ll]?oad|\.pdf|\.hwpx)[^"]*)"', t):
        u = urllib.parse.urljoin(base, html.unescape(m[1]))
        if allowed(u) and u not in out:
            out.append(u)
    return out[:8]


def body(text: str) -> str:
    """게시판 글이면 메뉴를 빼고 본문부터 보여준다."""
    starts = [i for i in (text.find(k) for k in ("작성일", "등록일", "게시일")) if i > 0]
    if starts:
        i = min(starts)
        return text[max(0, i - 200):]
    return text


def windows(text: str, words: list[str], size: int = 350) -> str:
    out, last = [], -1
    for m in re.finditer("|".join(map(re.escape, words)), text):
        if m.start() < last:
            continue
        last = m.start() + size
        out.append("… " + text[max(0, m.start() - 120):last].strip() + " …")
        if sum(map(len, out)) > MAX_CHARS:
            break
    return "\n\n".join(out) or f"(찾는 말이 없습니다: {', '.join(words)})"


def law(name: str) -> str:
    page = get(f"{LAW}/법령/{name}").decode("utf-8", "replace")
    seq = re.search(r'name="lsiSeq" value="(\d+)"', page) or re.search(r"lsiSeq\D{1,30}(\d{5,})", page)
    ids = re.search(r'name="lsId" value="(\d+)"', page) or re.search(r"lsId\D{1,30}(\d{6})", page)
    if not ids:
        raise SystemExit(f"❌ 법령을 찾지 못했습니다: {name}")
    hist = html_text(get(f"{LAW}/LSW/lsHstListR.do?lsId={ids[1]}&chrClsCd=010202"))
    why = html_text(get(f"{LAW}/LSW/lsRvsRsnListP.do?lsId={ids[1]}&chrClsCd=010102&lsRvsGubun=all"))
    return (f"[연혁] (현재 시행 lsiSeq={seq[1] if seq else '?'})\n{hist[:900]}\n\n[개정이유 — 최근 순]\n{why[:4500]}\n\n"
            "※ 조문은 여기서 나오지 않습니다. 검색에서 나온 law.go.kr/LSW/lsLinkCommonInfo.do?… 주소를 열거나, 소관 부처 보도자료의 첨부 PDF 에서 확인하세요.")


def main() -> int:
    ap = argparse.ArgumentParser(description="공식 자료 원문 읽기")
    ap.add_argument("url", nargs="?")
    ap.add_argument("--find", nargs="+", default=[])
    ap.add_argument("--law")
    a = ap.parse_args()
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    if a.law:
        print(law(a.law))
        return 0
    if not a.url:
        ap.error("주소나 --law 가 필요합니다.")
    raw = get(a.url)
    text = to_text(raw)
    if len(text.strip()) < 100:
        print("⚠️ 글자를 거의 읽지 못했습니다. (화면에서만 만들어지는 페이지일 수 있음) → 다른 공식 자료를 찾거나 [확인 필요]")
    print(windows(text, a.find) if a.find else body(text)[:MAX_CHARS])
    for u in attachments(raw, a.url):
        print("첨부:", u)
    return 0


if __name__ == "__main__":
    sys.exit(main())
