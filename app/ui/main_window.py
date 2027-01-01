"""메인 창: 글 목록 화면과, 시트·드라이브·Claude 를 잇는 곳."""
from __future__ import annotations

import time
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QApplication, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
                             QMessageBox, QVBoxLayout, QWidget)

from core import post
from core.attachments import AttachmentError, build_prompt, prepare_attachment
from core.auth import AuthChecker, AuthStatus, is_auth_error
from core.blogs import fix_command, list_blogs
from core.claude_runner import RunResult
from core.cli_locator import ClaudeNotFoundError, locate_claude
from core.conversation import Conversation, ConversationStore
from core.paths import OUTPUT_DIR
from core.settings import AppSettings
from core.sheet import DONE, PICKED, READY, Conflict, SheetClient, SheetData, SheetRow, background

from .add_dialog import AddDialog
from .posts_page import PostsPage
from .session import ChatSession
from .settings_dialog import ACCOUNT, SHEET, SettingsDialog
from .themes import apply_theme
from .widgets import button, set_role, text

MAX_PARALLEL = 3            # 구독 사용량 한도 보호
AUTH_CACHE_SEC = 600


def _safe_name(name: str) -> str:
    return "".join(ch for ch in name if ch not in '\\/:*?"<>|').strip(" .") or "파일"


