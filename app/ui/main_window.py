"""메인 창: 공통 헤더 + 두 모드 화면.

- 공통 헤더: 모드 전환 · 블로그 · 조사 엑셀 · 지침 파일. 두 모드가 같은 블로그·엑셀을 쓴다.
- 🔎 조사·키워드 모드 (ResearchPage): 주제 여러 개를 조사만 해서 조사 엑셀(블로그별 시트)에 쌓는다.
- ✍️ 제목·글쓰기 모드 (WritingPage): 글감(조사 자료·대화) · 글 작업 공간 · 글 파일. 조사 엑셀의 자료로 제목부터 쓴다.

두 모드는 따로 실행되고, 둘을 잇는 것은 조사 저장소(엑셀)뿐이다. 모드를 바꿔도 실행 중인 작업은 계속된다.
대화마다 ChatSession(실행기 + 단계 표시 + 채팅 화면 + 진행 패널)이 있고, 창은 지금 고른 대화만 보여 준다.
"""
from __future__ import annotations

import os
import time
from datetime import date
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QActionGroup, QKeySequence
from PyQt6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidgetItem,
                             QMainWindow, QMenu, QMessageBox, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from core.attachments import AttachmentError, build_prompt, extra_dirs, prepare_attachment
from core.auth import AuthChecker, AuthStatus
from core.blogs import blog_write_command, list_blogs
from core.claude_runner import RunResult
from core.cli_locator import ClaudeCommand, ClaudeNotFoundError, locate_claude
from core.conversation import MODE_BLOG, MODE_CHAT, Conversation, ConversationStore
from core.paths import BLOGS_DIR, DEFAULT_WORKBOOK, OUTPUT_DIR, PROJECT_ROOT, TYPES_DIR
from core.presets import Preset, PresetStore, apply_preset
from core.research_queue import Q_RUN, Q_WAIT
from core.research_result import rel
from core.research_runner import ResearchController
from core.research_store import (POST_WRITING, STATUS_RERESEARCH, ExcelResearchStore, ResearchRecord,
                                 StoreError, sheet_name)
from core.settings import AppSettings
from core.writing import WritingError, post_progress, prepare_post_folder, stale_reason

from .login_dialog import LoginDialog
from .preset_dialog import PresetDialog
from .research_page import ResearchPage
from .session import ChatSession
from .settings_dialog import SettingsDialog
from .themes import apply_theme
from .widgets import SegmentedControl, text
from .writing_page import WritingPage

MODE_RESEARCH = "research"
MODE_WRITING = "writing"
PROMPTS_DIR = PROJECT_ROOT / "prompts"

AUTH_CACHE_SEC = 300
# 동시에 돌릴 수 있는 작업 수. 구독 사용량 한도에 빨리 닿지 않도록 제한한다.
MAX_PARALLEL = 3
CHAT_GUARD_PROMPT = (
    "이 대화는 GUI 의 '일반 대화' 모드다. 사용자가 블로그 글 작성을 분명히 요청하지 않으면 "
    "블로그 1~5단계 진행이나 output 폴더 작업을 시작하지 말고 질문에 바로 답한다."
)
BLOG_PLACEHOLDER = "고칠 점을 평소 말투로 적어 주세요 (예: 제목 더 짧게) — Enter 보내기, Shift+Enter 줄바꿈"
CHAT_PLACEHOLDER = "무엇이든 물어보세요 (Enter 보내기, Shift+Enter 줄바꿈) — 파일은 끌어다 놓아도 됩니다"


def display_title(title: str) -> str:
    """예전 대화 제목의 '[블로그] ' 접두어는 목록의 📝 아이콘과 겹치므로 빼고 보여 준다."""
    return title.removeprefix("[블로그] ")


