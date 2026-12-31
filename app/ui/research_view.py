"""조사 자료 한 건을 읽기 전용으로 보여 주는 HTML (조사 모드 결과·글쓰기 모드 참조 패널 공용)."""
from __future__ import annotations

from html import escape

from core.research_store import ResearchRecord

VOL_COLORS = {"높음": "#dc2626", "중간": "#d97706", "낮음": "#16a34a"}


def _block(text: str) -> str:
    return escape(text or "-").replace("\n", "<br>")


def record_html(rec: ResearchRecord, stale: str = "") -> str:
    vol = rec.volatility.strip()
    badge = (f'<span style="color:{VOL_COLORS.get(vol, "#6b7280")};font-weight:bold">변동성 {escape(vol)}</span>'
             if vol else "")
    rows = [
        ("핵심 키워드", escape(rec.core_keyword or "-")),
        ("연관 키워드", escape(rec.related_keywords or "-")),
        ("검색 의도", _block(rec.search_intent)),
        ("타겟 독자", escape(rec.audience or "-")),
        ("형식", escape(rec.kind or "자동")),
        ("핵심 사실·수치", _block(rec.facts)),
        ("변동 정보", _block(rec.volatile)),
        ("재확인 메모", _block(rec.recheck)),
        ("출처", _block(rec.sources)),
        ("확인 필요", _block(rec.unverified)),
        ("조사 폴더", escape(rec.research_dir or "-")),
    ]
    if rec.memo:
        rows.append(("메모", _block(rec.memo)))
    if rec.post_status or rec.post_folder:
        rows.append(("글", escape(" · ".join(x for x in (rec.post_status, rec.post_title, rec.post_folder) if x))))
    body = "".join(f'<tr><td style="padding:3px 10px 3px 0;white-space:nowrap;vertical-align:top">'
                   f'<b>{k}</b></td><td style="padding:3px 0;vertical-align:top">{v}</td></tr>' for k, v in rows)
    warn = (f'<p style="color:#d97706;font-weight:bold">⚠️ {escape(stale)} — 글쓰기 전에 재조사를 권합니다</p>'
            if stale else "")
    status = escape(rec.status or "")
    return (f'<h3 style="margin:0">{escape(rec.topic or rec.core_keyword)}</h3>'
            f'<p style="margin:2px 0 6px 0">{status} · 조사 기준일 {escape(rec.as_of or "-")} '
            f'· 조사 {escape(rec.researched_at or "-")} {badge}<br>'
            f'<span style="color:#6b7280">ID {escape(rec.id)}</span></p>'
            f'{warn}<table>{body}</table>')
