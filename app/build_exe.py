"""실행 파일(블로그도우미.exe) 만들기.

사용: app 폴더에서  .venv\\Scripts\\python build_exe.py
결과: 프로젝트 루트에 블로그도우미.exe (더블클릭으로 실행)
exe 는 자기 위치에서 위로 CLAUDE.md 를 찾아 그 폴더를 프로젝트로 쓴다. 프로젝트 폴더 안에 두세요.
"""
import shutil
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR.parent
NAME = "블로그도우미"


def main() -> int:
    try:
        import PyInstaller.__main__ as pyi
    except ImportError:
        print("PyInstaller 가 필요합니다: .venv\\Scripts\\python -m pip install pyinstaller")
        return 1
    work = APP_DIR / "build"
    import make_icon  # ico/ 폴더의 PNG 로 assets/app.ico·app.png 를 새로 만든다
    if make_icon.main() != 0:
        return 1
    assets = APP_DIR / "assets"
    pyi.run([
        str(APP_DIR / "main.py"),
        "--name", NAME,
        "--onefile",
        "--windowed",                    # 콘솔 창 없이 실행
        "--noconfirm",
        "--clean",
        "--icon", str(assets / "app.ico"),                       # 탐색기·작업 표시줄의 exe 아이콘
        "--add-data", f"{assets / 'app.png'};assets",            # 실행 중 창 아이콘
        "--paths", str(APP_DIR),
        "--hidden-import", "argparse", "--hidden-import", "zipfile",  # tools/ 의 도구를 실행 중에 불러 쓴다
        "--distpath", str(PROJECT_ROOT),
        "--workpath", str(work),
        "--specpath", str(work),
    ])
    shutil.rmtree(work, ignore_errors=True)
    print(f"\n완료: {PROJECT_ROOT / (NAME + '.exe')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
