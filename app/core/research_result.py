"""조사 결과 파일 검사와 엑셀 행 만들기.

Claude(/research)는 조사 폴더에 두 파일을 만든다.
- 01-research.md : 조사 전문 (글쓰기 모드에서 글 폴더로 복사해 그대로 쓴다)
- summary.json   : 엑셀에 넣을 요약. 앱이 검사를 통과한 것만 저장한다.

변동이 큰 정보(제도·금액·가격·기준)는 항목마다 기준 시점·변동성·재확인 방법·출처를 따로 남긴다.
"""
from __future__ import annotations

import json
import secrets
from datetime import datetime
from pathlib import Path

from .paths import PROJECT_ROOT, RESEARCH_DIR
from .research_store import STATUS_DONE, ResearchRecord, sheet_name

RESEARCH_FILE = "01-research.md"
SUMMARY_FILE = "summary.json"
BLOG_FILE = "00-blog.md"
ERROR_LOG = "error-log.md"
VOLATILITY = ("높음", "중간", "낮음")
MIN_RESEARCH_CHARS = 300

# /research 명령에 그대로 보여 주는 summary.json 형식 (명령 파일과 같은 내용)
SUMMARY_EXAMPLE = {
    "id": "조사 ID",
    "topic": "입력 주제",
    "blog": "블로그 이름 또는 없음",
    "format": "정보형",
    "format_reason": "형식을 정한 이유 한 줄",
    "core_keyword": "핵심 키워드",
    "related_keywords": ["연관 키워드"],
    "search_intent": "검색 의도",
    "audience": "타겟 독자",
    "facts": [{"text": "사실 설명", "value": "수치·기준 (없으면 빈 문자열)", "sources": [1],
               "as_of": "2026-12", "volatility": "높음", "recheck": "재확인 방법·주기"}],
    "as_of": "YYYY-MM-DD (조사 기준일)",
    "volatility": "높음 | 중간 | 낮음 (주제 전체)",
    "recheck_note": "글 쓰기 전에 다시 확인할 것",
    "sources": [{"no": 1, "org": "기관명", "title": "자료 제목", "url": "https://…", "checked": "YYYY-MM-DD"}],
    "unverified": ["[확인 필요] 또는 [자료 필요] 항목"],
}


def new_research_id() -> str:
    return f"R{datetime.now():%y%m%d-%H%M%S}-{secrets.token_hex(2)}"


def research_folder(blog: str, research_id: str) -> Path:
    return RESEARCH_DIR / sheet_name(blog) / research_id


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        return str(path)


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _list(v) -> list:
    return v if isinstance(v, list) else ([] if v in (None, "") else [v])


def load_summary(folder: Path) -> tuple[dict | None, list[str]]:
    """summary.json 과 01-research.md 를 검사한다. (요약, 문제 목록)"""
    problems = []
    research = folder / RESEARCH_FILE
    if not research.exists():
        problems.append(f"{RESEARCH_FILE} 이 없습니다.")
    elif len(research.read_text(encoding="utf-8", errors="replace").strip()) < MIN_RESEARCH_CHARS:
        problems.append(f"{RESEARCH_FILE} 내용이 너무 짧습니다.")
    path = folder / SUMMARY_FILE
    if not path.exists():
        return None, problems + [f"{SUMMARY_FILE} 이 없습니다."]
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        return None, problems + [f"{SUMMARY_FILE} 를 읽을 수 없습니다: {e}"]
    if not isinstance(data, dict):
        return None, problems + [f"{SUMMARY_FILE} 형식이 객체가 아닙니다."]
    return data, problems + validate_summary(data)


