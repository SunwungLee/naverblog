"""조사 모드 입력 정리: 여러 줄 입력·붙여넣기·파일 → 주제 목록 → 중복 표시.

한 줄 = 주제 하나. `주제 | 형식 | 메모` 또는 엑셀에서 복사한 탭 구분(주제 → 형식 → 메모)도 받는다.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path

from .research_store import ResearchRecord, normalize_topic

HEADER_WORDS = {"주제", "키워드", "topic", "keyword", "소재"}
DUP_NEW = ""
DUP_INPUT = "입력 안에서 중복"
DUP_QUEUE = "이미 대기열에 있음"
DUP_SHEET = "이미 조사함"


@dataclass
class InputRow:
    topic: str
    kind: str = ""          # 형식 (빈 값 = 자동)
    memo: str = ""
    dup: str = DUP_NEW      # 중복 상태
    dup_id: str = ""        # 이미 조사한 행 ID (재조사하면 이 행을 덮어쓴다)
    include: bool = True


def _split_line(line: str) -> list[str]:
    sep = "\t" if "\t" in line else "|"
    return [p.strip() for p in line.split(sep)]


def parse_lines(text: str, known_types: list[str] | None = None) -> list[InputRow]:
    rows = []
    known = set(known_types or [])
    for raw in text.splitlines():
        line = raw.strip().lstrip("-*·•").strip()
        if not line or line.startswith("#"):
            continue
        parts = _split_line(line)
        topic = parts[0].strip().strip('"')
        if not topic or topic.lower() in HEADER_WORDS:
            continue
        kind = parts[1] if len(parts) > 1 else ""
        memo = " | ".join(p for p in parts[2:] if p)
        if kind and known and kind not in known and kind != "자동":
            memo = " | ".join(x for x in (kind, memo) if x)  # 형식이 아니면 메모로 본다
            kind = ""
        rows.append(InputRow(topic=topic, kind="" if kind == "자동" else kind, memo=memo))
    return rows


def read_topics_file(path: str | Path) -> str:
    """txt·csv·xlsx 에서 주제 줄 텍스트를 만든다 (첫 열 = 주제, 둘째 = 형식, 셋째 = 메모)."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(p, read_only=True, data_only=True)
        ws = wb.active
        lines = []
        for row in ws.iter_rows(values_only=True):
            cells = ["" if c is None else str(c).replace("\n", " ").strip() for c in row[:3]]
            if any(cells):
                lines.append("\t".join(cells))
        wb.close()
        return "\n".join(lines)
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", "replace")
    if ext == ".csv":
        return "\n".join("\t".join(c.strip() for c in row[:3]) for row in csv.reader(io.StringIO(text)) if any(row))
    return text


def mark_duplicates(rows: list[InputRow], records: list[ResearchRecord], queued_topics: list[str]) -> list[InputRow]:
    """중복은 기본으로 빼 둔다. 이미 조사한 주제는 사용자가 체크하면 재조사(같은 행 덮어쓰기)."""
    done = {}
    for r in records:
        for key in (normalize_topic(r.topic), normalize_topic(r.core_keyword)):
            if key:
                done.setdefault(key, r.id)
    queued = {normalize_topic(t) for t in queued_topics}
    seen = set()
    for row in rows:
        key = normalize_topic(row.topic)
        row.dup, row.dup_id, row.include = DUP_NEW, "", True
        if key in seen:
            row.dup, row.include = DUP_INPUT, False
        elif key in queued:
            row.dup, row.include = DUP_QUEUE, False
        elif key in done:
            row.dup, row.dup_id, row.include = DUP_SHEET, done[key], False
        seen.add(key)
    return rows
