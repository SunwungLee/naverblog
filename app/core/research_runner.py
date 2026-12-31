"""조사 모드 실행기: 대기열의 주제를 하나씩(최대 2개 동시) Claude 로 조사하고, 검사를 통과한 결과만 엑셀에 저장한다.

- 주제 1개 = Claude 실행 1회 (/research). 하나가 실패해도 나머지는 계속한다.
- 실패하면 1회 다시 시도하고, 그래도 안 되면 '실패' + 조사 폴더 error-log.md.
- 엑셀이 열려 있어 저장을 못 하면 '저장 실패' — 다시 조사하지 않고 저장만 다시 시도할 수 있다.
- 앱 전체 동시 실행 한도는 메인 창이 slots_free() 로 알려 준다. (글쓰기 모드와 나눠 쓴다)
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Callable

from PyQt6.QtCore import QObject, pyqtSignal

from .blogs import research_command, topics_command
from .claude_runner import ClaudeRunner, RunRequest, RunResult
from .cli_locator import ClaudeCommand
from .paths import SUGGEST_DIR
from .research_queue import (MAX_ATTEMPTS, Q_DONE, Q_FAIL, Q_RUN, Q_SAVE_FAIL, Q_WAIT, QueueItem,
                             QueueStore)
from .research_result import (RESEARCH_FILE, SUMMARY_FILE, load_summary, new_research_id, rel,
                              research_folder, summary_to_record, write_error_log)
from .research_store import ResearchStore, StoreError, StoreLockedError

MAX_RESEARCH_PARALLEL = 2

Prepare = Callable[[Callable[[ClaudeCommand], None], Callable[[str], None]], None]


class ResearchController(QObject):
    changed = pyqtSignal()               # 대기열 목록·상태가 바뀜
    item_updated = pyqtSignal(str)       # 항목 하나의 '지금 하는 일'이 바뀜 (item id)
    saved = pyqtSignal(str)              # 블로그 이름 — 엑셀에 조사 결과가 저장됨
    message = pyqtSignal(str)            # 상태 표시줄·기록용 한 줄
    attention = pyqtSignal(str, str)     # 제목, 내용 — 사용자가 알아야 할 문제 (엑셀 열림·인증 실패)
    all_done = pyqtSignal(str)           # 대기열을 다 처리함 (요약)

    def __init__(self, prepare: Prepare, slots_free: Callable[[], bool],
                 store_provider: Callable[[str], ResearchStore], model_provider: Callable[[], str],
                 parent: QObject | None = None):
        """store_provider(위치): 위치가 빈 값이면 지금 고른 저장소, 아니면 그 위치의 저장소."""
        super().__init__(parent)
        self._prepare = prepare
        self._slots_free = slots_free
        self._store = store_provider
        self._model = model_provider
        self._queue_store = QueueStore()
        self.items: list[QueueItem] = self._queue_store.load()
        self.active = False
        self.parallel = 1
        self._runners: dict[str, ClaudeRunner] = {}
        self._starting: dict[str, int] = {}     # 인증 확인을 기다리는 항목 → 실행 토큰
        self._token = 0                         # 중지 뒤에 늦게 도착한 인증 결과로 실행되지 않게
        self._stopping: set[str] = set()
        self._suggest_runner: ClaudeRunner | None = None
        self._suggest_token = 0
        self._suggest_pending = False
        self._suggest_done: Callable[[list[dict], str], None] = lambda _t, _e: None

    # ---- 상태 -----------------------------------------------------
    def running_count(self) -> int:
        return len(self._runners) + len(self._starting) + (1 if self._suggest_runner or self._suggest_pending else 0)

    def counts(self) -> dict[str, int]:
        out = {s: 0 for s in (Q_WAIT, Q_RUN, Q_DONE, Q_FAIL, Q_SAVE_FAIL)}
        for it in self.items:
            out[it.state] = out.get(it.state, 0) + 1
        return out

    def get(self, item_id: str) -> QueueItem | None:
        return next((i for i in self.items if i.id == item_id), None)

    def queued_topics(self, blog: str) -> list[str]:
        return [i.topic for i in self.items if i.blog == blog and i.state in (Q_WAIT, Q_RUN, Q_SAVE_FAIL)]

    def set_parallel(self, n: int) -> None:
        self.parallel = max(1, min(MAX_RESEARCH_PARALLEL, int(n)))
        self.pump()

    # ---- 대기열 조작 ------------------------------------------------
    def add(self, blog: str, topic: str, kind: str = "", memo: str = "", replace_id: str = "",
            store: str = "") -> QueueItem:
        rid = new_research_id()
        while self.get(rid):
            rid = new_research_id()
        item = QueueItem(id=rid, blog=blog, topic=topic.strip(), kind=kind, memo=memo,
                         record_id=replace_id or rid, store=store or self._store("").location,
                         folder=rel(research_folder(blog, rid)))
        self.items.append(item)
        self._persist()
        return item

    def start(self) -> None:
        self.active = True
        self.message.emit("조사를 시작합니다.")
        self.pump()
        self.changed.emit()

    def pause(self) -> None:
        """새 주제를 더 시작하지 않는다. 실행 중인 것은 끝까지 한다."""
        self.active = False
        self.changed.emit()

    def stop(self) -> None:
        """실행 중인 조사도 멈추고 '대기'로 돌린다. 인증을 기다리던 항목도 취소한다."""
        self.active = False
        for item_id in list(self._starting):
            it = self.get(item_id)
            if it:
                it.state, it.activity = Q_WAIT, ""
                it.attempts = max(0, it.attempts - 1)
        self._starting.clear()
        for item_id, runner in list(self._runners.items()):
            self._stopping.add(item_id)
            runner.stop()
        if self._suggest_runner:
            self._suggest_runner.stop()
        elif self._suggest_pending:  # 인증을 기다리던 추천 취소
            self._suggest_pending = False
            self._suggest_token += 1
            self._suggest_done([], "중지했습니다.")
        self._persist()
        self.changed.emit()

    def retry_failed(self) -> None:
        for it in self.items:
            if it.state == Q_FAIL:
                it.state, it.attempts, it.error, it.activity = Q_WAIT, 0, "", ""
            elif it.state == Q_SAVE_FAIL:
                self._save_from_files(it)
        self._persist()
        self.changed.emit()

    def clear_done(self) -> None:
        self.items = [i for i in self.items if i.state != Q_DONE]
        self._persist()
        self.changed.emit()

    def remove(self, item_ids: list[str]) -> int:
        busy = set(self._runners) | set(self._starting)
        before = len(self.items)
        self.items = [i for i in self.items if i.id not in item_ids or i.id in busy]
        self._persist()
        self.changed.emit()
        return before - len(self.items)

    # ---- 실행 -----------------------------------------------------
    def pump(self) -> None:
        if not self.active:
            return
        # active 도 확인: 준비가 바로 실패하면(_launch_failed) 같은 항목을 끝없이 다시 시작하지 않게
        while self.active and len(self._runners) + len(self._starting) < self.parallel and self._slots_free():
            nxt = next((i for i in self.items if i.state == Q_WAIT and i.id not in self._starting), None)
            if not nxt:
                break
            self._launch(nxt)
        if self.active and not self._runners and not self._starting \
                and not any(i.state == Q_WAIT for i in self.items):
            self.active = False
            c = self.counts()
            summary = f"조사 대기열을 모두 처리했습니다 — 완료 {c[Q_DONE]} · 실패 {c[Q_FAIL]} · 저장 실패 {c[Q_SAVE_FAIL]}"
            self.message.emit(summary)
            self.all_done.emit(summary)
        self.changed.emit()

    def _launch(self, item: QueueItem) -> None:
        item.state, item.error, item.activity = Q_RUN, "", "준비 중 (구독 인증 확인)"
        item.attempts += 1
        folder = research_folder(item.blog, item.id)
        for name in (SUMMARY_FILE, RESEARCH_FILE):  # 이전 시도의 결과로 잘못 통과하지 않게
            (folder / name).unlink(missing_ok=True)
        self._token += 1
        token = self._token
        self._starting[item.id] = token
        self._persist()
        self._prepare(lambda cmd, it=item, t=token: self._run(it, cmd, t),
                      lambda msg, it=item, t=token: self._launch_failed(it, msg, t))

    def _launch_failed(self, item: QueueItem, msg: str, token: int) -> None:
        if self._starting.get(item.id) != token:  # 이미 중지·취소됨
            return
        del self._starting[item.id]
        item.state, item.activity = Q_WAIT, ""
        item.attempts = max(0, item.attempts - 1)
        self.active = False
        self._persist()
        if msg:  # 빈 문구면 메인 창이 이미 안내했다 (Claude Code 없음 등)
            self.attention.emit("조사를 시작하지 못했습니다", msg)
        self.changed.emit()

    def _run(self, item: QueueItem, command: ClaudeCommand, token: int) -> None:
        if self._starting.get(item.id) != token:  # 중지된 뒤 늦게 온 인증 결과
            return
        del self._starting[item.id]
        if item not in self.items or item.state != Q_RUN:
            self.pump()
            return
        runner = ClaudeRunner(self)
        runner.activity.connect(lambda t, it=item: self._set_activity(it, t))
        runner.subagent_started.connect(lambda a, _d, it=item: self._set_activity(it, f"{a} 단계 시작"))
        runner.subagent_activity.connect(lambda a, t, it=item: self._set_activity(it, f"{a} · {t}"))
        runner.subagent_progress.connect(lambda a, n, s, it=item: self._set_activity(it, f"{a} · 작업 {n}회" + (f" · {s}" if s else "")))
        runner.finished.connect(lambda r, it=item, rn=runner: self._on_finished(it, rn, r))
        prompt = research_command(item.topic, item.blog, item.kind, item.folder, item.id, item.memo)
        self._runners[item.id] = runner
        try:
            runner.start(command, RunRequest(prompt=prompt, model=self._model()))
        except RuntimeError as e:
            self._runners.pop(item.id, None)
            runner.deleteLater()
            self._fail(item, [str(e)])
            self.pump()
            return
        self._set_activity(item, "조사 중…")
        self.message.emit(f"조사 시작: {item.topic}")

    def _set_activity(self, item: QueueItem, text: str) -> None:
        item.activity = text
        self.item_updated.emit(item.id)

    def _on_finished(self, item: QueueItem, runner: ClaudeRunner, result: RunResult) -> None:
        self._runners.pop(item.id, None)
        runner.deleteLater()
        if item.id in self._stopping or result.stopped:
            self._stopping.discard(item.id)
            item.state, item.activity = Q_WAIT, "중지됨 — 다시 시작하면 처음부터 조사합니다"
            item.attempts = max(0, item.attempts - 1)
        elif result.is_error:
            self._retry_or_fail(item, [result.error or "Claude 가 오류로 끝났습니다."])
        else:
            self._save_from_files(item)
        self._persist()
        self.pump()

    def _retry_or_fail(self, item: QueueItem, problems: list[str]) -> None:
        folder = research_folder(item.blog, item.id)
        write_error_log(folder, item.topic, [f"시도 {item.attempts}회 실패"] + problems)
        if item.attempts < MAX_ATTEMPTS:
            item.state, item.activity = Q_WAIT, ""
            item.error = "다시 시도 예정: " + problems[0]
            self.message.emit(f"조사 결과 검사 실패 → 다시 시도: {item.topic}")
        else:
            self._fail(item, problems)

    def _fail(self, item: QueueItem, problems: list[str]) -> None:
        item.state, item.activity = Q_FAIL, ""
        item.error = " / ".join(problems[:3])
        item.finished_at = datetime.now().isoformat(timespec="seconds")
        self.message.emit(f"조사 실패: {item.topic}")

    def _save_from_files(self, item: QueueItem) -> None:
        folder = research_folder(item.blog, item.id)
        data, problems = load_summary(folder)
        if problems or data is None:
            if item.state == Q_SAVE_FAIL:  # 파일이 사라졌거나 바뀜 → 처음부터
                item.state, item.attempts, item.error = Q_WAIT, 0, ""
                return
            self._retry_or_fail(item, problems or ["조사 결과를 읽지 못했습니다."])
            return
        rec = summary_to_record(data, item.record_id or item.id, item.topic, folder, item.memo)
        try:
            self._store(item.store).save_research(item.blog, rec)
        except StoreLockedError as e:
            item.state, item.activity, item.error = Q_SAVE_FAIL, "", str(e).splitlines()[0]
            self.attention.emit("엑셀에 저장하지 못했습니다", f"{e}\n\n엑셀을 닫은 뒤 [실패한 것 다시] 를 누르면 "
                                                          "다시 조사하지 않고 저장만 합니다.")
            return
        except StoreError as e:
            item.state, item.activity, item.error = Q_SAVE_FAIL, "", str(e).splitlines()[0]
            self.attention.emit("엑셀에 저장하지 못했습니다", str(e))
            return
        item.state, item.activity, item.error = Q_DONE, "", ""
        item.finished_at = datetime.now().isoformat(timespec="seconds")
        self.message.emit(f"조사 완료·저장: {item.topic}")
        self.saved.emit(item.blog)

    def _persist(self) -> None:
        try:
            self._queue_store.save(self.items)
        except OSError as e:
            self.message.emit(f"대기열 저장 실패: {e}")

    # ---- 소재 추천 ------------------------------------------------
    def suggest(self, blog: str, count: int, existing: list[str],
                done: Callable[[list[dict], str], None]) -> str:
        """소재 추천을 받아 done(후보 목록, 오류) 로 돌려준다. 시작하지 못하면 이유를 돌려준다."""
        if self._suggest_runner or self._suggest_pending:
            return "이미 추천을 받는 중입니다."
        if not self._slots_free():  # 앱 전체 동시 실행 한도를 함께 지킨다
            return "동시 실행 한도에 닿았습니다. 실행 중인 작업이 끝나면 다시 시도하세요."
        SUGGEST_DIR.mkdir(parents=True, exist_ok=True)
        out = SUGGEST_DIR / f"{datetime.now():%y%m%d-%H%M%S}.json"
        prompt = topics_command(blog, count, rel(out), existing)
        self._suggest_token += 1
        token = self._suggest_token
        self._suggest_pending = True
        self._suggest_done = done
        self.changed.emit()

        def fail(msg: str) -> None:
            if token != self._suggest_token or not self._suggest_pending:
                return
            self._suggest_pending = False
            self.changed.emit()
            done([], msg or "Claude Code 를 실행할 수 없습니다.")

        def run(command: ClaudeCommand) -> None:
            if token != self._suggest_token or not self._suggest_pending:  # 중지된 뒤 늦게 온 인증 결과
                return
            self._suggest_pending = False
            runner = ClaudeRunner(self)
            runner.finished.connect(lambda r: finished(runner, r))
            self._suggest_runner = runner
            try:
                runner.start(command, RunRequest(prompt=prompt, model=self._model()))
            except RuntimeError as e:
                self._suggest_runner = None
                runner.deleteLater()
                fail(str(e))
                return
            self.message.emit("소재 추천을 받는 중…")
            self.changed.emit()

        def finished(runner: ClaudeRunner, result: RunResult) -> None:
            self._suggest_runner = None
            runner.deleteLater()
            self.changed.emit()
            self.pump()
            if result.stopped:
                done([], "중지했습니다.")
                return
            try:
                data = json.loads(out.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError) as e:
                done([], result.error or f"추천 결과 파일을 읽지 못했습니다: {e}")
                return
            topics = data.get("topics", []) if isinstance(data, dict) else data
            done([t for t in topics if isinstance(t, dict) and str(t.get("topic", "")).strip()], "")

        self._prepare(run, fail)
        return ""
