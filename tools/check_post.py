"""글 폴더를 기계적으로 점검한다. 글자 수·키워드·표시 개수를 실제로 세고, 최종본이 템플릿·초안과 같은지 본다.

사용법: python tools/check_post.py output/YYYY-MM-DD-주제 --keyword "핵심 키워드" [--finish | --stale "이유"]
  --finish: 초안에 ❌ 가 없으면 최종본 "글 제목.html" 을 만들고 다시 점검한다. (예전 최종본은 지운다. AI 가 HTML 을 쓰지 않는다)
  --stale: 이미 있는 최종본 맨 위에 "이전 버전입니다" 경고를 단다.
끝 코드: 0 = 문제 없음, 1 = 고칠 것 있음 (⚠️ 는 참고, ❌ 는 고쳐야 함)
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from build_post import LINK, build, mark_stale, captures

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "templates" / "naver-post.html"
STIFF = ("것이 중요합니다", "것이 정말 중요", "에 대해 알아보", "결론적으로", "요약하자면", "것이 좋습니다", "를 통해 ", "을 통해 ")
FAKE_NEGATIVE = ("확인하지 못했", "조사 자료", "조문 미확인", "원문 확인")


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def draft_body(text: str) -> str:
    return LINK.sub(r"\1", re.split(r"\n---\s*\n", text)[0])  # 링크는 보이는 글자만 센다


def squash(s: str) -> str:
    return re.sub(r"[\s·■#*|\-]|\[\d+\]", "", re.sub(r"<[^>]+>", "", s))


def check_draft(body: str, keyword: str, kind: str, paid: bool) -> list[str]:
    bad = []
    low, high = {"리뷰형": (1200, 2500), "체험형": (1200, 3200), "정보형": (1500, 2500)}.get(kind, (1500, 3000))
    h_low, h_high = (2, 4) if kind == "정보형" else (4, 6)
    plain = re.sub(r"\[\d+\]", "", body)
    heads = re.findall(r"^■\s*(.+)$", body, re.M)
    closing = ""
    # 모든 형식: 앞머리 글 → 소제목들 → 마무리 글
    if heads and heads[-1].startswith("마무리"):
        closing = body.split("■")[-1].partition("\n")[2].strip()
        heads = heads[:-1]
        if re.match(r"(?:\d+[.)]|[-·|])\s|\[🔗", closing):
            bad.append("❌ 마무리 글이 맺는 말 없이 목록·표·링크로 시작함")
    else:
        bad.append("❌ 마지막 소제목 다음에 \"■ 마무리: …\" 섹션이 없음")
    if len(squash(body.partition("\n")[2].split("■")[0])) < 60:
        bad.append("❌ 첫 소제목 앞에 앞머리 글이 없음")
    tables = len(re.findall(r"^\|[\s:|-]+\|\s*$", body, re.M))
    imgs, exp = body.count("[🖼️"), body.count("[✍️")
    need, data = body.count("[확인 필요"), body.count("[자료 필요")
    print("## 측정값 (스크립트로 셈)")
    print(f"- 글자 수(공백 포함): {len(plain):,} (기준 {low:,}~{high:,})")
    if keyword:
        n = plain.count(keyword)
        print(f"- 핵심 키워드 \"{keyword}\": {n}회 (제목 포함, 기준 4~7)")
        first = "\n".join(plain.split("\n")[1:]).split("■")[0]
        if keyword not in plain.split("\n")[0]:
            bad.append("❌ 제목에 핵심 키워드가 없음")
        if keyword not in first:
            bad.append("❌ 첫 소제목 앞(도입부)에 핵심 키워드가 없음")
        if not 4 <= n <= 7:
            bad.append(f"⚠️ 핵심 키워드 {n}회")
    print(f"- 소제목 {len(heads)}개{' + 마무리 글' if closing else ''} / 표 {tables}개 / 이미지 자리 {imgs}개 / 경험 빈칸 {exp}개 / [확인 필요] {need}개 / [자료 필요] {data}개")
    left = exp + (imgs + need + data if kind == "정보형" else 0)
    if left:
        bad.append(f"❌ 사람이 채워야 할 표시가 {left}개 남음 (정보형은 모두 0개, 다른 형식은 경험 빈칸 0개)")
    if not low <= len(plain) <= high:
        bad.append(f"⚠️ 글자 수 {len(plain):,}")
    links = body.count("[🔗")
    if paid or links:
        first_line = next((x for x in body.split("\n")[1:] if x.strip()), "")
        print(f"- 제휴 링크 자리 {links}개 / 첫 줄: {first_line[:60]}")
        if not re.search(r"수수료|협찬|제공받|대가", first_line):
            bad.append("❌ 협찬·제휴 고지가 본문 맨 첫 줄에 없음")
        if re.search(r"받을 수 있", first_line):
            bad.append("❌ 고지 문구가 애매함 (\"받을 수 있\" → \"받습니다\")")
        if links > 2:
            bad.append(f"⚠️ 제휴 링크 자리 {links}개 (2개까지)")
    if not h_low <= len(heads) <= h_high:
        bad.append(f"⚠️ 소제목 {len(heads)}개 (기준 {h_low}~{h_high})")
    for w in STIFF:
        if (c := plain.count(w)):
            bad.append(f"⚠️ 딱딱한 표현 \"{w.strip()}\" {c}회")
    for w in FAKE_NEGATIVE:
        if w in plain:
            bad.append(f"⚠️ 조사 메모 같은 표현 \"{w}\"")
    return bad


def check_captures(d: Path) -> list[str]:
    """정보형의 '## 캡처할 곳'. 주소는 조사에 있는 것만 쓴다. (지어낸 주소를 막는다)"""
    rows = captures(read(d / "04-draft.md").partition("\n---")[2])
    if not rows:
        return ["⚠️ '## 캡처할 곳' 목록이 없음 (새 정보형 글은 초안의 '---' 아래에 적는다)"]
    research = read(d / "01-research.md") if (d / "01-research.md").exists() else None
    bad = [f"⚠️ 캡처할 곳이 {len(rows)}개 (소제목당 1~2곳, 많아야 8개)"] if len(rows) > 8 else []
    for r in rows:
        if len(r) != 4 or not all(r) or not r[2].startswith(("https://", "http://")):
            bad.append(f"❌ 캡처할 곳은 '- 소제목 | 기관 「자료」 | 주소 | 찾을 곳' 으로 적는다: {' | '.join(r)[:60]}")
        elif research is not None and not re.search(re.escape(r[2]) + r"(?![\w=&%/?#-])", research):  # 주소의 앞부분만 같은 것은 안 된다
            bad.append(f"❌ 캡처할 곳의 주소가 01-research.md 에 없음: {r[2][:80]}")
    return bad


def check_images(d: Path, body: str) -> list[str]:
    """정보형의 대표 이미지·인포그래픽을 images.json 으로 만든다. 본문 이미지는 마무리를 뺀 소제목마다 1장."""
    spec = d / "images.json"
    if not spec.is_file():
        return ["❌ images.json 이 없음 (정보형은 prompts/07-이미지지침.md 대로 만든다)"]
    heads = [h for h in re.findall(r"^■\s*(.+)$", body, re.M) if not h.startswith("마무리")]
    try:
        n = len(json.loads(spec.read_text(encoding="utf-8-sig"))["본문"])
    except (ValueError, KeyError, TypeError):
        n = None  # 형식이 틀리면 아래 도구가 어디가 틀렸는지 알려 준다
    if n is not None and n != len(heads):
        return [f"❌ images.json 의 본문 이미지 {n}개 ≠ 소제목 {len(heads)}개 (소제목마다 1개, 마무리 제외)"]
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "make_images.py"), str(d)], capture_output=True,
                       encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    if r.returncode:
        return [f"❌ 이미지: {x}" for x in r.stderr.strip().split("\n")]
    print(f"- 이미지 {len(r.stdout.split(chr(10))) - 1}장 만듦 (글 폴더)")
    return []


def block(s: str, tag: str) -> str:
    m = re.search(rf"<{tag}>.*?</{tag}>", s, re.S)
    return m[0] if m else ""


def check_final(final: str, body: str) -> list[str]:
    t, bad = read(TEMPLATE), []
    ver = re.search(r"<!-- naver-post-template v\d+ -->", t)[0]
    if ver not in "\n".join(final.split("\n")[:3]):
        bad.append("❌ 템플릿 버전 표시가 없음")
    for tag in ("style", "script"):
        if block(t, tag) != block(final, tag):
            bad.append(f"❌ <{tag}> 가 템플릿과 다름")
    if "{{" in final:
        bad.append("❌ {{ }} 가 남아 있음")
    for i in ("title", "tags", "content"):
        if final.count(f'id="{i}"') != 1:
            bad.append(f'❌ id="{i}" 가 1개가 아님')
    if 'id="content"' not in final:
        return bad
    c = final[final.index('id="content"'):].split("<script>")[0].split('<div class="proof">')[0]
    if final.count('class="sec-title"') != body.count("■"):
        bad.append("❌ 소제목 수가 초안과 다름")
    if m := re.search(r"발행 전 확인 사항|수정 내역|출처:|참고 자료|\[\d+\]", c):
        bad.append(f"❌ 작업 메모·출처 번호가 남음: {m[0]}")
    if m := re.search(r"<ul|<ol|<hr|\*\*|\|---", c):
        bad.append(f"❌ 쓰지 않는 태그·기호: {m[0]}")
    if extra := set(re.findall(r'style="([^"]*)"', c)) - set(re.findall(r'style="([^"]*)"', t)):
        bad.append(f"❌ 템플릿에 없는 style: {extra}")
    if m := re.search(r">\s*(#[^\s<#]+\s+#[^<]*)<", c):
        bad.append(f"❌ 본문에 태그 줄이 있음: {m[1][:30]}")
    tags = re.search(r'id="tags">([^<]*)<', final)
    if tags and (m := re.search(r"#\w*[^\w\s#]\S*", tags[1])):
        bad.append(f"⚠️ 태그에 기호가 있음: {m[0]}")
    whole = squash(c)
    for line in body.split("\n")[1:]:
        if re.match(r"^\|[\s:|-]+\|\s*$", line):
            continue
        if squash(line) and not all(squash(x) in whole for x in line.split("|")):
            bad.append(f"❌ 초안과 다름: {line.strip()[:50]}")
    return bad


def find_final(d: Path) -> Path | None:
    """방금 만든 06-final.html, 없으면 제목이 붙은 최종본."""
    if (d / "06-final.html").exists():
        return d / "06-final.html"
    done = [p for p in d.glob("*.html") if "naver-post-template" in read(p)[:400]]
    return max(done, key=lambda p: p.stat().st_mtime, default=None)


def finish(d: Path, final: Path) -> Path:
    title = html.unescape(re.search(r'id="title">([^<]*)<', read(final))[1])
    name = re.sub(r"\s+", " ", re.sub(r'[*?"<>]', "", re.sub(r"[\\/:|]", " ", title))).strip(" .")[:60].strip() or "최종본"
    target = d / f"{name}.html"
    for old in d.glob("*.html"):
        if old not in (final, target) and "naver-post-template" in read(old)[:400]:
            old.unlink()
    return final.replace(target)


def is_paid(memo):
    """메모의 답(콜론 뒤)만 보고 제휴·협찬 글인지 정한다. 비워 둔 항목은 답이 아니다."""
    for label, answer in re.findall(r"^[-★\s\d.)]*(구매 방식|산 방법|돈 낸 방법|쇼핑커넥트 링크)[^\n:]*:[ \t]*(\S.*)$", memo, re.M):
        if label == "쇼핑커넥트 링크" or re.search(r"제휴|협찬|초대", answer):
            return True
    return False


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--keyword", default="")
    ap.add_argument("--finish", action="store_true")
    ap.add_argument("--stale", default="")
    a = ap.parse_args()
    d = Path(a.folder)
    if not (d / "04-draft.md").exists():
        print("❌ 04-draft.md 가 없습니다.")
        return 1
    if a.stale:
        final = find_final(d)
        if final:
            mark_stale(final, a.stale)
        print(f"경고를 달았습니다: {final}" if final else "최종본이 없어 경고를 달지 않았습니다.")
        return 0
    bad, final = check(d, a.keyword, a.finish)
    print("\n## 고칠 것\n" + ("\n".join(f"- {b}" for b in bad) if bad else "- 없음"))
    failed = any(b.startswith("❌") for b in bad)
    if a.finish and final and not failed:
        print(f"\n최종본 파일: {final}")
    elif a.finish:
        print("\n최종본을 완성하지 않았습니다. (초안의 ❌ 를 고치고 다시 실행하세요)")
    return 1 if failed else 0


def check(d: Path, keyword: str = "", do_finish: bool = False) -> tuple[list[str], Path | None]:
    """초안을 점검한다. do_finish 이고 ❌ 가 없으면 최종본까지 만든다. (앱도 이 함수를 쓴다)"""
    body = draft_body(read(d / "04-draft.md"))
    blog, memo = d / "00-blog.md", d / "00-memo.md"
    m = re.search(r"^형식: *([^\s(]+)", read(blog), re.M) if blog.exists() else None
    kind = m[1] if m else ""
    paid = memo.exists() and is_paid(read(memo))
    bad = check_draft(body, keyword, kind, paid)
    if kind == "정보형":
        bad += check_captures(d) + check_images(d, body)
    if do_finish and not any(b.startswith("❌") for b in bad):
        build(d)
    final = find_final(d)
    if final:
        f = check_final(read(final), body)
        print("- 최종본: " + ("템플릿·초안과 일치" if not f else f"문제 {len(f)}개"))
        bad += f if do_finish or not f else ["⚠️ 최종본이 지금 초안과 다름 (합격이면 --finish 로 다시 만든다)"]
    if do_finish and final and not any(b.startswith("❌") for b in bad):
        final = finish(d, final)
    return bad, final


if __name__ == "__main__":
    sys.exit(main())
