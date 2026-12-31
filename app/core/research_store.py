"""조사 저장소: 조사 모드가 쓰고 글쓰기 모드가 읽는 곳.

- 블로그 하나 = 시트 하나, 조사 한 건 = 행 하나 (ID 로 찾는다).
- 조사 칸은 조사 모드만 쓴다. 글쓰기 모드는 '글 상태' 칸들과 '상태'(재조사 요청)만 고친다.
- 지금은 로컬 엑셀(ExcelResearchStore). 나중에 Google Sheets 는 ResearchStore 를 구현한 클래스만 추가하면 된다.
- 엑셀에는 앱만 쓴다. Claude 는 research/ 폴더에 결과 파일만 만든다.
"""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, fields
from pathlib import Path

STATUS_DONE = "조사 완료"
STATUS_RERESEARCH = "재조사 요청"
POST_WRITING = "작성 중"
POST_DONE = "완성"

# (속성, 엑셀 머리글). 순서가 새 시트의 열 순서다. 머리글로 열을 찾으므로 사용자가 열 순서를 바꿔도 된다.
COLUMNS = [
    ("id", "ID"),
    ("status", "상태"),
    ("topic", "주제"),
    ("core_keyword", "핵심 키워드"),
    ("related_keywords", "연관 키워드"),
    ("search_intent", "검색 의도"),
    ("audience", "타겟 독자"),
    ("kind", "형식"),
    ("facts", "핵심 사실·수치"),
    ("volatile", "변동 정보"),
    ("as_of", "조사 기준일"),
    ("volatility", "변동성"),
    ("recheck", "재확인 메모"),
    ("sources", "출처"),
    ("unverified", "확인 필요"),
    ("research_dir", "조사 폴더"),
    ("memo", "메모"),
    ("researched_at", "조사 시각"),
    # ---- 글쓰기 모드가 쓰는 칸 ----
    ("post_status", "글 상태"),
    ("post_title", "선택 제목"),
    ("post_folder", "결과 폴더"),
    ("post_date", "글 작성일"),
]
WRITING_FIELDS = ("post_status", "post_title", "post_folder", "post_date")
RESEARCH_FIELDS = tuple(a for a, _ in COLUMNS if a not in WRITING_FIELDS)
HEADER_OF = dict(COLUMNS)

CELL_LIMIT = 32_000  # 엑셀 한 칸 최대 32,767자
WIDTHS = {"ID": 16, "상태": 10, "주제": 24, "핵심 키워드": 18, "연관 키워드": 28, "검색 의도": 36,
          "타겟 독자": 22, "형식": 8, "핵심 사실·수치": 60, "변동 정보": 48, "조사 기준일": 12, "변동성": 8,
          "재확인 메모": 30, "출처": 60, "확인 필요": 30, "조사 폴더": 30, "메모": 20, "조사 시각": 18,
          "글 상태": 10, "선택 제목": 36, "결과 폴더": 30, "글 작성일": 12}


@dataclass
class ResearchRecord:
    id: str = ""
    status: str = ""
    topic: str = ""
    core_keyword: str = ""
    related_keywords: str = ""
    search_intent: str = ""
    audience: str = ""
    kind: str = ""
    facts: str = ""
    volatile: str = ""
    as_of: str = ""
    volatility: str = ""
    recheck: str = ""
    sources: str = ""
    unverified: str = ""
    research_dir: str = ""
    memo: str = ""
    researched_at: str = ""
    post_status: str = ""
    post_title: str = ""
    post_folder: str = ""
    post_date: str = ""


class StoreError(Exception):
    pass


class StoreLockedError(StoreError):
    """다른 프로그램(엑셀)이 파일을 열고 있어 저장하지 못함."""


def sheet_name(blog: str) -> str:
    name = "".join(ch for ch in (blog or "") if ch not in '\\/?*[]:').strip().strip("'")
    return (name or "블로그없음")[:31]


def normalize_topic(text: str) -> str:
    return "".join(str(text or "").split()).lower()


class ResearchStore(ABC):
    @property
    @abstractmethod
    def location(self) -> str: ...

    @abstractmethod
    def list_sheets(self) -> list[str]: ...

    @abstractmethod
    def list_records(self, blog: str) -> list[ResearchRecord]: ...

    @abstractmethod
    def save_research(self, blog: str, rec: ResearchRecord) -> None:
        """조사 칸을 저장한다. 같은 ID 행이 있으면 조사 칸만 바꾸고 글쓰기 칸은 그대로 둔다."""

    @abstractmethod
    def update_fields(self, blog: str, record_id: str, **values: str) -> None:
        """글쓰기 칸 또는 상태만 고친다."""

    def find(self, blog: str, record_id: str) -> ResearchRecord | None:
        return next((r for r in self.list_records(blog) if r.id == record_id), None)


