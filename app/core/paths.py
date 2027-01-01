"""앱과 블로그 프로젝트의 주요 경로.

앱은 블로그 프로젝트 루트(이 폴더의 상위)에서 Claude Code 를 실행한다.
그래야 CLAUDE.md, .claude/agents, /blog 명령 같은 기존 설정이 그대로 적용된다.
"""
import sys
from pathlib import Path


def _find_project_root() -> Path:
    """소스 실행이면 app 의 상위 폴더. 실행 파일(.exe)이면 exe 위치에서 위로 CLAUDE.md 와 prompts/ 가 함께 있는 곳을 찾는다."""
    if getattr(sys, "frozen", False):
        start = Path(sys.executable).resolve().parent
        for d in (start, *start.parents):
            if (d / "CLAUDE.md").exists() and (d / "prompts").is_dir():   # app/CLAUDE.md 와 헷갈리지 않게
                return d
        return start
    return Path(__file__).resolve().parent.parent.parent


PROJECT_ROOT = _find_project_root()
APP_DIR = PROJECT_ROOT / "app"
# 앱 아이콘. 실행 파일(.exe)은 빌드할 때 묶은 사본을 압축 해제 폴더(_MEIPASS)에서 읽는다.
_BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
ICON_FILE = _BUNDLE_DIR / "assets" / "app.png"

DATA_DIR = APP_DIR / "data"
CONVERSATIONS_DIR = DATA_DIR / "conversations"
# docx 처럼 Claude 가 직접 못 읽는 첨부를 텍스트로 바꿔 두는 곳 (프로젝트 안이라 읽기 권한이 이미 있다)
ATTACH_CACHE_DIR = DATA_DIR / "attachments"
SETTINGS_FILE = DATA_DIR / "settings.json"
# 이 PC 에만 두는 값(시트 주소·연결 키·로그인 이메일). .gitignore 로 git 에서 빼고,
# Claude 도 읽지 못하게 막는다. (claude_runner.DENIED_TOOLS, .claude/settings.json)
SECRETS_FILE = DATA_DIR / "secrets.json"
GUARD_SCRIPT = APP_DIR / "bash_guard.py"
GUARD_SETTINGS = DATA_DIR / "claude-guard.json"

TOOLS_DIR = PROJECT_ROOT / "tools"
OUTPUT_DIR = PROJECT_ROOT / "output"
BLOGS_DIR = PROJECT_ROOT / "prompts" / "02-블로그"


def ensure_dirs() -> None:
    for d in (DATA_DIR, CONVERSATIONS_DIR, ATTACH_CACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)
