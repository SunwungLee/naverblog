"""디자인 체계: 색·글꼴·컴포넌트 스타일을 한곳에서 정한다.

두 모드(조사·글쓰기)와 대화 상자가 모두 같은 objectName·속성을 써서 결을 맞춘다.
- 표면: QFrame#card (흰 카드), QFrame#banner[tone=…] (안내 띠), QFrame#appHeader
- 글자: QLabel#h1 · #h2 · #h3 · #muted · #caption · #warn · #error, QLabel#badge[tone=green|amber|red|blue|gray]
- 버튼: 기본(보조) · #primary · #danger · #ghost · #segment(세그먼트 안) · #choice(큰 선택 버튼)
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPalette, QPolygonF
from PyQt6.QtWidgets import QApplication

ACCENT = "#10a37f"

THEMES = {
    "dark": {
        "window": "#16171b", "base": "#1f2126", "alt": "#262930", "text": "#e8e9ec",
        "button": "#262930", "highlight": ACCENT, "muted": "#9aa0a8", "border": "#32353d",
        "accent_soft": "#173a31", "accent_text": "#4fd1a9", "hover": "#2b2e35",
        "warn_bg": "#3a2d12", "warn_fg": "#fbbf24", "red_bg": "#3b1d1d", "red_fg": "#f87171",
        "blue_bg": "#18284a", "blue_fg": "#93b4ff", "gray_bg": "#2b2e35",
    },
    "light": {
        "window": "#f3f4f6", "base": "#ffffff", "alt": "#f7f8fa", "text": "#1c1f24",
        "button": "#ffffff", "highlight": ACCENT, "muted": "#6b7280", "border": "#e2e5ea",
        "accent_soft": "#e6f6f1", "accent_text": "#0b7a5f", "hover": "#f0f2f5",
        "warn_bg": "#fef5e2", "warn_fg": "#a85d00", "red_bg": "#fdecec", "red_fg": "#c62828",
        "blue_bg": "#e9f0ff", "blue_fg": "#2952cc", "gray_bg": "#eef0f3",
    },
}

# 채팅 화면의 말머리 색 (두 테마 모두에서 읽기 쉬운 색)
ROLE_COLORS = {"user": "#3b82f6", "assistant": ACCENT, "notice": "#d97706"}
FONT_FAMILIES = ["Pretendard", "Malgun Gothic", "Apple SD Gothic Neo", "Noto Sans KR", "Segoe UI"]


def colors(name: str) -> dict:
    return THEMES.get(name, THEMES["dark"])


def _font() -> QFont:
    f = QFont()
    f.setFamilies(FONT_FAMILIES)
    f.setPointSize(10)
    return f


def apply_theme(app: QApplication, name: str) -> None:
    c = colors(name)
    app.setStyle("Fusion")
    app.setFont(_font())
    pal = QPalette()
    role = QPalette.ColorRole
    pal.setColor(role.Window, QColor(c["window"]))
    pal.setColor(role.WindowText, QColor(c["text"]))
    pal.setColor(role.Base, QColor(c["base"]))
    pal.setColor(role.AlternateBase, QColor(c["alt"]))
    pal.setColor(role.Text, QColor(c["text"]))
    pal.setColor(role.Button, QColor(c["button"]))
    pal.setColor(role.ButtonText, QColor(c["text"]))
    pal.setColor(role.ToolTipBase, QColor(c["base"]))
    pal.setColor(role.ToolTipText, QColor(c["text"]))
    pal.setColor(role.PlaceholderText, QColor(c["muted"]))
    pal.setColor(role.Highlight, QColor(c["accent_soft"]))
    pal.setColor(role.HighlightedText, QColor(c["text"]))
    pal.setColor(role.Link, QColor("#3b82f6"))
    for role_ in (role.Text, role.ButtonText, role.WindowText):
        pal.setColor(QPalette.ColorGroup.Disabled, role_, QColor(c["muted"]))
    app.setPalette(pal)
    app.setStyleSheet(_qss(c))


def _arrow_icon(color: str) -> str:
    """콤보 상자 ▾ 아이콘. QSS 는 그림 파일만 쓸 수 있어 테마 색으로 한 번 그려 임시 폴더에 둔다."""
    path = Path(tempfile.gettempdir()) / f"blog-helper-arrow-{color.lstrip('#')}.png"
    if not path.exists():
        img = QImage(20, 12, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(2, 2), QPointF(18, 2), QPointF(10, 11)]))
        p.end()
        img.save(str(path))
    return path.as_posix()


def _qss(c: dict) -> str:
    badge = "".join(
        f"QLabel#badge[tone=\"{tone}\"] {{ background: {bg}; color: {fg}; }}\n"
        for tone, bg, fg in (("green", c["accent_soft"], c["accent_text"]), ("amber", c["warn_bg"], c["warn_fg"]),
                             ("red", c["red_bg"], c["red_fg"]), ("blue", c["blue_bg"], c["blue_fg"]),
                             ("gray", c["gray_bg"], c["muted"])))
    banner = "".join(
        f"QFrame#banner[tone=\"{tone}\"] {{ background: {bg}; border-radius: 8px; }}\n"
        f"QFrame#banner[tone=\"{tone}\"] QLabel {{ color: {fg}; }}\n"
        for tone, bg, fg in (("amber", c["warn_bg"], c["warn_fg"]), ("red", c["red_bg"], c["red_fg"]),
                             ("blue", c["blue_bg"], c["blue_fg"]), ("green", c["accent_soft"], c["accent_text"])))
    return f"""
    QMainWindow, QDialog {{ background: {c['window']}; }}
    QToolTip {{ background: {c['base']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 6px; }}

    /* ---- 표면 ---- */
    QFrame#appHeader {{ background: {c['base']}; border-bottom: 1px solid {c['border']}; }}
    QFrame#card {{ background: {c['base']}; border: 1px solid {c['border']}; border-radius: 12px; }}
    QFrame#card QTextBrowser, QFrame#card QListWidget, QFrame#card QTableWidget {{ background: {c['base']}; }}
    QFrame#divider {{ background: {c['border']}; max-height: 1px; min-height: 1px; border: none; }}
    QFrame#stepper {{ background: {c['base']}; border: 1px solid {c['border']}; border-radius: 12px; }}
    {banner}

    /* ---- 글자 ---- */
    QLabel#appTitle {{ font-size: 15px; font-weight: 700; }}
    QLabel#h1 {{ font-size: 19px; font-weight: 700; }}
    QLabel#h2 {{ font-size: 15px; font-weight: 700; }}
    QLabel#h3 {{ font-size: 13px; font-weight: 700; }}
    QLabel#muted {{ color: {c['muted']}; }}
    QLabel#caption {{ color: {c['muted']}; font-size: 12px; }}
    QLabel#warn {{ color: {c['warn_fg']}; }}
    QLabel#error {{ color: {c['red_fg']}; }}
    QLabel#emptyIcon {{ font-size: 34px; }}
    QLabel#badge {{ border-radius: 9px; padding: 2px 8px; font-size: 11px; font-weight: 600; }}
    {badge}
    QLabel#stepDot {{ min-width: 26px; max-width: 26px; min-height: 26px; max-height: 26px; border-radius: 13px;
                      font-weight: 700; background: {c['gray_bg']}; color: {c['muted']}; }}
    QLabel#stepDot[state="run"] {{ background: {ACCENT}; color: white; }}
    QLabel#stepDot[state="done"] {{ background: {c['accent_soft']}; color: {c['accent_text']}; }}
    QLabel#stepDot[state="error"] {{ background: {c['red_bg']}; color: {c['red_fg']}; }}
    QLabel#stepDot[state="stop"] {{ background: {c['warn_bg']}; color: {c['warn_fg']}; }}
    QLabel#stepName {{ font-weight: 600; }}
    QLabel#stepName[state="wait"] {{ color: {c['muted']}; font-weight: 500; }}
    QLabel#stepName[mismatch="true"] {{ color: {c['red_fg']}; }}
    QFrame#stepLine {{ background: {c['border']}; min-height: 2px; max-height: 2px; border: none; }}
    QFrame#stepLine[state="done"] {{ background: {ACCENT}; }}

    /* ---- 버튼 ---- */
    QPushButton, QToolButton#tool {{ background: {c['base']}; color: {c['text']}; border: 1px solid {c['border']};
                  border-radius: 8px; padding: 7px 14px; }}
    QPushButton:hover, QToolButton#tool:hover {{ background: {c['hover']}; }}
    QPushButton:disabled {{ color: {c['muted']}; background: {c['alt']}; }}
    QPushButton#primary {{ background: {ACCENT}; color: white; border: none; font-weight: 700; }}
    QPushButton#primary:hover {{ background: #0e8f70; }}
    QPushButton#primary:disabled {{ background: {c['border']}; color: {c['muted']}; }}
    QPushButton#danger {{ background: transparent; color: {c['red_fg']}; border: 1px solid {c['red_fg']}; }}
    QPushButton#danger:hover {{ background: {c['red_bg']}; }}
    QPushButton#danger:disabled {{ color: {c['muted']}; border-color: {c['border']}; background: transparent; }}
    QPushButton#ghost, QToolButton#ghost {{ background: transparent; border: none; color: {c['muted']};
                       padding: 6px 10px; border-radius: 8px; }}
    QPushButton#ghost:hover, QToolButton#ghost:hover {{ background: {c['hover']}; color: {c['text']}; }}
    QPushButton#ghost:disabled {{ color: {c['border']}; background: transparent; }}
    QToolButton#tool::menu-indicator, QToolButton#ghost::menu-indicator {{ image: none; width: 0; }}
    QPushButton#choice {{ text-align: left; padding: 14px 16px; border-radius: 12px; font-size: 13px; }}
    QPushButton#choice[primary="true"] {{ background: {ACCENT}; color: white; border: none; }}
    QPushButton#choice[primary="true"]:hover {{ background: #0e8f70; }}
    QPushButton#choice:disabled {{ background: {c['alt']}; color: {c['muted']}; border: 1px solid {c['border']}; }}

    QFrame#segmented {{ background: {c['alt']}; border: 1px solid {c['border']}; border-radius: 10px; }}
    QPushButton#segment {{ background: transparent; border: none; border-radius: 7px; padding: 6px 14px;
                          color: {c['muted']}; font-weight: 600; }}
    QPushButton#segment:hover {{ color: {c['text']}; }}
    QPushButton#segment:checked {{ background: {c['base']}; color: {c['accent_text']}; border: 1px solid {c['border']}; }}
    QPushButton#segment:disabled {{ color: {c['border']}; }}

    /* ---- 입력 ---- */
    QLineEdit, QPlainTextEdit, QComboBox, QSpinBox {{ background: {c['base']}; color: {c['text']};
              border: 1px solid {c['border']}; border-radius: 8px; padding: 6px 8px; }}
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {ACCENT}; }}
    QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 22px; border: none; }}
    QComboBox::down-arrow {{ image: url("{_arrow_icon(c['muted'])}"); width: 10px; height: 6px; margin-right: 6px; }}
    QTableWidget QComboBox {{ padding: 1px 6px; border-radius: 6px; }}
    QComboBox QAbstractItemView {{ background: {c['base']}; border: 1px solid {c['border']};
                                  selection-background-color: {c['accent_soft']}; selection-color: {c['text']}; }}
    QPlainTextEdit#composer {{ border: none; background: transparent; padding: 4px; }}
    QFrame#composerBox {{ background: {c['base']}; border: 1px solid {c['border']}; border-radius: 12px; }}

    /* ---- 목록·표 ---- */
    QTextBrowser, QListWidget, QTableWidget {{ background: {c['base']}; border: 1px solid {c['border']};
                  border-radius: 10px; }}
    QTextBrowser {{ padding: 10px; }}
    QTextBrowser#chat {{ border: none; padding: 12px 18px; }}
    QListWidget {{ padding: 4px; outline: none; }}
    QListWidget::item {{ padding: 6px 6px; border-radius: 8px; margin: 1px 0; }}
    QListWidget::item:hover {{ background: {c['hover']}; }}
    QListWidget::item:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
    QListWidget#plain {{ border: none; padding: 0; }}
    QTableWidget {{ gridline-color: transparent; outline: none; }}
    QTableWidget::item {{ padding: 4px 6px; border-bottom: 1px solid {c['alt']}; }}
    QTableWidget::item:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
    QHeaderView::section {{ background: {c['base']}; color: {c['muted']}; border: none;
                           border-bottom: 1px solid {c['border']}; padding: 6px; font-weight: 600; }}
    QTableCornerButton::section {{ background: {c['base']}; border: none; }}

    /* ---- 기타 ---- */
    QSplitter::handle {{ background: transparent; }}
    QSplitter::handle:horizontal {{ width: 10px; }}
    QSplitter::handle:vertical {{ height: 10px; }}
    QProgressBar {{ background: {c['alt']}; border: none; border-radius: 4px; text-align: center;
                   color: {c['muted']}; font-size: 11px; }}
    QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
    QScrollBar::handle {{ background: {c['border']}; border-radius: 4px; min-height: 24px; min-width: 24px; }}
    QScrollBar::handle:hover {{ background: {c['muted']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QMenu {{ background: {c['base']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 4px; }}
    QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
    QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 6px; }}
    QMenuBar {{ background: {c['base']}; }}
    QMenuBar::item:selected {{ background: {c['hover']}; border-radius: 6px; }}
    QStatusBar {{ background: {c['base']}; border-top: 1px solid {c['border']}; color: {c['muted']}; }}
    QStatusBar QLabel {{ color: {c['muted']}; padding: 0 6px; }}
    QCheckBox {{ spacing: 6px; }}
    QGroupBox {{ font-weight: 700; border: 1px solid {c['border']}; border-radius: 10px; margin-top: 14px; padding-top: 8px; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; }}
    QTabWidget::pane {{ border: 1px solid {c['border']}; border-radius: 10px; top: -1px; }}
    QTabBar::tab {{ background: transparent; padding: 7px 14px; color: {c['muted']}; border: none;
                   border-bottom: 2px solid transparent; }}
    QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {ACCENT}; font-weight: 700; }}
    """
