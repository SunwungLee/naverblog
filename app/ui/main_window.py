"""메인 창: 🔑 글감·제목 / ✍️ 글쓰기 두 화면과, 시트·Claude 실행을 잇는 곳."""
from __future__ import annotations

import time

from PyQt6.QtCore import QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                             QStackedWidget, QVBoxLayout, QWidget)

from core import post
from core.attachments import AttachmentError, build_prompt, prepare_attachment
from core.auth import AuthChecker, AuthStatus
from core.blogs import list_blogs, score_command, title_command, write_command
from core.claude_runner import RunResult
from core.cli_locator import ClaudeNotFoundError, locate_claude
from core.conversation import Conversation, ConversationStore
from core.settings import AppSettings
from core.sheet import WRITING, SheetClient, SheetData, SheetRow, background

from .keywords_page import FIELDS, KeywordsPage
from .session import ChatSession
from .settings_dialog import SettingsDialog
from .themes import apply_theme
from .widgets import SegmentedControl, button, text
from .writing_page import WritingPage

KEYWORDS, WRITE = "keywords", "write"
MAX_PARALLEL = 3            # 구독 사용량 한도 보호
AUTH_CACHE_SEC = 600


class MainWindow(QMainWindow):
    def __init__(self, app: QApplication, auth: AuthStatus, settings: AppSettings):
        super().__init__()
        self.app, self.settings = app, settings
        self.auth, self.auth_at = auth, time.monotonic()
        self.store = ConversationStore()
        self.sessions: dict[str, ChatSession] = {}         # 대화 id → 열어 본 대화
        self.convs = self.store.list()                    # 최근 순
        self.data = SheetData([], [], {})
        self._load_id = 0                                 # 늦게 도착한 옛 응답을 버리는 번호

        self.setWindowTitle("네이버 블로그 도우미")
        self.resize(1440, 900)
        self.setMinimumSize(1100, 680)

        self.keywords, self.writing = KeywordsPage(), WritingPage()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.keywords)
        self.stack.addWidget(self.writing)
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._header())
        lay.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self.running = QLabel()
        self.statusBar().addPermanentWidget(self.running)
        self.statusBar().addPermanentWidget(QLabel("✅ " + auth.message.splitlines()[0]))

        k, w = self.keywords, self.writing
        k.save_requested.connect(self._save_row)
        k.titles_requested.connect(self._ask_titles)
        k.write_requested.connect(self._go_write)
        k.row_opened.connect(lambda r: k.show_session(self._session_for("title", r)))
        k.pane.send.connect(self._send)
        w.row_opened.connect(lambda r: w.show_session(self._session_for("write", r)))
        w.start_requested.connect(self._start_writing)
        w.pane.send.connect(self._send)
        w.quick_send.connect(lambda s, t: self._send(s, t, []))
        w.score_requested.connect(self._score)
        w.save_requested.connect(self._publish)
        w.link_requested.connect(lambda url: QDesktopServices.openUrl(QUrl(url)))
        QTimer.singleShot(0, self._first_load)

    @property
    def blog(self) -> str:
        return self.blogs.currentText()

    @property
    def client(self) -> SheetClient:
        return SheetClient(self.settings.sheet_url, self.settings.sheet_key)

    def _header(self) -> QFrame:
        self.mode = SegmentedControl([("🔑  글감·제목", KEYWORDS), ("✍️  글쓰기", WRITE)])
        self.mode.changed.connect(self._set_mode)
        self.mode.button(KEYWORDS).setShortcut("Ctrl+1")
        self.mode.button(WRITE).setShortcut("Ctrl+2")
        self.blogs = QComboBox()
        self.blogs.addItems(list_blogs())
        if self.settings.last_blog:
            self.blogs.setCurrentText(self.settings.last_blog)
        self._blog_index = self.blogs.currentIndex()
        self.blogs.activated.connect(self._on_blog)
        self.reload_btn = button("🔄 시트 새로고침", slot=self.reload)
        self.reload_btn.setShortcut("F5")
        head = QFrame()
        head.setObjectName("appHeader")
        lay = QHBoxLayout(head)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(10)
        lay.addWidget(text("네이버 블로그 도우미", "appTitle"))
        lay.addWidget(self.mode)
        lay.addStretch()
        lay.addWidget(text("블로그", "muted"))
        lay.addWidget(self.blogs)
        lay.addWidget(self.reload_btn)
        lay.addWidget(button("⚙ 설정", slot=self._settings))
        return head

    def _set_mode(self, mode: str) -> None:
        self.mode.set_current(mode)
        self.stack.setCurrentWidget(self.keywords if mode == KEYWORDS else self.writing)

    def _say(self, message: str) -> None:
        self.statusBar().showMessage(message, 8000)

    # ================================================================ 시트
    def _first_load(self) -> None:
        if self.client.ready:
            self.reload()
        else:
            QMessageBox.information(self, "구글 시트 연결", "처음 한 번 구글 시트를 연결해야 합니다.\n"
                                    "app/README.md 의 '구글 시트 연결' 을 보고 주소와 키를 넣어 주세요.")
            self._settings()

    def reload(self) -> None:
        self._load_id += 1
        mine, blog, client = self._load_id, self.blog, self.client
        self.reload_btn.setEnabled(False)
        self._say("시트를 읽는 중…")

        def done(data: SheetData) -> None:
            if mine != self._load_id:
                return
            self.reload_btn.setEnabled(True)
            self._set_data(data)
            self._say(f"시트에서 글감 {len(data.rows)}개를 읽었습니다.")

        def failed(error: str) -> None:
            if mine == self._load_id:
                self.reload_btn.setEnabled(True)
                self._say("시트를 읽지 못했습니다.")
                QMessageBox.warning(self, "시트를 읽지 못했습니다", error)
        background(lambda: client.list(blog), done, failed)

    def _set_data(self, data: SheetData) -> None:
        self.data = data
        self.keywords.set_data(data)
        self.writing.set_data(data)

    def _patch(self, blog: str, row: SheetRow, old: str = "") -> None:
        """시트에 저장한 줄을 화면 목록에도 반영한다. (다시 읽지 않아도 되게)"""
        if blog != self.blog:
            return
        self._load_id += 1                       # 저장 전에 보낸 새로고침 응답이 덮어쓰지 않게
        self.reload_btn.setEnabled(True)
        old = old or row.key                     # 글감을 고쳐 저장했으면 옛 글감의 줄을 바꾼다
        rows = [row if r.key == old else r for r in self.data.rows]
        if all(r.key != row.key for r in rows):
            rows.append(row)
        self._set_data(SheetData(rows, self.data.known, self.data.forms))

    def _on_blog(self, index: int) -> None:
        if index == self._blog_index:
            return
        if not self.keywords.confirm_leave():
            self.blogs.setCurrentIndex(self._blog_index)
            return
        self._blog_index = index
        self.settings.last_blog = self.blog
        self.settings.save()
        self.keywords._load(SheetRow(kind="리뷰형"))
        self.writing.row = None
        self.writing.show_session(None)
        self._set_data(SheetData([], [], {}))
        self.reload()

    def _save_row(self, before: SheetRow, row: SheetRow) -> None:
        blog, client = self.blog, self.client
        changed = {f: getattr(row, f) for f in FIELDS if getattr(row, f) != getattr(before, f)}
        session = self.keywords.pane.session

        def work() -> None:
            if not before.key:
                client.add(blog, row)
            else:
                client.update(blog, before.keyword, **changed)

        def done(_r) -> None:
            row.key = row.keyword
            if not before.key:
                self._forget(blog, row.key)
                if session:                      # 저장 전에 나눈 제목 대화를 이 글감에 붙인다
                    session.conv.ref["key"] = row.key
                    session.save()
            elif row.key != before.key:          # 글감을 고쳤으면 대화도 따라간다
                self._forget(blog, row.key)
                for c in self.convs:
                    if c.ref.get("blog") == blog and c.ref.get("key") == before.key:
                        c.ref["key"] = row.key
                        self.store.save(c)
            self.keywords.saved(row, before.key)
            self._patch(blog, row, before.key)
            self._say(f"'{row.key}' 글감을 시트에 저장했습니다.")

        def failed(error: str) -> None:
            self.keywords.save_failed()
            QMessageBox.warning(self, "저장하지 못했습니다", error)
        background(work, done, failed)

    # ================================================================ 대화
    def _find(self, kind: str, key: str) -> Conversation | None:
        if not key:
            return None
        want = {"kind": kind, "blog": self.blog, "key": key}
        return next((c for c in self.convs if all(c.ref.get(k) == v for k, v in want.items())), None)

    def _forget(self, blog: str, key: str) -> None:
        """시트에서 지운 글감을 새로 또 적었을 때, 옛 대화가 붙지 않게 한다."""
        for c in self.convs:
            if c.ref.get("blog") == blog and c.ref.get("key") == key:
                c.ref["key"] = f"예전 {key}"
                self.store.save(c)

    def _session_for(self, kind: str, row: SheetRow | None) -> ChatSession | None:
        conv = self._find(kind, row.key) if row else None
        return self._open(conv) if conv else None

    def _open(self, conv: Conversation) -> ChatSession:
        s = self.sessions.get(conv.id)
        if s is None:
            s = self.sessions[conv.id] = ChatSession(conv, self.store, self)
            s.state_changed.connect(self._on_state)
            s.status.connect(lambda _s, m: self._say(m))
            s.file_written.connect(lambda s: QTimer.singleShot(600, lambda: self._refresh_draft(s)))
            s.finished.connect(self._on_finished)
        return s

    def _new(self, kind: str, row: SheetRow, folder: str = "") -> ChatSession:
        conv = Conversation(title=row.keyword, ref={"kind": kind, "blog": self.blog, "key": row.key, "folder": folder})
        self.convs.insert(0, conv)
        return self._open(conv)

    def _refresh_draft(self, s: ChatSession) -> None:
        if s is self.writing.pane.session:
            self.writing.refresh()

    def _on_state(self, s: ChatSession) -> None:
        n = sum(1 for x in self.sessions.values() if x.busy)
        self.running.setText(f"⏳ 실행 중 {n}" if n else "")
        self._refresh_draft(s)
        if s is self.keywords.pane.session:
            self.keywords._sync()

    def _on_finished(self, _s: ChatSession, result: RunResult) -> None:
        if not self.isActiveWindow():
            self.app.alert(self)
        if result.is_error:
            QMessageBox.warning(self, "AI 실행 오류", result.error)

    def _can_run(self) -> bool:
        if sum(1 for s in self.sessions.values() if s.busy) >= MAX_PARALLEL:
            QMessageBox.information(self, "잠시만요", f"동시에 {MAX_PARALLEL}개까지 실행할 수 있어요. 하나가 끝나면 다시 눌러 주세요.")
            return False
        return True

    def _run(self, s: ChatSession, display: str, prompt: str, attachments: list | None = None) -> bool:
        if s.busy or not self._can_run():
            return False
        try:
            command = locate_claude(self.settings.claude_path)
        except ClaudeNotFoundError as e:
            QMessageBox.critical(self, "Claude Code 를 찾을 수 없음", str(e))
            return False
        files = attachments or []

        def start() -> None:
            err = s.start(command, display, prompt, files, self.settings.chat_model)
            if err:
                QMessageBox.warning(self, "실행 실패", err)

        if self.auth.ok and time.monotonic() - self.auth_at < AUTH_CACHE_SEC:
            start()
            return True
        s.set_starting(True)                    # 구독 로그인인지 다시 확인하는 동안 중복 전송을 막는다
        checker = AuthChecker(command, self)

        def checked(status: AuthStatus) -> None:
            self.auth, self.auth_at = status, time.monotonic()
            checker.deleteLater()
            if status.ok:
                start()
            else:
                s.set_starting(False)
                QMessageBox.warning(self, "구독 인증 필요", status.message)
        checker.finished.connect(checked)
        checker.start()
        return True

    def _send(self, s: ChatSession, message: str, files: list) -> None:
        if s.conv.ref.get("kind") == "write" and not s.folder:
            QMessageBox.warning(self, "작업 폴더 없음", "이 글의 작업 폴더가 없어 이어서 쓸 수 없습니다.")
            return
        try:
            ready = [prepare_attachment(f) for f in files]
        except AttachmentError as e:
            QMessageBox.warning(self, "첨부 오류", str(e))
            return
        if self._run(s, message or "(첨부 파일)", build_prompt(message or "첨부 파일을 참고해 주세요.", ready), ready):
            for page in (self.keywords, self.writing):
                if page.pane.session is s:
                    page.pane.input.clear()

    # ================================================================ 글감·제목
    def _ask_titles(self, row: SheetRow) -> None:
        if not self._can_run():
            return
        s = self.keywords.pane.session or self._new("title", row)
        known = self.data.known + [f"{r.keyword} — {r.title}" if r.title else r.keyword
                                   for r in self.data.rows if r.key != row.key]
        if self._run(s, f"제목 후보 받기: {row.keyword}", title_command(self.blog, row, known)):
            self.keywords.show_session(s)

    def _go_write(self, row: SheetRow) -> None:
        self._set_mode(WRITE)
        self.writing.open_row(row)

    # ================================================================ 글쓰기
    def _start_writing(self, row: SheetRow) -> None:
        if not self._can_run():
            return
        blog, client = self.blog, self.client
        self.writing.start_btn.setEnabled(False)

        def done(_r) -> None:
            row.status = WRITING
            try:
                folder = post.create_folder(blog, row)
            except post.PostError as e:
                QMessageBox.warning(self, "시작하지 못했습니다", str(e))
                self.writing.refresh()
                return
            if blog != self.blog:               # 기다리는 동안 블로그를 바꿨다. 폴더만 만들고 멈춘다
                return
            s = self._new("write", row, post.rel(folder))
            self._patch(blog, row)
            self._run(s, f"글쓰기 시작: {row.title}", write_command(post.rel(folder)))

        def failed(error: str) -> None:
            self.writing.refresh()
            QMessageBox.warning(self, "시작하지 못했습니다", error)
        background(lambda: client.update(blog, row.keyword, status=WRITING), done, failed)

    def _score(self, s: ChatSession) -> None:
        score, changed = post.review_score(s.folder)
        if score is not None:
            state = "그 뒤로 글을 고쳤습니다." if changed else "그 뒤로 글이 바뀌지 않았습니다."
            if QMessageBox.question(self, "다시 검토할까요?", f"이미 {score}점으로 검토했습니다. {state}\n"
                                    "검토는 토큰을 많이 씁니다. 다시 할까요?") != QMessageBox.StandardButton.Yes:
                return
        self._run(s, "검토 점수 보기", score_command(post.rel(s.folder)))

    def _publish(self, s: ChatSession, row: SheetRow) -> None:
        folder = s.folder
        try:
            must, hints, final = post.finish(folder)
        except post.PostError as e:
            QMessageBox.warning(self, "저장하지 못했습니다", str(e))
            return
        if must:
            listing = "\n".join(f"- {m}" for m in must)
            if QMessageBox.question(self, "고칠 것이 남았어요", f"아래를 고쳐야 완성본을 만들 수 있습니다.\n\n{listing}\n\n"
                                    "AI 에게 고쳐 달라고 할까요?") == QMessageBox.StandardButton.Yes:
                self._send(s, "완성본을 만들기 전에 아래를 고쳐 줘. 지어내지는 말고, 내가 답해야 하는 건 물어봐 줘.\n" + listing, [])
            return
        title = post.draft_title(folder)
        score, changed = post.review_score(folder)
        lines = [f"제목: {title}", "검토 점수: " + ("아직 검토하지 않음 (점수 칸은 비워 둡니다)" if score is None else
                                               f"{score}점" + (" — 검토한 뒤 글을 고쳐서, 고치기 전 점수입니다" if changed else ""))]
        lines += [f"참고: {h}" for h in hints]
        if row.link:
            lines.append("참고: 드라이브의 예전 파일은 지우지 않고 새로 올립니다.")
        if QMessageBox.question(self, "저장할까요?", "\n".join(lines) + "\n\n구글 드라이브에 올리고 시트를 '발행 대기' 로 바꿉니다."
                                ) != QMessageBox.StandardButton.Yes:
            return
        blog, client = self.blog, self.client
        self.writing.saving.add(s.conv.id)
        self.writing.refresh()

        def work() -> dict:
            html, zipped = post.make_zip(folder)
            try:
                return client.publish(blog, row, title, score, html, zipped)
            finally:
                zipped.unlink(missing_ok=True)

        def done(out: dict) -> None:
            self.writing.saving.discard(s.conv.id)
            row.title, row.status, row.link = title, out["status"], out["url"]
            row.score = "" if score is None else str(score)
            s.notice(f"저장했습니다. 시트의 '{row.key}' 글감은 '{row.status}' 입니다.\n완성본: {post.rel(final)}")
            self._patch(blog, row)
            self.writing.refresh()
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(final)))   # 바로 복사해 네이버에 붙여 넣을 수 있게

        def failed(error: str) -> None:
            self.writing.saving.discard(s.conv.id)
            self.writing.refresh()
            QMessageBox.warning(self, "저장하지 못했습니다", f"{error}\n\n완성본은 이 PC 에 있습니다: {post.rel(final)}\n"
                                "연결이 끊긴 경우 드라이브에는 올라갔을 수 있으니 새로고침해 확인한 뒤 다시 눌러 주세요.")
        background(work, done, failed)

    # ================================================================ 기타
    def _settings(self) -> None:
        old = (self.settings.sheet_url, self.settings.sheet_key)
        if SettingsDialog(self.settings, self.blog, self.auth.message, self).exec():
            apply_theme(self.app, self.settings.theme)
            if old != (self.settings.sheet_url, self.settings.sheet_key) and self.client.ready:
                self.reload()

    def closeEvent(self, e) -> None:
        busy = [s for s in self.sessions.values() if s.busy]
        if self.keywords.saving or self.writing.saving:
            QMessageBox.information(self, "저장하는 중", "시트·드라이브에 저장하고 있습니다. 끝난 뒤 닫아 주세요.")
            e.ignore()
            return
        if not self.keywords.confirm_leave():
            e.ignore()
            return
        if busy and QMessageBox.question(self, "종료", f"실행 중인 AI 작업 {len(busy)}개를 멈추고 닫을까요?") != QMessageBox.StandardButton.Yes:
            e.ignore()
            return
        for s in busy:
            s.stop()
        e.accept()
