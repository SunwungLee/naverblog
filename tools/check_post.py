"""글 폴더를 기계적으로 점검한다. 글자 수·키워드·표시 개수를 실제로 세고, 최종본이 템플릿·초안과 같은지 본다.

사용법: python tools/check_post.py output/YYYY-MM-DD-주제 --keyword "핵심 키워드"
끝 코드: 0 = 문제 없음, 1 = 고칠 것 있음 (⚠️ 는 참고, ❌ 는 고쳐야 함)
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "templates" / "naver-post.html"
STIFF = ("것이 중요합니다", "것이 정말 중요", "에 대해 알아보", "결론적으로", "요약하자면", "것이 좋습니다", "를 통해 ", "을 통해 ")
FAKE_NEGATIVE = ("확인하지 못했", "조사 자료", "조문 미확인", "원문 확인")


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def draft_body(text: str) -> str:
    return re.split(r"\n---\s*\n", text)[0]


def squash(s: str) -> str:
    return re.sub(r"[\s·■#*|\-]|\[\d+\]", "", re.sub(r"<[^>]+>", "", s))


def check_draft(body: str, keyword: str, review: bool, paid: bool) -> list[str]:
    bad = []
    low, high = (1200, 2500) if review else (1500, 3000)
    plain = re.sub(r"\[\d+\]", "", body)
    heads = re.findall(r"^■\s*(.+)$", body, re.M)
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
    print(f"- 소제목 {len(heads)}개 / 표 {tables}개 / 이미지 자리 {imgs}개 / 경험 빈칸 {exp}개 / [확인 필요] {need}개 / [자료 필요] {data}개")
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
    if not 4 <= len(heads) <= 6:
        bad.append(f"⚠️ 소제목 {len(heads)}개")
    for w in STIFF:
        if (c := plain.count(w)):
            bad.append(f"⚠️ 딱딱한 표현 \"{w.strip()}\" {c}회")
    for w in FAKE_NEGATIVE:
        if w in plain:
            bad.append(f"⚠️ 조사 메모 같은 표현 \"{w}\"")
    return bad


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
    c = final[final.index('id="content"'):].split("<script>")[0]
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


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--keyword", default="")
    a = ap.parse_args()
    d = Path(a.folder)
    if not (d / "04-draft.md").exists():
        print("❌ 04-draft.md 가 없습니다.")
        return 1
    body = draft_body(read(d / "04-draft.md"))
    blog, memo = d / "00-blog.md", d / "00-memo.md"
    review = blog.exists() and "형식: 리뷰형" in read(blog)
    m = re.search(r"^(?:\d\.\s*)?구매 방식[^\n]*?:\s*(.+)$", read(memo), re.M) if memo.exists() else None
    paid = bool(m and re.search(r"제휴|협찬", m[1]))
    bad = check_draft(body, a.keyword, review, paid)
    final = d / "06-final.html"
    if final.exists():
        f = check_final(read(final), body)
        print("- 최종본: " + ("템플릿·초안과 일치" if not f else f"문제 {len(f)}개"))
        bad += f
    print("\n## 고칠 것\n" + ("\n".join(f"- {b}" for b in bad) if bad else "- 없음"))
    return 1 if any(b.startswith("❌") for b in bad) else 0


if __name__ == "__main__":
    sys.exit(main())
