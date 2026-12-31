"""PreToolUse hook: 서브 에이전트 호출에서 `model` 값을 지운다.

목적: 블로그 단계별 모델을 .claude/agents/<에이전트>.md 의 `model:` 로 강제하기.
Claude Code 는 호출 시 넘긴 model 값을 에이전트 파일보다 우선하므로, 그 값을 지워 파일 설정이 적용되게 한다.
model 값이 없으면 아무것도 출력하지 않는다. (정상 흐름 그대로)
"""
import json
import sys


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    tool_input = data.get("tool_input")
    if data.get("tool_name") not in ("Task", "Agent") or not isinstance(tool_input, dict) or "model" not in tool_input:
        return 0
    updated = {k: v for k, v in tool_input.items() if k != "model"}
    json.dump({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "permissionDecisionReason": f"model={tool_input['model']!r} 제거: 에이전트 파일의 model 설정을 따름",
            "updatedInput": updated,
        }
    }, sys.stdout, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
