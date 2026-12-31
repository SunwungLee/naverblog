"""사용자 정의 프롬프트 프리셋.

`{{input}}` 자리에 입력창 내용이 들어간다. 블로그 단계별 지침은 prompts/ 폴더가 담당하므로
여기는 일반 대화에서 자주 쓰는 짧은 요청만 둔다.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass

from .paths import PRESETS_FILE

PLACEHOLDER = "{{input}}"


@dataclass
class Preset:
    name: str
    template: str


DEFAULT_PRESETS = [
    Preset("첨부 자료 요약", "첨부한 자료를 블로그 글감으로 쓸 수 있게 핵심만 요약해 주세요. 수치는 출처와 함께 적어 주세요.\n\n{{input}}"),
    Preset("문장 다듬기", "아래 글을 네이버 블로그 말투(친근한 존댓말)로 자연스럽게 다듬어 주세요. 사실은 바꾸지 마세요.\n\n{{input}}"),
    Preset("소재 추천", "prompts/04-조사지침.md 의 ## 소재추천 지침으로 블로그 소재 후보를 추천해 주세요. 폴더는 만들지 마세요.\n\n{{input}}"),
]


def apply_preset(template: str, text: str) -> str:
    if PLACEHOLDER in template:
        return template.replace(PLACEHOLDER, text)
    return f"{template}\n\n{text}".strip()


class PresetStore:
    def load(self) -> list[Preset]:
        try:
            data = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
            return [Preset(**p) for p in data]
        except (OSError, ValueError, TypeError):
            return list(DEFAULT_PRESETS)

    def save(self, presets: list[Preset]) -> None:
        PRESETS_FILE.parent.mkdir(parents=True, exist_ok=True)
        PRESETS_FILE.write_text(json.dumps([asdict(p) for p in presets], ensure_ascii=False, indent=2),
                                encoding="utf-8")
