"""첨부 파일 검사와 준비.

블로그 자료용 형식만 받는다. Claude Code 의 Read 도구는 txt·md·csv·pdf·이미지를 직접 읽지만
docx 는 못 읽으므로 텍스트 파일로 바꿔서 그 경로를 넘긴다.

첨부한 파일은 app/data/attachments/ 로 복사해서 넘긴다. 원래 폴더의 읽기 권한은 주지 않는다.
(폴더를 열어 주면 그 안의 다른 파일까지 읽힌다)
"""
from __future__ import annotations

import hashlib
import shutil
from dataclasses import dataclass
from pathlib import Path

from .paths import ATTACH_CACHE_DIR

SUPPORTED_EXTS = {".txt", ".md", ".csv", ".pdf", ".docx", ".png", ".jpg", ".jpeg"}
MAX_BYTES = 30 * 1024 * 1024
FILE_DIALOG_FILTER = "블로그 자료 (*.txt *.md *.csv *.pdf *.docx *.png *.jpg *.jpeg)"


class AttachmentError(Exception):
    pass


@dataclass
class Attachment:
    original: Path
    prepared: Path      # Claude 에 넘길 경로 (복사본. docx 는 변환된 txt)
    note: str = ""


def is_supported(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_EXTS


def _cache_dir(src: Path) -> Path:
    """파일마다 따로 두는 폴더. 이름이 같은 파일이 서로 덮어쓰지 않게 한다."""
    out = ATTACH_CACHE_DIR / hashlib.sha1(str(src).encode("utf-8")).hexdigest()[:8]
    out.mkdir(parents=True, exist_ok=True)
    return out


def _docx_to_text(src: Path) -> Path:
    try:
        import docx  # python-docx
    except ImportError as e:
        raise AttachmentError("docx 변환에 python-docx 가 필요합니다: pip install python-docx") from e
    try:
        document = docx.Document(str(src))
    except Exception as e:  # 손상·암호화 파일 등
        raise AttachmentError(f"docx 를 열 수 없습니다: {src.name} ({e})") from e
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        parts.append("")
        for row in table.rows:
            parts.append(" | ".join(cell.text.strip() for cell in row.cells))
    out = _cache_dir(src) / f"{src.stem}.txt"
    out.write_text("\n".join(parts), encoding="utf-8")
    return out


def prepare_attachment(path: str | Path) -> Attachment:
    src = Path(path).resolve()
    if not src.is_file():
        raise AttachmentError(f"파일이 없습니다: {src}")
    if not is_supported(src):
        raise AttachmentError(f"지원하지 않는 형식입니다: {src.name}\n지원: {', '.join(sorted(SUPPORTED_EXTS))}")
    if src.stat().st_size > MAX_BYTES:
        raise AttachmentError(f"파일이 너무 큽니다 (30MB 초과): {src.name}")
    if src.suffix.lower() == ".docx":
        return Attachment(src, _docx_to_text(src), f"원본 {src.name} 을 텍스트로 변환함")
    try:
        copied = _cache_dir(src) / src.name
        shutil.copyfile(src, copied)
    except OSError as e:
        raise AttachmentError(f"첨부 파일을 복사하지 못했습니다: {src.name} ({e})") from e
    return Attachment(src, copied)


def build_prompt(text: str, attachments: list[Attachment]) -> str:
    if not attachments:
        return text
    lines = [text, "", "[첨부 파일 — Read 도구로 직접 읽어서 참고하세요]"]
    for a in attachments:
        lines.append(f"- {a.prepared}" + (f" ({a.note})" if a.note else ""))
    return "\n".join(lines)