class MainWindow(QMainWindow):
    def __init__(self, app: QApplication, settings: AppSettings):
        super().__init__()
        self.app, self.settings = app, settings
        self.auth, self.auth_at = AuthStatus(False, "아직 확인하지 않았습니다."), 0.0
        self.expired = False                              # 실행이 만료 오류로 끝났다 (설정에서 다시 로그인)
        self.store = ConversationStore()
        self.library = post.Library()
        self.sessions: dict[str, ChatSession] = {}         # 대화 id → 열어 본 대화
        self.convs = self.store.list()                    # 최근 순
        self._load_id = 0                                 # 늦게 도착한 옛 응답을 버리는 번호
        self._saving = False
        self._fetching: set[str] = set()

        self.setWindowTitle("네이버 블로그 도우미")
        self.resize(1440, 900)
        self.setMinimumSize(1100, 680)

        self.page = PostsPage()
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._header())
        lay.addWidget(self.page, 1)
        self.setCentralWidget(root)
        self.running = QLabel()
        self.statusBar().addPermanentWidget(self.running)

        p = self.page
        p.selected.connect(self._select)
        p.add_requested.connect(self._add)
        p.fix_requested.connect(self._fix)
        p.open_requested.connect(self._open_post)
        p.images_requested.connect(self._get_images)
        p.save_requested.connect(self._publish)
        p.done_requested.connect(self._done)
        p.pane.send.connect(self._send)
        QTimer.singleShot(0, self._first_load)
        QTimer.singleShot(0, self._check_login)

    @property
    def blog(self) -> str:
        return self.blogs.currentText()

    @property
    def client(self) -> SheetClient:
        return SheetClient(self.settings.sheet_url, self.settings.sheet_key)

    def _header(self) -> QFrame:
        self.blogs = QComboBox()
        self.blogs.addItems(list_blogs())
        if self.settings.last_blog:
            self.blogs.setCurrentText(self.settings.last_blog)
        self._blog_index = self.blogs.currentIndex()
        self.blogs.activated.connect(self._on_blog)
        self.reload_btn = button("🔄 새로고침", tip="시트를 다시 읽습니다 (F5)", slot=self.reload)
        self.reload_btn.setShortcut("F5")
        self.sheet_btn = button("📊 시트 열기", slot=lambda: QDesktopServices.openUrl(QUrl(self.page.data.url)))
        self.sheet_btn.setEnabled(False)
        head = QFrame()
        head.setObjectName("appHeader")
        lay = QHBoxLayout(head)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(10)
        lay.addWidget(text("네이버 블로그 도우미", "appTitle"))
        lay.addStretch()
        lay.addWidget(text("블로그", "muted"))
        lay.addWidget(self.blogs)
        lay.addWidget(self.reload_btn)
        lay.addWidget(self.sheet_btn)
        self.settings_btn = button("⚙ 설정", slot=lambda: self._settings())
        lay.addWidget(self.settings_btn)
        return head

    def _say(self, message: str) -> None:
        self.statusBar().showMessage(message, 8000)

    # ================================================================ 시트
    def _first_load(self) -> None:
        if self.client.ready:
            self.reload()
        else:
            QMessageBox.information(self, "구글 시트 연결", "처음 한 번 구글 시트를 연결해야 합니다.\n"
                                    "app/README.md 의 '구글 시트 연결' 을 보고 주소와 키를 넣어 주세요.")
            self._settings(SHEET)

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
        self.sheet_btn.setEnabled(data.url.startswith("https://"))
        self.page.set_data(data)

    def _patch(self) -> None:
        """시트에 저장한 줄 상태를 화면에 반영한다."""
        self._load_id += 1                       # 저장 전에 보낸 새로고침 응답이 덮어쓰지 않게
        self.reload_btn.setEnabled(True)
        self._set_data(self.page.data)

    def _on_blog(self, index: int) -> None:
        if index == self._blog_index:
            return
        self._blog_index = index
        self.settings.last_blog = self.blog
        self.settings.save()
        self._set_data(SheetData([], {}))
        self.reload()

    def _add(self) -> None:
        kind = self.page.kinds.current()
        self._add_dialog(self.blog, SheetRow(kind=kind))

    def _add_dialog(self, blog: str, row: SheetRow) -> None:
        dialog = AddDialog(self.page.data, row, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        row, client = dialog.row(), self.client
        self._say(f"'{row.keyword}' 글감을 추가하는 중…")

        def done(_r) -> None:
            self._say(f"'{row.keyword}' 글감을 '쓰기' 로 넣었습니다.")
            if blog != self.blog:
                return
            self.page.data.rows.append(row)
            self.page.kinds.set_current(row.kind)
            self.page.filter.set_current("todo")
            self._patch()

        def failed(error: str) -> None:
            QMessageBox.warning(self, "추가하지 못했습니다", error)
            self._add_dialog(blog, row)          # 적은 내용을 잃지 않게 다시 연다
        background(lambda: client.add(blog, row), done, failed)

    # ================================================================ 글 받기
    def _select(self, row: SheetRow | None) -> None:
        """고를 때는 아무것도 받지 않는다. 이 PC 에 받아 둔 최신 글이 있으면 연결만 한다."""
        self.page.show_session(None)
        if not row or not row.link or row.status != READY:
            return
        if self.library.base(self.blog, row.id) == row.link:
            self.page.folder = self.library.folder(self.blog, row.id)
            self.page.edited = self.library.edited(self.blog, row.id)
        self.page.loading = f"{self.blog}|{row.id}" in self._fetching

    def _fetch(self, then, missing=None) -> None:
        """작업 파일을 드라이브에서 받아 풀고 then() 을 부른다. 받지 못하면 missing(오류) 또는 화면 띠에 알린다."""
        blog, client, row = self.blog, self.client, self.page.row
        key = f"{blog}|{row.id}"
        if key in self._fetching:
            return
        self._fetching.add(key)
        self.page.loading, self.page.error = True, ""
        self.page.refresh()
        had_edits = self.library.edited(blog, row.id)
        old = self.library.folder(blog, row.id)
        link = row.link

        def done(new) -> None:
            self._fetching.discard(key)
            self.library.record(blog, row.id, new, link)
            if not self._current(blog, row):
                return
            self.page.folder, self.page.loading, self.page.edited = new, False, False
            if had_edits:
                QMessageBox.information(self, "새로 저장된 글", "다른 곳에서 새로 저장한 글이라 새로 받았습니다.\n"
                                        f"이 PC 에서 고치던 내용은 {post.rel(old)} 에 남아 있습니다.")
            then()

        def failed(error: str) -> None:
            self._fetching.discard(key)
            if self._current(blog, row):
                self.page.loading = False
                self.page.error = "" if missing else error
                self.page.refresh()
                if missing:
                    missing(error)
        background(lambda: post.extract(client.file(blog, row, "work")[1]), done, failed)

    def _current(self, blog: str, row: SheetRow) -> bool:
        return blog == self.blog and bool(self.page.row) and self.page.row.id == row.id

    # ================================================================ 열기·이미지·발행 완료
    def _open_post(self) -> None:
        row, folder = self.page.row, self.page.folder
        if not row.link:
            self._remake("글", open_after=True)
            return
        if self.page.edited:
            QMessageBox.information(self, "먼저 저장", "고친 내용을 [다시 저장] 하면 새 글이 열립니다.")
            return
        final = post.final_html(folder) if folder else None
        if final:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(final)))
            return
        self._download("html", row, lambda path: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))))

    def _get_images(self) -> None:
        if not self.page.row.images:
            self._remake("이미지", open_after=not self.page.row.link)
            return
        def show(path) -> None:
            self._say(f"이미지를 받았습니다: {path}")
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
        self._download("images", self.page.row, show)

    def _download(self, which: str, row: SheetRow, then) -> None:
        blog, client = self.blog, self.client
        where = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        self._say("드라이브에서 받는 중…")

        def work():
            name, data = client.file(blog, row, which)
            target = Path(where or OUTPUT_DIR) / _safe_name(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            return target
        background(work, then, lambda e: QMessageBox.warning(self, "받지 못했습니다", e))

    def _remake(self, what: str, open_after: bool) -> None:
        """시트에 글이나 이미지 링크가 없다. 작업 파일이 있으면 AI 없이 다시 만들어 올리고, 없으면 다시 쓰게 한다."""
        row, blog = self.page.row, self.blog
        if QMessageBox.question(self, f"{what} 다시 만들기", f"'{row.title or row.keyword}' 의 {what}{'가' if what == '이미지' else '이'} 시트에 없습니다.\n"
                                "드라이브의 작업 파일로 다시 만들어 올릴까요?") != QMessageBox.StandardButton.Yes:
            return

        def upload() -> None:
            self._upload(blog, row, self.page.folder, False, open_after)

        def missing(error: str) -> None:
            if QMessageBox.question(self, "처음부터 다시 쓸까요?", f"{error}\n\n시트를 '쓰기' 로 돌리면 예약 실행이 "
                                    "처음부터 다시 씁니다. 그렇게 할까요?") == QMessageBox.StandardButton.Yes:
                self._rewrite(blog, row)
        if self.page.folder:
            upload()
        else:
            self._fetch(upload, missing)

    def _rewrite(self, blog: str, row: SheetRow) -> None:
        client = self.client

        def done(_r) -> None:
            row.status = PICKED
            self._say(f"'{row.keyword}' 을 '쓰기' 로 돌렸습니다.")
            if blog == self.blog:
                self._patch()
        background(lambda: client.rewrite(blog, row), done,
                   lambda e: QMessageBox.warning(self, "바꾸지 못했습니다", e))

    def _done(self) -> None:
        row, blog, client = self.page.row, self.blog, self.client
        ask = QMessageBox(QMessageBox.Icon.Question, "발행 완료", f"'{row.title or row.keyword}'\n\n"
                          "네이버에 이미 올린 글인가요?\n시트를 '발행 완료' 로 바꾸고 목록에서 뺍니다.", parent=self)
        yes = ask.addButton("네, 올렸어요", QMessageBox.ButtonRole.AcceptRole)
        no = ask.addButton("취소", QMessageBox.ButtonRole.RejectRole)
        ask.setDefaultButton(no)                 # Enter 를 눌러도 바뀌지 않게
        ask.setEscapeButton(no)
        ask.exec()
        if ask.clickedButton() is not yes:
            return

        def done(_r) -> None:
            row.status = DONE
            self._say(f"'{row.keyword}' 을 '발행 완료' 로 바꿨습니다.")
            if blog == self.blog:
                self._patch()
        background(lambda: client.done(blog, row), done,
                   lambda e: QMessageBox.warning(self, "바꾸지 못했습니다", e))

    # ================================================================ 고치기 대화
    def _fix(self) -> None:
        row, folder = self.page.row, self.page.folder
        if not folder:
            self._fetch(self._fix)
            return
        ref = {"kind": "edit", "blog": self.blog, "key": row.id, "folder": post.rel(folder)}
        conv = next((c for c in self.convs if c.ref == ref), None)
        if not conv:
            conv = Conversation(title=row.keyword, ref=ref)
            self.convs.insert(0, conv)
        self.page.show_session(self._open(conv))
        self.page.show_chat(True)
        self.page.pane.input.edit.setFocus()

    def _open(self, conv: Conversation) -> ChatSession:
        s = self.sessions.get(conv.id)
        if s is None:
            s = self.sessions[conv.id] = ChatSession(conv, self.store, self)
            s.state_changed.connect(self._on_state)
            s.status.connect(lambda _s, m: self._say(m))
            s.file_written.connect(lambda s: QTimer.singleShot(600, lambda: self._changed(s)))
            s.finished.connect(self._on_finished)
        return s

    def _changed(self, s: ChatSession) -> None:
        if s is self.page.pane.session and self.page.row and s.folder == self.page.folder:
            self.page.edited = self.library.edited(self.blog, self.page.row.id)
            self.page.refresh()

    def _on_state(self, s: ChatSession) -> None:
        n = sum(1 for x in self.sessions.values() if x.busy)
        self.running.setText(f"⏳ 실행 중 {n}" if n else "")
        self._changed(s)
        self.page.refresh()

    def _on_finished(self, _s: ChatSession, result: RunResult) -> None:
        if not self.isActiveWindow():
            self.app.alert(self)
        if result.is_error and is_auth_error(result.error):
            self._set_auth(AuthStatus(False, "Claude 로그인이 만료되었습니다."), expired=True)
            self._ask_login("이 PC 의 Claude 로그인이 만료되었습니다.")
        elif result.is_error:
            QMessageBox.warning(self, "AI 실행 오류", result.error)

    # ================================================================ 로그인 (설정에서 한다)
    def _set_auth(self, status: AuthStatus, expired: bool = False) -> None:
        self.auth, self.auth_at, self.expired = status, time.monotonic(), expired
        need = expired or not status.ok
        self.settings_btn.setText("⚙ 설정 · 로그인 필요" if need else "⚙ 설정")
        set_role(self.settings_btn, "warnButton" if need else "")

    def _check_login(self) -> None:
        """켤 때 한 번 조용히 확인해, 로그인이 필요하면 [설정] 버튼에 표시한다."""
        try:
            command = locate_claude(self.settings.claude_path)
        except ClaudeNotFoundError:
            return                              # Claude 없이 글만 보는 PC 에는 경고를 띄우지 않는다
        checker = AuthChecker(command, self)
        checker.finished.connect(lambda s: None if self.expired else self._set_auth(s))
        checker.finished.connect(checker.deleteLater)
        checker.start()

    def _ask_login(self, message: str) -> None:
        if QMessageBox.question(self, "Claude 로그인 필요", f"{message}\n\n[설정 → Claude 로그인] 에서 로그인한 뒤 "
                                "메시지를 다시 보내 주세요. 지금 설정을 열까요?") == QMessageBox.StandardButton.Yes:
            self._settings(ACCOUNT)

    def _run(self, s: ChatSession, display: str, prompt: str, attachments: list) -> None:
        """실행이 시작되면 입력칸을 비운다. 시작하지 못하면 적은 글을 그대로 둔다."""
        if s.busy or self.page.saving:
            return
        if sum(1 for x in self.sessions.values() if x.busy) >= MAX_PARALLEL:
            QMessageBox.information(self, "잠시만요", f"동시에 {MAX_PARALLEL}개까지 실행할 수 있어요. 하나가 끝나면 다시 눌러 주세요.")
            return
        if self.expired:
            self._ask_login("Claude 로그인이 만료되었습니다.")
            return
        try:
            command = locate_claude(self.settings.claude_path)
        except ClaudeNotFoundError as e:
            QMessageBox.critical(self, "Claude Code 를 찾을 수 없음", str(e))
            return

        def start() -> None:
            err = s.start(command, display, prompt, attachments, self.settings.chat_model)
            if err:
                QMessageBox.warning(self, "실행 실패", err)
            elif self.page.pane.session is s:
                self.page.pane.input.clear()

        if self.auth.ok and time.monotonic() - self.auth_at < AUTH_CACHE_SEC:
            start()
            return
        s.set_starting(True)                    # 구독 로그인인지 다시 확인하는 동안 중복 전송을 막는다
        checker = AuthChecker(command, self)

        def checked(status: AuthStatus) -> None:
            self._set_auth(status)
            checker.deleteLater()
            if status.ok:
                start()
            else:
                s.set_starting(False)
                self._ask_login(status.message.splitlines()[0])
        checker.finished.connect(checked)
        checker.start()

    def _send(self, s: ChatSession, message: str, files: list) -> None:
        if not s.folder:
            QMessageBox.warning(self, "작업 폴더 없음", "이 글의 작업 폴더가 없어 고칠 수 없습니다.")
            return
        try:
            ready = [prepare_attachment(f) for f in files]
        except AttachmentError as e:
            QMessageBox.warning(self, "첨부 오류", str(e))
            return
        prompt = build_prompt(message or "첨부 파일을 참고해 주세요.", ready)
        if not any(m.role == "assistant" and not m.meta.get("error") for m in s.conv.messages):
            s.conv.session_id = ""               # 실패한 첫 실행은 이어 받지 않는다
            # 첫 요청에 명령과 작업 폴더를 붙이고, 읽을 지침을 한 장으로 모아 둔다
            post.make_guide(s.folder)
            prompt = fix_command(post.rel(s.folder), prompt)
        self._run(s, message or "(첨부 파일)", prompt, ready)

    # ================================================================ 다시 저장
    def _publish(self) -> None:
        row, folder = self.page.row, self.page.folder
        if QMessageBox.question(self, "다시 저장할까요?", f"'{post.draft_title(folder)}'\n"
                                "고친 글을 드라이브에 올리고 시트를 갱신합니다. 옛 파일은 지우지 않습니다."
                                ) != QMessageBox.StandardButton.Yes:
            return
        self._upload(self.blog, row, folder, False)

    def _saving_state(self, on: bool) -> None:
        self._saving = self.page.saving = on
        self.blogs.setEnabled(not on)
        self.reload_btn.setEnabled(not on)
        if on:
            self._load_id += 1                   # 먼저 보낸 새로고침 응답이 저장 중인 줄을 바꾸지 않게
        self.page.list.setEnabled(not on)
        self.page.kinds.setEnabled(not on)
        self.page.filter.setEnabled(not on)
        self.page.refresh()

    def _upload(self, blog: str, row: SheetRow, folder, force: bool, open_after: bool = True) -> None:
        client = self.client
        self._saving_state(True)

        def work() -> dict:
            must, _hints, final = post.finish(folder)      # 정보형은 이미지도 여기서 다시 만든다
            if must:
                return {"must": must}
            title = post.draft_title(folder)
            score, _changed = post.review_score(folder)
            html, zipped = post.make_zip(folder)
            images = post.images_zip(folder) if row.kind == "정보형" else None
            try:
                out = client.publish(blog, row, title, score, html, zipped, images, force)
            except Conflict as e:
                return {"conflict": str(e)}
            finally:
                for extra in (zipped, images):
                    if extra:
                        extra.unlink(missing_ok=True)
            return {**out, "title": title, "final": final}

        def done(out: dict) -> None:
            self._saving_state(False)
            if "must" in out:
                listing = "\n".join(f"- {m}" for m in out["must"])
                if QMessageBox.question(self, "고칠 것이 남았어요", f"아래를 고쳐야 저장할 수 있습니다.\n\n{listing}\n\n"
                                        "AI 에게 고쳐 달라고 할까요?") == QMessageBox.StandardButton.Yes:
                    self._fix()
                    self._send(self.page.pane.session, "저장하기 전에 아래를 고쳐 줘. 지어내지는 말고, 내가 답해야 하는 건 물어봐 줘.\n"
                               + listing, [])
                return
            if "conflict" in out:
                if QMessageBox.question(self, "다른 곳에서 저장함", f"{out['conflict']}\n\n내가 고친 글로 덮어 저장할까요? "
                                        "(다른 사람이 저장한 글은 '이전 버전' 폴더에 남습니다)") == QMessageBox.StandardButton.Yes:
                    self._upload(blog, row, folder, True, open_after)
                return
            row.title, row.status, row.link = out["title"], out["status"], out["url"]
            row.done_at = time.strftime("%Y-%m-%d")
            row.images = out.get("images") or row.images
            self.library.record(blog, row.id, folder, row.link)
            self.page.edited = False
            self._patch()
            self._say(f"'{row.keyword}' 을 다시 저장했습니다.")
            if open_after:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(out["final"])))   # 바로 복사해 네이버에 붙여 넣을 수 있게

        def failed(error: str) -> None:
            self._saving_state(False)
            QMessageBox.warning(self, "저장하지 못했습니다", f"{error}\n\n고친 글은 이 PC 에 남아 있습니다: {post.rel(folder)}\n"
                                "연결이 끊긴 경우 드라이브에는 올라갔을 수 있으니 새로고침해 확인한 뒤 다시 눌러 주세요.")
        background(work, done, failed)

    # ================================================================ 기타
    def _settings(self, tab: int = ACCOUNT) -> None:
        old = (self.settings.sheet_url, self.settings.sheet_key)
        dialog = SettingsDialog(self.settings, self.blog, self.expired, tab, self)
        dialog.account.changed.connect(lambda s: self._set_auth(s, dialog.account.expired))
        if dialog.exec():
            apply_theme(self.app, self.settings.theme)
            if old != (self.settings.sheet_url, self.settings.sheet_key) and self.client.ready:
                self.reload()
        dialog.deleteLater()

    def closeEvent(self, e) -> None:
        busy = [s for s in self.sessions.values() if s.busy]
        if self._saving:
            QMessageBox.information(self, "저장하는 중", "시트·드라이브에 저장하고 있습니다. 끝난 뒤 닫아 주세요.")
            e.ignore()
            return
        if busy and QMessageBox.question(self, "종료", f"실행 중인 AI 작업 {len(busy)}개를 멈추고 닫을까요?") != QMessageBox.StandardButton.Yes:
            e.ignore()
            return
        for s in busy:
            s.stop()
        e.accept()
