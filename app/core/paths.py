"""앱과 블로그 프로젝트의 주요 경로.

앱은 블로그 프로젝트 루트(이 폴더의 상위)에서 Claude Code 를 실행한다.
그래야 CLAUDE.md, .claude/agents, /blog 명령 같은 기존 설정이 그대로 적용된다.
"""
import sys
from pathlib import Path


def _find_project_root() -> Path:
    """소스 실행이면 app 의 상위 폴더. 실행 파일(.exe)이면 exe 위치에서 위로 CLAUDE.md 를 찾는다."""
    if getattr(sys, "frozen", False):
        start = Path(sys.executable).resolve().parent
        for d in (start, *start.parents):
            if (d / "CLAUDE.md").exists():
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
PRESETS_FILE = DATA_DIR / "presets.json"
RESEARCH_QUEUE_FILE = DATA_DIR / "research_queue.json"

AGENTS_DIR = PROJECT_ROOT / ".claude" / "agents"
OUTPUT_DIR = PROJECT_ROOT / "output"
BLOGS_DIR = PROJECT_ROOT / "prompts" / "02-블로그"
TYPES_DIR = PROJECT_ROOT / "prompts" / "03-글형식"
# 조사 모드 결과: 주제마다 research/<시트>/<조사 ID>/ 폴더 (Claude 가 씀) + 조사 엑셀 (앱만 씀)
RESEARCH_DIR = PROJECT_ROOT / "research"
SUGGEST_DIR = RESEARCH_DIR / "_suggestions"
DEFAULT_WORKBOOK = RESEARCH_DIR / "research-library.xlsx"


def ensure_dirs() -> None:
    for d in (DATA_DIR, CONVERSATIONS_DIR, ATTACH_CACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)