def validate_summary(d: dict) -> list[str]:
    p = []
    for key, label in (("core_keyword", "핵심 키워드"), ("search_intent", "검색 의도"), ("as_of", "조사 기준일")):
        if not _s(d.get(key)):
            p.append(f"{label}({key})가 비어 있습니다.")
    if _s(d.get("volatility")) not in VOLATILITY:
        p.append("주제 변동성(volatility)은 높음·중간·낮음 중 하나여야 합니다.")
    sources = [s for s in _list(d.get("sources")) if isinstance(s, dict)]
    numbers = {_s(s.get("no")) for s in sources}
    if not any(_s(s.get("url")).startswith("http") for s in sources):
        p.append("URL 이 있는 출처(sources)가 하나 이상 필요합니다.")
    facts = [f for f in _list(d.get("facts")) if isinstance(f, dict)]
    if not facts:
        p.append("핵심 사실(facts)이 없습니다.")
    for i, f in enumerate(facts, 1):
        if not _s(f.get("text")):
            p.append(f"사실 {i}: 설명(text)이 비어 있습니다.")
        vol = _s(f.get("volatility"))
        if vol not in VOLATILITY:
            p.append(f"사실 {i}: 변동성은 높음·중간·낮음 중 하나여야 합니다.")
        if vol in ("높음", "중간"):
            if not _s(f.get("as_of")):
                p.append(f"사실 {i}: 변동 정보는 기준 시점(as_of)이 필요합니다.")
            refs = _list(f.get("sources"))
            if not refs and "[확인 필요]" not in _s(f.get("text")) + _s(f.get("value")):
                p.append(f"사실 {i}: 변동 정보는 출처 번호(sources)나 [확인 필요] 표시가 필요합니다.")
            elif any(_s(r) not in numbers for r in refs):
                p.append(f"사실 {i}: 출처 번호 {refs} 중 sources 에 없는 번호가 있습니다.")
    return p


def _fact_line(f: dict) -> str:
    refs = "".join(f"[{r}]" for r in _list(f.get("sources")))
    value = _s(f.get("value"))
    head = f"· {_s(f.get('text'))}" + (f" — {value}" if value else "") + (f" {refs}" if refs else "")
    meta = [x for x in (f"기준 {_s(f.get('as_of'))}" if _s(f.get("as_of")) else "",
                        f"변동성 {_s(f.get('volatility'))}" if _s(f.get("volatility")) else "") if x]
    return head + (f" ({', '.join(meta)})" if meta else "")


def summary_to_record(d: dict, research_id: str, topic: str, folder: Path, memo: str = "") -> ResearchRecord:
    facts = [f for f in _list(d.get("facts")) if isinstance(f, dict)]
    volatile = [f for f in facts if _s(f.get("volatility")) in ("높음", "중간")]
    volatile_lines = []
    for f in volatile:
        line = _fact_line(f)
        if _s(f.get("recheck")):
            line += f"\n   ↳ 재확인: {_s(f.get('recheck'))}"
        volatile_lines.append(line)
    sources = []
    for s in _list(d.get("sources")):
        if isinstance(s, dict):
            bits = [x for x in (_s(s.get("org")), _s(s.get("title")), _s(s.get("url")),
                                f"확인 {_s(s.get('checked'))}" if _s(s.get("checked")) else "") if x]
            sources.append(f"[{_s(s.get('no'))}] " + " · ".join(bits))
    kind = _s(d.get("format"))
    if kind and _s(d.get("format_reason")):
        kind = f"{kind} ({_s(d.get('format_reason'))})"
    return ResearchRecord(
        id=research_id,
        status=STATUS_DONE,
        topic=topic or _s(d.get("topic")),
        core_keyword=_s(d.get("core_keyword")),
        related_keywords=", ".join(_s(k) for k in _list(d.get("related_keywords")) if _s(k)),
        search_intent=_s(d.get("search_intent")),
        audience=_s(d.get("audience")),
        kind=kind,
        facts="\n".join(_fact_line(f) for f in facts),
        volatile="\n".join(volatile_lines) or "(변동 정보 없음)",
        as_of=_s(d.get("as_of")),
        volatility=_s(d.get("volatility")),
        recheck=_s(d.get("recheck_note")),
        sources="\n".join(sources),
        unverified="\n".join(_s(u) for u in _list(d.get("unverified")) if _s(u)),
        research_dir=rel(folder),
        memo=memo,
        researched_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
    )


def write_error_log(folder: Path, topic: str, lines: list[str]) -> None:
    """자동화 규칙: 막힌 점은 해당 폴더 error-log.md 에 날짜와 함께 남긴다."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / ERROR_LOG).open("a", encoding="utf-8") as f:
            f.write(f"\n## {datetime.now():%Y-%m-%d %H:%M} — {topic}\n")
            for line in lines:
                f.write(f"- {line}\n")
    except OSError:
        pass