class ExcelResearchStore(ResearchStore):
    def __init__(self, path: str | Path):
        self.path = Path(path)

    @property
    def location(self) -> str:
        return str(self.path)

    # ---- 읽기 -----------------------------------------------------
    def _open(self):
        from openpyxl import Workbook, load_workbook
        if self.path.exists():
            try:
                return load_workbook(self.path)
            except PermissionError as e:
                raise StoreLockedError(f"엑셀 파일을 읽을 수 없습니다 (다른 프로그램이 사용 중): {self.path}") from e
            except Exception as e:  # 손상·다른 형식
                raise StoreError(f"엑셀 파일을 열 수 없습니다: {self.path}\n{e}") from e
        wb = Workbook()
        wb.remove(wb.active)
        return wb

    def list_sheets(self) -> list[str]:
        if not self.path.exists():
            return []
        return list(self._open().sheetnames)

    def list_records(self, blog: str) -> list[ResearchRecord]:
        if not self.path.exists():
            return []
        wb = self._open()
        name = sheet_name(blog)
        if name not in wb.sheetnames:
            return []
        ws = wb[name]
        cols = self._header_map(ws)
        if "ID" not in cols:
            return []
        out = []
        for row in ws.iter_rows(min_row=2, values_only=True):
            values = {}
            for attr, header in COLUMNS:
                idx = cols.get(header)
                v = row[idx - 1] if idx and idx - 1 < len(row) else None
                values[attr] = "" if v is None else str(v)
            if values["id"].strip():
                out.append(ResearchRecord(**values))
        return out

    # ---- 쓰기 -----------------------------------------------------
    def save_research(self, blog: str, rec: ResearchRecord) -> None:
        wb = self._open()
        ws = self._sheet(wb, blog)
        cols = self._header_map(ws, ensure=True)
        row = self._row_of(ws, cols, rec.id) or ws.max_row + 1
        for attr in RESEARCH_FIELDS:
            self._set(ws, row, cols[HEADER_OF[attr]], getattr(rec, attr))
        self._save(wb)

    def update_fields(self, blog: str, record_id: str, **values: str) -> None:
        known = {f.name for f in fields(ResearchRecord)}
        bad = [k for k in values if k not in known or k == "id"]
        if bad:
            raise ValueError(f"알 수 없는 칸: {bad}")
        wb = self._open()
        name = sheet_name(blog)
        if name not in wb.sheetnames:
            raise StoreError(f"'{name}' 시트가 없습니다.")
        ws = wb[name]
        cols = self._header_map(ws, ensure=True)
        row = self._row_of(ws, cols, record_id)
        if not row:
            raise StoreError(f"'{name}' 시트에 {record_id} 행이 없습니다.")
        for attr, v in values.items():
            self._set(ws, row, cols[HEADER_OF[attr]], v)
        self._save(wb)

    # ---- 내부 -----------------------------------------------------
    @staticmethod
    def _header_map(ws, ensure: bool = False) -> dict[str, int]:
        cols = {}
        for cell in ws[1]:
            if cell.value is not None and str(cell.value).strip():
                cols.setdefault(str(cell.value).strip(), cell.column)
        if ensure:
            from openpyxl.styles import Alignment, Font, PatternFill
            from openpyxl.utils import get_column_letter
            nxt = max(cols.values(), default=0) + 1
            for _attr, header in COLUMNS:
                if header not in cols:
                    c = ws.cell(row=1, column=nxt, value=header)
                    c.font = Font(bold=True)
                    c.fill = PatternFill("solid", fgColor="E8EEF7")
                    c.alignment = Alignment(vertical="center")
                    ws.column_dimensions[get_column_letter(nxt)].width = WIDTHS.get(header, 16)
                    cols[header] = nxt
                    nxt += 1
            ws.freeze_panes = "D2"
        return cols

    @staticmethod
    def _row_of(ws, cols: dict[str, int], record_id: str) -> int:
        idc = cols["ID"]
        for r in range(2, ws.max_row + 1):
            v = ws.cell(row=r, column=idc).value
            if v is not None and str(v).strip() == record_id:
                return r
        return 0

    @staticmethod
    def _set(ws, row: int, col: int, value: str) -> None:
        from openpyxl.styles import Alignment
        text = "" if value is None else str(value)
        if len(text) > CELL_LIMIT:
            text = text[:CELL_LIMIT] + "\n… (칸 길이 제한으로 잘림 — 전문은 조사 폴더의 01-research.md)"
        cell = ws.cell(row=row, column=col)
        cell.value = text or None  # ws.cell(value=None) 은 기존 값을 지우지 않는다
        cell.alignment = Alignment(wrap_text=True, vertical="top")

    @staticmethod
    def _sheet(wb, blog: str):
        name = sheet_name(blog)
        return wb[name] if name in wb.sheetnames else wb.create_sheet(name)

    def _save(self, wb) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f"~{self.path.stem}.saving.xlsx")
        try:
            wb.save(tmp)
            os.replace(tmp, self.path)  # 저장 중 실패해도 기존 파일이 깨지지 않게
        except PermissionError as e:
            tmp.unlink(missing_ok=True)
            raise StoreLockedError("엑셀 파일이 다른 프로그램(엑셀 등)에서 열려 있어 저장하지 못했습니다. "
                                   f"파일을 닫고 다시 시도하세요.\n{self.path}") from e
        except OSError as e:
            tmp.unlink(missing_ok=True)
            raise StoreError(f"엑셀 저장 실패: {e}") from e
