"""Claude Code CLI 실행 파일 찾기.

npm 으로 설치한 Claude Code 는 `claude.cmd` 이다. .cmd 를 그대로 실행하면 cmd.exe 를 거쳐
따옴표·특수문자 처리가 불안정하므로, 가능하면 `node cli.js` 를 직접 실행한다.
네이티브 설치(claude.exe)는 그대로 실행한다.
"""
from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

INSTALL_GUIDE = (
    "Claude Code CLI 를 찾을 수 없습니다.\n\n"
    "1) Node.js 18 이상 설치\n"
    "2) 터미널에서: npm install -g @anthropic-ai/claude-code\n"
    "3) 터미널에서 claude 실행 → /login → 'Claude account with subscription' 선택\n\n"
    "이미 설치했다면 [설정] → Claude 경로에 claude.cmd 또는 claude.exe 위치를 지정하세요."
)


class ClaudeNotFoundError(Exception):
    """Claude Code CLI 가 없거나 실행할 수 없을 때."""


@dataclass
class ClaudeCommand:
    program: str
    prefix_args: list[str] = field(default_factory=list)

    def display(self) -> str:
        return " ".join([self.program, *self.prefix_args])


def _from_path(path: Path) -> ClaudeCommand | None:
    if not path.is_file():
        return None
    suffix = path.suffix.lower()
    if suffix == ".exe":
        return ClaudeCommand(str(path))
    if suffix == ".py":  # 테스트용 가짜 CLI 지원
        return ClaudeCommand(sys.executable, [str(path)])
    if suffix in (".js", ".mjs"):
        node = shutil.which("node")
        return ClaudeCommand(node, [str(path)]) if node else None
    # claude.cmd / claude.ps1 / 확장자 없는 셸 스크립트 → 옆의 node_modules 에서 실제 실행 파일을 찾는다
    pkg = path.parent / "node_modules" / "@anthropic-ai" / "claude-code"
    native = pkg / "bin" / "claude.exe"   # 2.1.1xx 이후 npm 설치도 네이티브 실행 파일을 쓴다
    if native.is_file():
        return ClaudeCommand(str(native))
    cli_js = pkg / "cli.js"
    if cli_js.is_file():
        node = shutil.which("node") or str(path.parent / "node.exe")
        if Path(node).is_file():
            return ClaudeCommand(node, [str(cli_js)])
    if suffix in (".cmd", ".bat"):
        return ClaudeCommand(os.environ.get("COMSPEC", "cmd.exe"), ["/d", "/c", str(path)])
    return None


def locate_claude(override: str = "") -> ClaudeCommand:
    """설정값 → PATH → 흔한 설치 위치 순으로 찾는다. 없으면 ClaudeNotFoundError."""
    if override:
        cmd = _from_path(Path(override))
        if cmd:
            return cmd
        raise ClaudeNotFoundError(f"설정한 Claude 경로를 실행할 수 없습니다: {override}\n\n{INSTALL_GUIDE}")

    candidates: list[Path] = []
    for name in ("claude.exe", "claude.cmd", "claude"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    home = Path.home()
    candidates += [
        home / ".local" / "bin" / "claude.exe",
        Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd",
    ]
    for c in candidates:
        cmd = _from_path(c)
        if cmd:
            return cmd
    raise ClaudeNotFoundError(INSTALL_GUIDE)