class MainWindow(QMainWindow):
    def __init__(self, app: QApplication, auth: AuthStatus | None = None, settings: AppSettings | None = None):
        super().__init__()
        self.app = app
        self.settings = settings or AppSettings.load()
        self.store = ConversationStore()
        self.preset_store = PresetStore()
        self.presets: list[Preset] = self.preset_store.load()
        self.sessions: dict[str, ChatSession] = {}
        self.current: ChatSession | None = None
        self.auth: AuthStatus | None = None
        self.auth_at = 0.0
        self._auth_checker: AuthChecker | None = None
        self._auth_busy = False
        self._after_auth: list[tuple[ChatSession | None, object, object]] = []
        self._settings_dialog: SettingsDialog | None = None
        self.research = ResearchController(prepare=self._prepare_research_run,
                                           slots_free=lambda: self._running_count() < MAX_PARALLEL,
                                           store_provider=self.research_store,
                                           model_provider=lambda: self.settings.main_model, parent=self)
        self.research.changed.connect(self._sync_controls)
        self.research.saved.connect(self._on_research_saved)
        self.research.message.connect(lambda t: self.statusBar().showMessage(t, 6000))
        self.research.attention.connect(lambda title, body: QMessageBox.warning(self, title, body))
        self.research.all_done.connect(self._on_research_all_done)

        self.setWindowTitle("네이버 블로그 도우미 (Claude Code)")
        self.resize(1440, 900)
        self.setMinimumSize(1100, 680)
        self.setAcceptDrops(True)
        apply_theme(app, self.settings.theme)

        self._build_ui()
        self._build_menus()
        self._show(self._new_session(Conversation()), focus=False)
        self._set_workbook_labels()
        self.set_mode(self.settings.last_mode if self.settings.last_mode in (MODE_RESEARCH, MODE_WRITING)
                      else MODE_RESEARCH)
        if auth and auth.ok:  # 시작 화면에서 이미 확인함
            self._on_auth_checked(auth)
        else:
            self.check_auth()

    # ================================================================ 조사 저장소·블로그
    def workbook_path(self) -> Path:
        return Path(self.settings.research_workbook) if self.settings.research_workbook else DEFAULT_WORKBOOK

    def research_store(self, location: str = "") -> ExcelResearchStore:
        """location 이 없으면 지금 고른 엑셀. 지금은 로컬 엑셀만 있고, Google Sheets 를 붙이면 location 형식으로 나눠 돌려주면 된다."""
        return ExcelResearchStore(location or self.workbook_path())

    def current_blog(self) -> str:
        return self.blog_combo.currentData() or ""

    def _set_workbook_labels(self) -> None:
        path = self.workbook_path()
        self.book_btn.setText(f"📗  {path.name}  ▾")
        self.book_btn.setToolTip(f"조사 엑셀 · '{sheet_name(self.current_blog())}' 시트\n{path}\n"
                                 "두 모드가 같은 파일을 씁니다.")
        self.research_page.set_workbook(str(path))
        self.writing.library.refresh_records()

    def pick_workbook(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "조사 엑셀 파일 (없으면 새로 만듭니다)", str(self.workbook_path()), "Excel (*.xlsx)",
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not path:
            return
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        try:
            ExcelResearchStore(path).list_sheets()
        except StoreError as e:
            QMessageBox.warning(self, "엑셀 파일 확인", str(e))
            return
        self.settings.research_workbook = "" if Path(path).resolve() == DEFAULT_WORKBOOK.resolve() else path
        self.settings.save()
        self._set_workbook_labels()
        self.statusBar().showMessage(f"조사 엑셀: {path}", 6000)

    def refresh_blogs(self, select: str = "") -> None:
        self.blog_combo.blockSignals(True)
        self.blog_combo.clear()
        blogs = list_blogs()
        for b in blogs:
            self.blog_combo.addItem(b, b)
        if not blogs:
            self.blog_combo.addItem("(블로그 파일 없음)", "")
        self.blog_combo.setCurrentIndex(max(0, self.blog_combo.findData(select)))
        self.blog_combo.setEnabled(bool(blogs))
        self.blog_combo.blockSignals(False)

    def set_blog(self, blog: str) -> None:
        idx = self.blog_combo.findData(blog)
        if idx >= 0 and idx != self.blog_combo.currentIndex():
            self.blog_combo.setCurrentIndex(idx)  # → _on_blog_changed

    def _on_blog_changed(self, *_args) -> None:
        blog = self.current_blog()
        if blog and blog != self.settings.last_blog:
            self.settings.last_blog = blog
            self.settings.save()
        self.research_page.on_blog_changed()
        self._set_workbook_labels()

    # ================================================================ UI
    def _build_ui(self) -> None:
        header = self._build_header()
        self.research_page = ResearchPage(self.research, self.research_store, self.current_blog,
                                          parallel=self.settings.research_parallel)
        self.research_page.parallel_combo.currentIndexChanged.connect(self._remember_parallel)
        self.research_page.go_writing.connect(self._open_record_in_writing)

        self.writing = WritingPage(self.research_store, self.current_blog)
        w = self.writing
        self.sidebar = w.library.chat_list
        self.sidebar.itemClicked.connect(self._open_conversation)
        self.sidebar.customContextMenuRequested.connect(self._sidebar_menu)
        w.library.new_chat_btn.clicked.connect(self.new_conversation)
        w.library.go_research.connect(lambda: self.set_mode(MODE_RESEARCH))
        w.start_view.start.connect(self.start_from_research)
        w.start_view.reresearch.connect(self.request_reresearch)
        w.start_view.go_research.connect(lambda: self.set_mode(MODE_RESEARCH))
        w.start_view.new_chat.connect(self.new_conversation)
        w.workspace.followup.connect(self._blog_followup)
        self.pages = w.workspace.pages
        self.input = w.workspace.input
        self.input.set_presets(self.presets)
        self.input.send_requested.connect(self._on_send)
        self.input.stop_requested.connect(lambda: self.current and self.current.stop())
        self.input.rejected_files.connect(lambda names: QMessageBox.warning(
            self, "지원하지 않는 파일", "다음 파일은 첨부할 수 없습니다:\n" + "\n".join(names)
            + "\n\n지원: txt, md, csv, pdf, docx, png, jpg"))

        self.mode_stack = QStackedWidget()
        self.mode_stack.addWidget(self.research_page)
        self.mode_stack.addWidget(self.writing)
        central = QWidget()
        cl = QVBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(header)
        cl.addWidget(self.mode_stack, 1)
        self.setCentralWidget(central)

        self.running_label = QLabel()
        self.auth_label = QLabel("구독 인증 확인 전")
        self.statusBar().addPermanentWidget(self.running_label)
        self.statusBar().addPermanentWidget(self.auth_label)

    def _build_header(self) -> QFrame:
        self.mode_switch = SegmentedControl([("🔎  조사·키워드", MODE_RESEARCH), ("✍️  제목·글쓰기", MODE_WRITING)])
        self.mode_switch.changed.connect(self.set_mode)
        self.mode_switch.button(MODE_RESEARCH).setToolTip("주제 여러 개를 조사만 해서 엑셀(블로그별 시트)에 모읍니다. (Ctrl+1)")
        self.mode_switch.button(MODE_WRITING).setToolTip("조사 자료를 골라 제목 → 목차 → 본문 → 검토를 진행합니다. (Ctrl+2)")

        self.blog_combo = QComboBox()
        self.blog_combo.setMinimumWidth(150)
        self.blog_combo.setToolTip("어느 블로그의 조사·글인지 (prompts/02-블로그/) = 조사 엑셀의 시트")
        self.refresh_blogs(self.settings.last_blog)
        self.blog_combo.currentIndexChanged.connect(self._on_blog_changed)

        self.book_btn = QToolButton()
        self.book_btn.setObjectName("tool")
        self.book_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        bm = QMenu(self.book_btn)
        bm.addAction("엑셀 열기", self._open_workbook)
        bm.addAction("다른 엑셀 파일 고르기…", self.pick_workbook)
        bm.addSeparator()
        bm.addAction("research 폴더 열기", lambda: self._open_path(DEFAULT_WORKBOOK.parent))
        self.book_btn.setMenu(bm)

        guide = QToolButton()
        guide.setObjectName("tool")
        guide.setText("📐  지침  ▾")
        guide.setToolTip("글 결과를 바꾸고 싶을 때 고치는 prompts 파일")
        guide.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        gm = QMenu(guide)
        gm.addAction("고른 블로그 지침", self._open_blog_file)
        gm.addAction("글 형식 지침 폴더", lambda: self._open_path(TYPES_DIR))
        gm.addSeparator()
        gm.addAction("조사 지침 (04-조사지침.md)", lambda: self._open_path(PROMPTS_DIR / "04-조사지침.md"))
        gm.addAction("글쓰기 지침 (05-글쓰기지침.md)", lambda: self._open_path(PROMPTS_DIR / "05-글쓰기지침.md"))
        gm.addAction("공통 지침 (01-공통지침.md)", lambda: self._open_path(PROMPTS_DIR / "01-공통지침.md"))
        gm.addSeparator()
        gm.addAction("블로그 목록 새로고침", lambda: (self.refresh_blogs(self.current_blog()), self._on_blog_changed()))
        guide.setMenu(gm)

        header = QFrame()
        header.setObjectName("appHeader")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(18, 10, 18, 10)
        hl.setSpacing(10)
        hl.addWidget(text("블로그 도우미", "appTitle"))
        hl.addSpacing(10)
        hl.addWidget(self.mode_switch)
        hl.addStretch(1)
        hl.addWidget(text("블로그", "caption"))
        hl.addWidget(self.blog_combo)
        hl.addWidget(self.book_btn)
        hl.addWidget(guide)
        return header

    def _build_menus(self) -> None:
        mb = self.menuBar()

        def action(menu, label, slot, shortcut=None, checkable=False):
            act = QAction(label, self, checkable=checkable)
            if shortcut:
                act.setShortcut(QKeySequence(shortcut))
            act.triggered.connect(slot)
            menu.addAction(act)
            return act

        f = mb.addMenu("파일")
        action(f, "새 자유 대화", self.new_conversation, "Ctrl+N")
        action(f, "대화 내보내기 (JSON)…", self.export_conversation, "Ctrl+S")
        action(f, "대화 불러오기 (JSON)…", self.import_conversation, "Ctrl+O")
        f.addSeparator()
        action(f, "output 폴더 열기", lambda: self._open_path(OUTPUT_DIR) if OUTPUT_DIR.exists() else None)
        action(f, "조사 엑셀 선택…", self.pick_workbook)
        action(f, "조사 엑셀 열기", self._open_workbook)
        f.addSeparator()
        action(f, "종료", self.close, "Ctrl+Q")

        v = mb.addMenu("보기")
        group = QActionGroup(self)
        group.setExclusive(True)
        self.research_mode_act = action(v, "🔎 조사·키워드 모드", lambda: self.set_mode(MODE_RESEARCH), "Ctrl+1", True)
        self.writing_mode_act = action(v, "✍️ 제목·글쓰기 모드", lambda: self.set_mode(MODE_WRITING), "Ctrl+2", True)
        group.addAction(self.research_mode_act)
        group.addAction(self.writing_mode_act)
        v.addSeparator()
        self.side_action = action(v, "글쓰기 모드 오른쪽 패널 (글 파일·조사 참고)",
                                  lambda on: self.writing.side.setVisible(on), "Ctrl+B", True)
        self.side_action.setChecked(True)
        self.dark_action = action(v, "다크 모드", self._toggle_theme, checkable=True)
        self.dark_action.setChecked(self.settings.theme == "dark")

        s = mb.addMenu("설정")
        action(s, "설정…", self.open_settings, "Ctrl+,")
        action(s, "프롬프트 프리셋 관리…", self.open_presets)
        action(s, "구독 인증 다시 확인", self.check_auth)
        action(s, "Claude 계정 로그인…", self.open_login)

    # ================================================================ 대화(세션) 관리
    def _new_session(self, conv: Conversation) -> ChatSession:
        s = ChatSession(conv, self.store, self)
        s.unseen = False
        s.state_changed.connect(self._on_session_state)
        s.saved.connect(lambda _s: self._refresh_sidebar())
        s.status.connect(self._on_session_status)
        s.file_written.connect(self._on_file_written)
        s.stage_done.connect(lambda _s: self.writing.side.refresh_outputs())
        s.finished.connect(self._on_session_finished)
        self.sessions[conv.id] = s
        return s

    def _show(self, s: ChatSession, focus: bool = True) -> None:
        """대화를 작업 화면에 띄운다. focus=False 면 화면은 그대로 두고 대화만 바꿔 둔다 (시작할 때)."""
        prev, self.current = self.current, s
        s.unseen = False
        if self.pages.indexOf(s.page) < 0:
            self.pages.addWidget(s.page)
        self.pages.setCurrentWidget(s.page)
        # 끝난 대화는 화면에서 떠나면 정리한다. (파일에 저장돼 있어 다시 열 수 있다) 실행 중이면 계속 둔다.
        if prev is not None and prev is not s and not prev.busy:
            self._drop(prev)
        side = self.writing.side
        if s.folder:
            side.select_folder(s.folder)
        self._show_reference(s)
        if focus:
            self.writing.show_workspace()
            self.input.edit.setFocus()
        self._sync_controls()
        self._update_mode_label()
        self._refresh_sidebar()

    def _show_reference(self, s: ChatSession) -> None:
        ref = s.conv.research_ref
        if not ref or not ref.get("id"):
            self.writing.side.show_reference(None)
            return
        try:
            rec = self.research_store(ref.get("store", "")).find(ref.get("blog", ""), ref["id"])
        except StoreError as e:
            self.writing.side.show_reference(None, str(e).splitlines()[0])
            return
        self.writing.side.show_reference(rec)

    def _drop(self, s: ChatSession) -> None:
        self.pages.removeWidget(s.page)
        if self.sessions.get(s.conv.id) is s:
            del self.sessions[s.conv.id]
        s.dispose()

    def _running_count(self) -> int:
        """앱 전체 동시 실행 수 (글쓰기 대화 + 조사 모드). MAX_PARALLEL 을 함께 나눠 쓴다."""
        return sum(1 for s in self.sessions.values() if s.busy) + self.research.running_count()

    def _sync_controls(self) -> None:
        cur = self.current
        busy = bool(cur and cur.busy)
        self.input.set_running(busy)
        self.input.set_placeholder(BLOG_PLACEHOLDER if cur and cur.is_blog else CHAT_PLACEHOLDER)
        self.writing.workspace.set_followup(bool(cur and cur.is_blog), not busy and bool(cur and cur.conv.session_id))
        n = self._running_count()
        full = n >= MAX_PARALLEL
        self.writing.start_view.set_can_start(
            not full, f"지금 {MAX_PARALLEL}개가 실행 중이에요 (조사 모드 포함). 하나가 끝나면 시작할 수 있어요." if full else "")
        r = self.research.running_count()
        parts = [f"✍️ 글 {n - r}" if n - r else "", f"🔎 조사 {r}" if r else ""]
        self.running_label.setText("⏳ 실행 중 " + " · ".join(p for p in parts if p) if n else "")
        c = self.research.counts()
        pending = c[Q_WAIT] + c[Q_RUN]
        self.mode_switch.set_label(MODE_RESEARCH, "🔎  조사·키워드" + (f"  ·  {pending}" if pending else ""))
        writing_busy = n - r
        self.mode_switch.set_label(MODE_WRITING, "✍️  제목·글쓰기" + (f"  ·  ⏳{writing_busy}" if writing_busy else ""))
        if cur:
            self.writing.start_view.set_back(display_title(cur.conv.title) if cur.conv.messages or cur.busy else "")

    # ================================================================ 모드
    def set_mode(self, mode: str) -> None:
        research = mode == MODE_RESEARCH
        self.mode_stack.setCurrentWidget(self.research_page if research else self.writing)
        self.mode_switch.set_current(mode)
        (self.research_mode_act if research else self.writing_mode_act).setChecked(True)
        if not research:
            self.writing.library.refresh_records()
            self.writing.side.refresh_outputs()
        if self.settings.last_mode != mode:
            self.settings.last_mode = mode
            self.settings.save()

    def _open_record_in_writing(self, blog: str, record_id: str) -> None:
        """조사 모드의 [이 자료로 글쓰기]."""
        if blog:
            self.set_blog(blog)
        self.set_mode(MODE_WRITING)
        if not self.writing.library.select_record(record_id):
            self.statusBar().showMessage("글쓰기 목록에서 이 자료를 찾지 못했습니다. 블로그·엑셀을 확인하세요.", 8000)

    def _remember_parallel(self, _idx: int) -> None:
        n = self.research_page.parallel_combo.currentData() or 1
        if n != self.settings.research_parallel:
            self.settings.research_parallel = n
            self.settings.save()

    def _open_path(self, path) -> None:
        try:
            os.startfile(str(path))
        except OSError as e:
            QMessageBox.warning(self, "열기 실패", str(e))

    def _open_blog_file(self) -> None:
        blog = self.current_blog()
        self._open_path(BLOGS_DIR / f"{blog}.md" if blog else BLOGS_DIR)

    def _open_workbook(self) -> None:
        path = self.workbook_path()
        if path.exists():
            self._open_path(path)
        else:
            QMessageBox.information(self, "엑셀 없음", f"아직 엑셀 파일이 없습니다. 첫 조사 결과를 저장할 때 만들어집니다.\n{path}")

    def _on_session_state(self, s: ChatSession) -> None:
        self._sync_controls()
        if s is self.current:
            self._update_mode_label()
        self._refresh_sidebar()
        if not s.busy:
            self.research.pump()  # 글쓰기 대화가 자리를 비우면(끝남·인증 실패) 기다리던 조사를 시작

    def _on_session_status(self, s: ChatSession, msg: str) -> None:
        if s is self.current:
            self.statusBar().showMessage(msg, 0 if "응답 중" in msg else 5000)

    def _on_file_written(self, s: ChatSession, path: str) -> None:
        if s is self.current:
            self.writing.side.select_folder_of(path)
        else:
            self.writing.side.refresh_outputs()

    def _on_session_finished(self, s: ChatSession, result: RunResult) -> None:
        if result.is_error and "login" in result.error.lower():
            QMessageBox.warning(self, "로그인 필요", result.error + "\n\n터미널에서 claude → /login 으로 구독 계정에 로그인하세요.")
            self.auth = None
        if s.conv.research_ref:
            self._sync_post_status(s.conv.research_ref)
        self.research.pump()  # 자리가 났으면 기다리던 조사를 시작
        if s is not self.current:
            s.unseen = True
            state = "⏹ 중지됨" if result.stopped else ("❌ 오류" if result.is_error else "✅ 완료")
            self.statusBar().showMessage(f"{state}: {s.conv.title} — 글쓰기 모드 [💬 대화 기록]에서 열어 보세요", 10000)
        self.writing.side.refresh_outputs()
        self._refresh_sidebar()
        if not self.isActiveWindow():
            QApplication.alert(self)  # 다른 창을 보고 있으면 작업 표시줄 아이콘을 깜빡여 알린다

    # ================================================================ 인증
    def _locate(self) -> ClaudeCommand | None:
        try:
            return locate_claude(self.settings.claude_path)
        except ClaudeNotFoundError as e:
            self.auth_label.setText("❌ Claude Code 없음")
            QMessageBox.critical(self, "Claude Code 를 찾을 수 없음", str(e))
            return None

    def check_auth(self, then=None, session: ChatSession | None = None, fail=None) -> None:
        """구독 로그인 확인. 성공하면 기다리던 then() 들을, 실패하면 fail(메시지) 들을 실행한다."""
        command = self._locate()
        if not command:
            if session:
                session.set_starting(False)
            if fail:
                fail("")
            return
        if then:
            self._after_auth.append((session, then, fail))
        if self._auth_busy:  # 이미 확인 중이면 결과를 같이 기다린다
            return
        self._auth_busy = True
        self.auth_label.setText("⏳ 구독 인증 확인 중…")
        self._auth_checker = AuthChecker(command, self)
        self._auth_checker.finished.connect(self._on_auth_checked)
        self._auth_checker.start()

    def _on_auth_checked(self, status: AuthStatus) -> None:
        self._auth_busy = False
        self.auth, self.auth_at = status, time.monotonic()
        self.auth_label.setText(("✅ " if status.ok else "❌ ") + status.message.splitlines()[0])
        if self._settings_dialog:
            self._settings_dialog.set_auth_message(status.message)
        pending, self._after_auth = self._after_auth, []
        if status.ok:
            for _s, then, _fail in pending:
                then()
        elif pending:
            shown = any(f is None for _s, _t, f in pending)
            if shown:
                QMessageBox.warning(self, "구독 인증 필요", status.message)
            for s, _then, fail in pending:
                if s:
                    s.set_starting(False)
                if fail:
                    fail("" if shown else status.message)  # 조사 대기열 여러 건이 같은 창을 여러 번 띄우지 않게
                    shown = True

    def _prepare_research_run(self, then, fail) -> None:
        """조사 모드 실행 준비: Claude Code 찾기 + 구독 인증(캐시) 확인 후 then(command)."""
        command = self._locate()
        if not command:
            fail("")
            return
        if self.auth and self.auth.ok and time.monotonic() - self.auth_at < AUTH_CACHE_SEC:
            then(command)
        else:
            self.check_auth(then=lambda: then(command), fail=fail)

    # ================================================================ 전송
    def _on_send(self, body: str, files: list, preset: Preset | None) -> None:
        body = apply_preset(preset.template, body) if preset else body
        try:
            attachments = [prepare_attachment(f) for f in files]
        except AttachmentError as e:
            QMessageBox.warning(self, "첨부 파일 오류", str(e))
            return
        if self._run(self.current, display=body, prompt=build_prompt(body, attachments),
                     attachments=attachments):
            self.input.clear()

    def _blog_followup(self, msg: str, title_no: int) -> None:
        s = self.current
        if not s or not s.is_blog or not s.conv.session_id:
            QMessageBox.information(self, "글 대화 아님", "먼저 조사 자료로 글을 시작하거나, [💬 대화 기록]에서 글 대화를 여세요.")
            return
        if title_no:
            msg = f"{title_no}번 제목으로 " + msg
        if self._run(s, display=msg, prompt=msg):
            self.writing.workspace.reset_title_pick()

    def start_from_research(self, rec: ResearchRecord, auto: bool) -> None:
        """글쓰기 모드: 조사 자료로 새 글 폴더(00·01 복사본)를 만들고 새 대화에서 제목부터 시작한다."""
        if self._running_count() >= MAX_PARALLEL:
            self._warn_limit()
            return
        blog = self.current_blog()
        if rec.status == STATUS_RERESEARCH and QMessageBox.question(
                self, "재조사 요청 중", "재조사를 요청한 자료입니다. 지금 내용으로 글을 쓸까요?") != QMessageBox.StandardButton.Yes:
            return
        stale = stale_reason(rec)
        if stale:
            box = QMessageBox(QMessageBox.Icon.Warning, "오래된 조사 자료",
                              f"{stale}\n\n변동이 큰 정보가 바뀌었을 수 있습니다. 어떻게 할까요?", parent=self)
            use = box.addButton("그대로 쓰기", QMessageBox.ButtonRole.AcceptRole)
            again = box.addButton("재조사 요청", QMessageBox.ButtonRole.ActionRole)
            box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is again:
                self.request_reresearch(rec)
                return
            if box.clickedButton() is not use:
                return
        try:
            folder = prepare_post_folder(rec, blog)
        except (WritingError, OSError) as e:
            QMessageBox.warning(self, "글 폴더를 만들지 못했습니다", str(e))
            return
        folder_rel = rel(folder)
        store = self.research_store()
        try:
            store.update_fields(blog, rec.id, post_status=POST_WRITING, post_folder=folder_rel,
                                post_date=date.today().isoformat())
        except StoreError as e:
            self.statusBar().showMessage(f"엑셀 글 상태를 적지 못했습니다 (글은 계속 진행): {str(e).splitlines()[0]}", 10000)
        ref = {"blog": blog, "id": rec.id, "folder": folder_rel, "store": store.location}
        s = self._new_session(Conversation(title=(rec.topic or rec.core_keyword)[:40], mode=MODE_BLOG, research_ref=ref))
        self._show(s)
        cmd = blog_write_command(folder_rel, auto)
        self._run(s, display=cmd, prompt=cmd)
        self.writing.library.refresh_records()
        self.writing.side.refresh_outputs()
        self.writing.side.select_folder(folder)

    def request_reresearch(self, rec: ResearchRecord) -> None:
        """글쓰기 모드에서는 조사하지 않는다. 조사 모드 대기열에 넣고 같은 행을 '재조사 요청' 으로 표시한다."""
        blog = self.current_blog()
        if any(i.record_id == rec.id and i.state in (Q_WAIT, Q_RUN) for i in self.research.items):
            QMessageBox.information(self, "재조사 요청", "이미 조사 모드 대기열에 있습니다.")
            return
        kind = rec.kind.split(" (")[0].strip() if "지정" in rec.kind else ""
        self.research.add(blog, rec.topic or rec.core_keyword, kind=kind, memo=rec.memo, replace_id=rec.id)
        try:
            self.research_store().update_fields(blog, rec.id, status=STATUS_RERESEARCH)
        except StoreError as e:
            self.statusBar().showMessage(f"엑셀에 재조사 요청을 표시하지 못했습니다: {str(e).splitlines()[0]}", 10000)
        self.writing.library.refresh_records()
        self.research_page.refresh_queue()
        if QMessageBox.question(self, "재조사 요청",
                                f"'{rec.topic}' 을(를) 조사 모드 대기열에 넣었습니다.\n조사 모드로 가서 시작할까요?") \
                == QMessageBox.StandardButton.Yes:
            self.set_mode(MODE_RESEARCH)

    def _sync_post_status(self, ref: dict) -> None:
        folder = PROJECT_ROOT / ref.get("folder", "")
        if not ref.get("id") or not folder.is_dir():
            return
        try:
            self.research_store(ref.get("store", "")).update_fields(
                ref.get("blog", ""), ref["id"], post_folder=ref["folder"], **post_progress(folder))
        except StoreError as e:
            self.statusBar().showMessage(f"엑셀 글 상태 갱신 실패: {str(e).splitlines()[0]}", 10000)
            return
        self.writing.library.refresh_records()

    def _on_research_saved(self, blog: str) -> None:
        if blog == self.current_blog():
            self.writing.library.refresh_records()

    def _on_research_all_done(self, summary: str) -> None:
        if not self.isActiveWindow():
            QApplication.alert(self)
        if self.mode_stack.currentWidget() is not self.research_page:
            self.statusBar().showMessage("🔎 " + summary, 15000)

    def _warn_limit(self) -> None:
        QMessageBox.information(self, "동시 실행 한도",
                                f"동시에 {MAX_PARALLEL}개까지 실행할 수 있습니다. 실행 중인 작업이 끝나면 다시 시도하세요.")

    def _run(self, s: ChatSession | None, display: str, prompt: str, attachments=()) -> bool:
        """실행 준비(설치·인증 확인) 후 Claude 실행. 시작 절차에 들어가면 True."""
        if s is None or s.busy:
            return False
        if self._running_count() >= MAX_PARALLEL:
            self._warn_limit()
            return False
        command = self._locate()
        if not command:
            return False
        start = lambda: self._start(s, command, display, prompt, list(attachments))
        if self.auth and self.auth.ok and time.monotonic() - self.auth_at < AUTH_CACHE_SEC:
            start()
        else:
            s.set_starting(True)  # 인증 확인 중 중복 전송 방지
            self.check_auth(then=start, session=s)
        return True

    def _start(self, s: ChatSession, command: ClaudeCommand, display: str, prompt: str, attachments: list) -> None:
        guard = CHAT_GUARD_PROMPT if s.conv.mode == MODE_CHAT and self.settings.chat_guard else ""
        err = s.start(command, display, prompt, attachments, model=self.settings.main_model,
                      add_dirs=extra_dirs(attachments), system_prompt=guard)
        if err:
            QMessageBox.warning(self, "실행 실패", err)

    # ================================================================ 대화 목록
    def _refresh_sidebar(self) -> None:
        self.sidebar.clear()
        current_id = self.current.conv.id if self.current else ""
        for c in self.store.list():
            live = self.sessions.get(c.id)
            if live and live.busy:
                icon = "⏳"
            elif live and getattr(live, "unseen", False):
                icon = "🔔"
            else:
                icon = "📝" if c.mode == MODE_BLOG else "💬"
            item = QListWidgetItem(f"{icon}  {display_title(c.title)}\n      {c.updated_at.replace('T', ' ')[:16]}")
            item.setData(Qt.ItemDataRole.UserRole, c.id)
            item.setToolTip(display_title(c.title))
            self.sidebar.addItem(item)
            if c.id == current_id:
                item.setSelected(True)

    def _open_conversation(self, item: QListWidgetItem) -> None:
        conv_id = item.data(Qt.ItemDataRole.UserRole)
        if self.current and self.current.conv.id == conv_id:
            self.writing.show_workspace()
            return
        s = self.sessions.get(conv_id)
        if s is None:
            try:
                s = self._new_session(self.store.load(conv_id))
            except (OSError, ValueError, TypeError) as e:
                QMessageBox.warning(self, "불러오기 실패", str(e))
                return
        self._show(s)

    def new_conversation(self) -> None:
        self.set_mode(MODE_WRITING)
        cur = self.current
        if cur and not cur.busy and not cur.conv.messages and cur.conv.mode == MODE_CHAT:
            self.input.clear()  # 이미 빈 새 대화
            self.writing.show_workspace()
            self._update_mode_label()
            self.input.edit.setFocus()
            return
        self._show(self._new_session(Conversation()))
        self.input.clear()

    def _update_mode_label(self) -> None:
        s = self.current
        if not s:
            return
        if s.is_blog:
            title, kind = display_title(s.conv.title), "글"
            state = "단계마다 결과를 확인하고, 아래 버튼으로 다음 단계를 진행해요"
        else:
            title, kind = (display_title(s.conv.title) if s.conv.messages else "새 자유 대화"), "자유 대화"
            state = "이어서 대화합니다" if s.conv.session_id else "글과 상관없이 무엇이든 물어보세요"
        if s.busy:
            state = "⏳ 실행 중 — 다른 화면으로 옮겨도 계속 진행돼요"
        self.writing.workspace.set_header(title, state, kind)

    def _sidebar_menu(self, pos) -> None:
        item = self.sidebar.itemAt(pos)
        if not item:
            return
        conv_id = item.data(Qt.ItemDataRole.UserRole)
        live = self.sessions.get(conv_id)
        menu = QMenu(self)
        export = menu.addAction("내보내기 (JSON)…")
        delete = menu.addAction("삭제")
        delete.setEnabled(not (live and live.busy))
        chosen = menu.exec(self.sidebar.mapToGlobal(pos))
        if chosen == delete:
            if QMessageBox.question(self, "삭제", "이 대화를 삭제할까요?") == QMessageBox.StandardButton.Yes:
                self.store.delete(conv_id)
                if live is self.current:
                    self._show(self._new_session(Conversation()), focus=False)
                    self.writing.show_start()
                elif live:
                    self._drop(live)
                self._refresh_sidebar()
        elif chosen == export:
            self._export(live.conv if live else self.store.load(conv_id))

    def export_conversation(self) -> None:
        if not self.current or not self.current.conv.messages:
            QMessageBox.information(self, "내보내기", "저장할 대화가 없습니다.")
            return
        self._export(self.current.conv)

    def _export(self, conv: Conversation) -> None:
        safe = "".join(ch for ch in conv.title if ch not in '\\/:*?"<>|').strip() or conv.id
        path, _ = QFileDialog.getSaveFileName(self, "대화 내보내기", f"{safe}.json", "JSON (*.json)")
        if path:
            try:
                ConversationStore.export(conv, path)
                self.statusBar().showMessage(f"저장됨: {path}", 5000)
            except OSError as e:
                QMessageBox.warning(self, "저장 실패", str(e))

    def import_conversation(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "대화 불러오기", "", "JSON (*.json)")
        if not path:
            return
        try:
            conv = self.store.import_file(path)
        except (OSError, ValueError, TypeError, KeyError) as e:
            QMessageBox.warning(self, "불러오기 실패", f"대화 JSON 형식이 아닙니다.\n{e}")
            return
        self.set_mode(MODE_WRITING)
        self._show(self._new_session(conv))

    # ================================================================ 설정
    def _toggle_theme(self, dark: bool) -> None:
        self.settings.theme = "dark" if dark else "light"
        self.settings.save()
        apply_theme(self.app, self.settings.theme)
        for s in self.sessions.values():
            if not s.busy:  # 실행 중인 화면은 스트리밍 중이라 다시 그리지 않는다
                s.chat.show_messages(s.conv.messages)

    def open_settings(self) -> None:
        msg = self.auth.message if self.auth else "아직 확인하지 않았습니다."
        dlg = SettingsDialog(self.settings, msg, self)
        dlg.recheck_auth.connect(self.check_auth)
        self._settings_dialog = dlg
        if dlg.exec():
            apply_theme(self.app, self.settings.theme)
            self.dark_action.setChecked(self.settings.theme == "dark")
            for s in self.sessions.values():
                s.stages.refresh_models()
            self.auth = None  # Claude 경로가 바뀌었을 수 있으니 다음 실행 때 다시 확인
            self.check_auth()
        self._settings_dialog = None

    def open_login(self) -> None:
        if self._running_count():
            QMessageBox.information(self, "실행 중", "실행 중인 작업이 모두 끝난 뒤 로그인하세요.")
            return
        dlg = LoginDialog(self.settings, self)
        if dlg.exec() and dlg.status:
            self._on_auth_checked(dlg.status)

    def open_presets(self) -> None:
        dlg = PresetDialog(self.presets, self)
        if dlg.exec():
            self.presets = dlg.presets
            self.preset_store.save(self.presets)
            self.input.set_presets(self.presets)

    # ================================================================ 창 이벤트
    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls() and self.mode_stack.currentWidget() is self.writing:
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        self.input.add_files([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
        self.writing.show_workspace()

    def closeEvent(self, e) -> None:
        running = [s for s in self.sessions.values() if s.busy]
        n_research = self.research.running_count()
        if running or n_research:
            if QMessageBox.question(self, "종료", f"실행 중인 작업이 {len(running) + n_research}개 있습니다. 모두 중지하고 종료할까요?\n"
                                    "(조사 대기열은 저장돼 있어 다음에 이어서 할 수 있습니다)") \
                    != QMessageBox.StandardButton.Yes:
                e.ignore()
                return
            for s in running:
                s.stop()
            self.research.stop()
        e.accept()
