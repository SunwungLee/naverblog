"""네이버 블로그 도우미 GUI 실행 파일.

실행: app 폴더에서 `python main.py`
AI 처리는 PC 에 설치된 Claude Code CLI(구독 로그인)가 담당한다. API 키는 쓰지 않는다.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt6.QtGui import QIcon  # noqa: E402
from PyQt6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from core.paths import ICON_FILE, PROJECT_ROOT, ensure_dirs  # noqa: E402
from core.settings import AppSettings  # noqa: E402
from ui.login_dialog import LoginDialog  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.themes import apply_theme  # noqa: E402


def main() -> int:
    if sys.platform == "win32":
        # python.exe 로 실행해도 작업 표시줄에 파이썬 대신 앱 아이콘이 보이게 한다
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("naver.blog.helper")
    app = QApplication(sys.argv)
    app.setApplicationName("네이버 블로그 도우미")
    if ICON_FILE.exists():
        app.setWindowIcon(QIcon(str(ICON_FILE)))  # 로그인 화면·메인 창·대화상자 모두 적용
    try:
        ensure_dirs()
    except OSError as e:
        QMessageBox.critical(None, "시작 실패", f"데이터 폴더를 만들 수 없습니다.\n{e}")
        return 1
    if not (PROJECT_ROOT / "CLAUDE.md").exists():
        QMessageBox.warning(None, "프로젝트 위치 확인",
                            f"{PROJECT_ROOT} 에 CLAUDE.md 가 없습니다.\n"
                            "실행 파일은 블로그 프로젝트 폴더 안에 있어야 블로그 설정이 적용됩니다.")
    settings = AppSettings.load()
    apply_theme(app, settings.theme)

    # 1) 로그인 화면: 구독 로그인이 이미 돼 있으면 바로 통과
    login = LoginDialog(settings)
    if not login.exec() or not login.status or not login.status.ok:
        return 0

    # 2) 메인 창
    window = MainWindow(app, auth=login.status, settings=settings)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
