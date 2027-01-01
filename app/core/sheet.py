"""구글 시트 '네이버블로그 관리' 연결.

시트에 붙인 앱스 스크립트(tools/sheet-tools.gs)의 웹 앱에 JSON 을 보낸다. AI 를 거치지 않아 토큰이 들지 않는다.
네트워크 호출은 화면을 멈추므로 background() 로 실행한다.
"""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal

URL_PREFIX = "https://script.google.com/"
TIMEOUT = 60

WAIT, PICKED, WRITING, READY, DONE, HOLD = "대기", "쓰기", "작성 중", "발행 대기", "발행 완료", "보류"
KEYWORD = "글감 (검색어)"
KINDS = ("정보형", "리뷰형", "체험형")
ADDABLE = ("리뷰형", "체험형")   # 앱에서 글감을 추가할 수 있는 형식


class SheetError(Exception):
    pass


class Conflict(SheetError):
    """그 사이 다른 곳에서 같은 글을 저장했다."""


@dataclass
class SheetRow:
    keyword: str = ""       # 글감(검색어). 한 탭 안에서 겹치지 않는다
    status: str = WAIT
    kind: str = ""
    memo: str = ""
    title: str = ""
    link: str = ""          # 완성본 (글 파일)
    images: str = ""        # 이미지 묶음 (정보형)
    score: str = ""
    done_at: str = ""

    @property
    def id(self) -> str:
        return f"{self.kind}|{self.keyword}"

    @classmethod
    def from_sheet(cls, d: dict) -> "SheetRow":
        get = lambda name: str(d.get(name) or "").strip()
        return cls(keyword=get(KEYWORD), status=get("상태"), kind=get("형식"), memo=str(d.get("내 메모") or ""),
                   title=get("글 제목"), link=get("글 파일"), images=get("글 이미지"), score=get("검토 점수"),
                   done_at=get("완성일"))


@dataclass
class SheetData:
    rows: list[SheetRow]
    forms: dict[str, str]       # 형식 → 메모 양식
    url: str = ""               # 시트 주소 (저장소에는 적지 않고 스크립트가 알려 준다)


class SheetClient:
    def __init__(self, url: str, key: str):
        self.url, self.key = url.strip(), key.strip()

    @property
    def ready(self) -> bool:
        return bool(self.url and self.key)

    def call(self, action: str, **data) -> dict:
        if not self.ready:
            raise SheetError("구글 시트가 아직 연결되지 않았습니다. [설정 → 구글 시트] 에서 연결해 주세요.")
        if not self.url.startswith(URL_PREFIX) or not self.url.endswith("/exec"):
            raise SheetError(f"웹 앱 주소가 올바르지 않습니다. {URL_PREFIX}…/exec 모양이어야 합니다.")
        body = json.dumps({"key": self.key, "action": action, **data}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.url, data=body, headers={"Content-Type": "application/json; charset=utf-8"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
                raw = res.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raise SheetError(f"구글이 요청을 거절했습니다 ({e.code}). 웹 앱 배포의 액세스 권한이 '모든 사용자' 인지 확인하세요.") from e
        except OSError as e:
            raise SheetError(f"구글 시트에 연결하지 못했습니다: {e}") from e
        try:
            out = json.loads(raw)
        except ValueError as e:
            raise SheetError("구글이 예상과 다른 화면을 돌려줬습니다. 웹 앱을 '나' 로 실행, '모든 사용자' 액세스로 배포했는지, "
                             "스크립트를 고친 뒤 새 버전으로 배포했는지 확인하세요.") from e
        if not out.get("ok"):
            message = out.get("error") or "시트 스크립트 오류"
            raise (Conflict if message.startswith("다른 곳에서 먼저 저장") else SheetError)(message)
        return out

    def list(self, blog: str) -> SheetData:
        out = self.call("list", blog=blog)
        return SheetData([SheetRow.from_sheet(r) for r in out.get("rows", [])], out.get("forms", {}), out.get("url", ""))

    def add(self, blog: str, row: SheetRow) -> None:
        """새 글감을 '쓰기' 로 넣는다."""
        self.call("add", blog=blog, values={"형식": row.kind, KEYWORD: row.keyword, "내 메모": row.memo})

    def file(self, blog: str, row: SheetRow, which: str) -> tuple[str, bytes]:
        """which: html · images · work. (파일 이름, 내용)"""
        out = self.call("file", blog=blog, kind=row.kind, was=row.keyword, which=which)
        name = Path(str(out.get("name", "")).replace("\\", "/")).name
        return name or which, base64.b64decode(out.get("base64", ""))

    def publish(self, blog: str, row: SheetRow, title: str, score: int | None, html: Path, zipped: Path,
                images: Path | None = None, force: bool = False) -> dict:
        pack = lambda p: {"name": p.name, "base64": base64.b64encode(p.read_bytes()).decode("ascii")}
        extra = {"images": {**pack(images), "name": f"{title} 이미지.zip"}} if images else {}
        return self.call("publish", blog=blog, kind=row.kind, was=row.keyword, title=title, score=score,
                         base=row.link, force=force, html=pack(html), zip=pack(zipped), **extra)

    def rewrite(self, blog: str, row: SheetRow) -> None:
        """상태를 '쓰기' 로 돌려 클라우드가 다시 쓰게 한다."""
        self.call("rewrite", blog=blog, kind=row.kind, was=row.keyword)

    def done(self, blog: str, row: SheetRow) -> None:
        self.call("done", blog=blog, kind=row.kind, was=row.keyword)


# ---- 화면을 멈추지 않는 실행 -------------------------------------
class _Signals(QObject):
    done = pyqtSignal(object)
    failed = pyqtSignal(str)


class _Task(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn, self.signals = fn, _Signals()
        self.setAutoDelete(False)   # 신호를 받을 때까지 _running 이 붙잡고 있는다

    def run(self) -> None:
        try:
            result = self.fn()
        except Exception as e:  # noqa: BLE001 — 어떤 오류든 화면에 알려야 한다
            self.signals.failed.emit(str(e) or type(e).__name__)
        else:
            self.signals.done.emit(result)


_running: set[_Task] = set()


def background(fn, done, failed) -> None:
    """fn 을 다른 스레드에서 실행하고, 결과는 화면 스레드의 done(결과) 또는 failed(문구) 로 준다."""
    task = _Task(fn)
    _running.add(task)

    def finish(callback, value) -> None:
        _running.discard(task)
        callback(value)
    task.signals.done.connect(lambda v: finish(done, v))
    task.signals.failed.connect(lambda v: finish(failed, v))
    QThreadPool.globalInstance().start(task)
