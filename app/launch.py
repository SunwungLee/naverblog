"""run_app.bat 이 부르는 실행 도우미: 처음이면 설치하고, 앱을 켠다.

- app/.venv 가 없거나 쓸 수 없으면 새로 만든다. (안에는 설치된 패키지만 있다)
- requirements.txt 가 바뀌었을 때만 패키지를 설치한다.
설치 전에 실행되므로 파이썬 기본 기능만 쓴다.
"""
import hashlib
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
VENV = APP / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
REQUIREMENTS = APP / "requirements.txt"
SECRETS = APP / "data" / "secrets.json"
SECRETS_SAMPLE = APP / "data" / "secrets.samples.json"
STAMP = VENV / "installed.txt"      # 마지막으로 설치에 성공한 requirements.txt 의 해시


def works(*args: str) -> bool:
    try:
        return subprocess.run([str(PYTHON), *args], capture_output=True).returncode == 0
    except OSError:
        return False


def prepare() -> str:
    """설치 상태를 맞춘다. 문제가 있으면 안내 문구를 돌려준다."""
    if not works("-c", "import sys, pip; sys.exit(sys.version_info < (3, 10))"):
        print("처음 실행 준비 중입니다. (1/2) 파이썬 환경을 만듭니다…", flush=True)
        if subprocess.call([sys.executable, "-m", "venv", "--clear", str(VENV)]) != 0:
            return ("파이썬 환경을 만들지 못했습니다.\n"
                    "앱이 이미 켜져 있으면 닫고 다시 실행하세요. 그래도 안 되면 파이썬을 다시 설치해 주세요.")
    want = hashlib.sha256(REQUIREMENTS.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    if STAMP.exists() and STAMP.read_text(encoding="utf-8") == want:
        return ""
    print("필요한 프로그램을 설치합니다. (2/2) 인터넷 속도에 따라 몇 분 걸릴 수 있습니다…", flush=True)
    code = subprocess.call([str(PYTHON), "-m", "pip", "install", "--disable-pip-version-check", "-q",
                            "-r", str(REQUIREMENTS)])
    if code == 0:
        STAMP.write_text(want, encoding="utf-8")
        print("설치가 끝났습니다.", flush=True)
        return ""
    if works("-c", "import PyQt6.QtWidgets, docx"):
        print("새로 확인하지 못했지만 이미 설치된 것으로 실행합니다.", flush=True)
        return ""
    return "설치하지 못했습니다. 인터넷 연결을 확인하고 다시 실행해 주세요. (위에 나온 오류를 알려 주시면 도와드릴 수 있어요)"


def make_secrets() -> None:
    """처음 실행이면 예시 파일로 빈 secrets.json 을 만든다. 이미 있으면 건드리지 않는다."""
    if SECRETS_SAMPLE.exists() and not SECRETS.exists():
        SECRETS.write_bytes(SECRETS_SAMPLE.read_bytes())


def main() -> int:
    make_secrets()
    problem = prepare()
    if problem:
        print("\n[문제] " + problem)
        return 1
    print("앱을 켭니다. 앱을 쓰는 동안 이 창은 닫지 마세요.", flush=True)
    if subprocess.call([str(PYTHON), str(APP / "main.py")]) != 0:
        print("\n[문제] 앱이 오류로 끝났습니다. 위에 나온 내용을 복사해 알려 주세요.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
