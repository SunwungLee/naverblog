"""앱이 부르는 Claude 의 터미널 명령 검사 (PreToolUse hook).

허용: 원문 읽기·점검 도구 실행뿐. 나머지는 막는다.
읽기 전용 명령(cat, grep 등)은 권한 규칙만으로는 자동 허용되어, 연결 키 파일까지 읽을 수 있다.
"""
import json
import re
import sys

ARG = r"""(?:"[^"$`\\\r\n]*"|'[^'\r\n]*'|[^\s;&|<>$`()"'\\]+)"""
ALLOWED = re.compile(rf"[ \t]*python3? tools/(?:fetch_source|check_post)\.py(?:[ \t]+{ARG})*[ \t]*")


def main() -> int:
    try:
        command = json.load(sys.stdin.buffer)["tool_input"]["command"]
        ok = bool(ALLOWED.fullmatch(command))
    except (ValueError, KeyError, TypeError):
        ok = False
    if ok:
        return 0
    sys.stderr.buffer.write("이 앱에서는 python tools/fetch_source.py 와 tools/check_post.py 만 실행할 수 있습니다. "
                            "파일은 Read·Glob 도구로 보세요.".encode("utf-8"))
    return 2


if __name__ == "__main__":
    sys.exit(main())
