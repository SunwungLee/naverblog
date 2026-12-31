"""블로그 단계별 모델 지정 = .claude/agents/<이름>.md 의 frontmatter `model:` 한 줄.

앱은 이 값을 읽고 바꾸기만 한다. 터미널에서 claude 를 직접 실행해도 같은 모델이 적용된다.
"""
from __future__ import annotations

from .paths import AGENTS_DIR

STAGES = [
    (1, "researcher", "조사"),
    (2, "title-writer", "제목"),
    (3, "planner", "목차"),
    (4, "blog-writer", "본문"),
    (5, "reviewer", "검토"),
]
MODEL_CHOICES = ["haiku", "sonnet", "opus", "inherit"]


def _split(agent: str) -> tuple[list[str], int]:
    """파일 줄 목록과 frontmatter 닫는 `---` 의 줄 번호."""
    lines = (AGENTS_DIR / f"{agent}.md").read_text(encoding="utf-8").splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"{agent}.md 에 frontmatter 가 없습니다.")
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return lines, i
    raise ValueError(f"{agent}.md frontmatter 가 닫혀 있지 않습니다.")


def read_agent_model(agent: str) -> str:
    """설정된 모델. 없으면 'inherit' (메인 대화 모델을 따름)."""
    lines, end = _split(agent)
    for line in lines[1:end]:
        if line.startswith("model:"):
            return line.split(":", 1)[1].strip() or "inherit"
    return "inherit"


def write_agent_model(agent: str, model: str) -> None:
    model = model.strip() or "inherit"
    if any(c in model for c in ":\n\r#") or " " in model:
        raise ValueError(f"모델 이름이 올바르지 않습니다: {model!r}")
    lines, end = _split(agent)
    newline = "\r\n" if lines[0].endswith("\r\n") else "\n"
    new_line = f"model: {model}{newline}"
    for i in range(1, end):
        if lines[i].startswith("model:"):
            lines[i] = new_line
            break
    else:
        lines.insert(end, new_line)
    (AGENTS_DIR / f"{agent}.md").write_text("".join(lines), encoding="utf-8", newline="")


def model_matches(configured: str, actual: str) -> bool | None:
    """설정 모델과 실제 모델 ID 비교. 판단할 수 없으면 None."""
    if not configured or configured == "inherit" or not actual:
        return None
    configured, actual = configured.lower(), actual.lower()
    if configured in ("sonnet", "opus", "haiku", "fable"):
        return configured in actual
    return actual.startswith(configured) or configured.startswith(actual)
