"""Claude Code `--output-format stream-json` 한 줄씩 해석하기.

Qt 에 의존하지 않는 순수 로직이라 단독으로 테스트할 수 있다.
메인 대화와 서브 에이전트(블로그 1~5단계)의 메시지는 parent_tool_use_id 로 구분된다.
서브 에이전트 진행은 두 경로로 들어온다.
- 서브 에이전트 메시지 (parent_tool_use_id 가 붙은 assistant) → 실제 모델, 도구 사용 내용
- system 이벤트 task_started / task_progress / task_notification (최신 버전) → 시작·진행·완료
  최신 버전은 서브 에이전트를 백그라운드로 돌릴 수 있어 tool_result 가 먼저 와도 끝난 게 아니다.
  그래서 task 이벤트가 있는 단계는 task_notification 으로만 완료 처리한다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import PurePath
from urllib.parse import urlparse

SUBAGENT_TOOLS = ("Task", "Agent")  # 버전에 따라 서브 에이전트 도구 이름이 다르다

TOOL_LABELS = {
    "WebSearch": "🔎 웹 검색", "WebFetch": "🌐 자료 읽기", "Read": "📖 파일 읽기",
    "Write": "📝 파일 저장", "Edit": "✏️ 파일 수정", "Glob": "📂 파일 찾기", "Grep": "🔍 내용 찾기",
    "Skill": "🧰 스킬 사용", "Bash": "💻 명령 실행", "PowerShell": "💻 명령 실행", "TodoWrite": "🗒️ 할 일 정리",
}


def describe_tool(name: str, inp: dict) -> str:
    """도구 호출을 사람이 읽을 한 줄로."""
    label = TOOL_LABELS.get(name, f"🔧 {name}")
    detail = ""
    if name == "WebSearch":
        detail = inp.get("query", "")
    elif name == "WebFetch":
        detail = urlparse(inp.get("url", "")).netloc or inp.get("url", "")
    elif name in ("Read", "Write", "Edit"):
        path = inp.get("file_path", "")
        detail = PurePath(path).name if path else ""
    elif name in ("Glob", "Grep"):
        detail = inp.get("pattern", "")
    elif name == "Skill":
        detail = inp.get("skill", "") or inp.get("command", "")
    elif name in ("Bash", "PowerShell"):
        detail = (inp.get("description") or inp.get("command", ""))[:60]
    return f"{label}: {detail}" if detail else label


@dataclass
class StreamEvent:
    kind: str           # init | message_start | text_delta | assistant_text | tool_use |
                        # subagent_start | subagent_model | subagent_tool | subagent_progress |
                        # subagent_done | result
    data: dict = field(default_factory=dict)


class StreamParser:
    def __init__(self) -> None:
        self._subagents: dict[str, str] = {}   # tool_use_id → subagent_type
        self._model_seen: set[str] = set()
        self._tracked_by_task: set[str] = set()   # task 이벤트로 완료를 판단할 tool_use_id
        self._done: set[str] = set()

    def feed(self, line: str) -> list[StreamEvent]:
        line = line.strip()
        if not line:
            return []
        try:
            obj = json.loads(line)
        except ValueError:
            return []
        if not isinstance(obj, dict):
            return []
        handler = getattr(self, f"_on_{obj.get('type')}", None)
        return handler(obj) if handler else []

    # ---- system ---------------------------------------------------
    def _on_system(self, obj: dict) -> list[StreamEvent]:
        sub = obj.get("subtype")
        if sub == "init":
            return [StreamEvent("init", {
                "session_id": obj.get("session_id", ""),
                "model": obj.get("model", ""),
                "api_key_source": obj.get("apiKeySource"),
            })]
        tid = obj.get("tool_use_id") or ""
        if sub == "task_started" and tid:
            self._tracked_by_task.add(tid)
            if tid in self._subagents:
                return []  # tool_use 에서 이미 시작 알림을 보냄
            agent = obj.get("subagent_type") or "general-purpose"
            self._subagents[tid] = agent
            return [StreamEvent("subagent_start", {"tool_id": tid, "agent": agent,
                                                   "description": obj.get("description", ""),
                                                   "requested_model": ""})]
        if sub == "task_progress" and tid in self._subagents:
            usage = obj.get("usage") or {}
            return [StreamEvent("subagent_progress", {
                "tool_id": tid, "agent": self._subagents[tid],
                "tool_uses": usage.get("tool_uses") or 0,
                "last_tool": obj.get("last_tool_name") or "",
                "summary": obj.get("summary") or ""})]
        if sub == "task_notification" and tid in self._subagents:
            return self._done_event(tid, obj.get("status") not in ("completed", "success", None))
        return []

    # ---- 메인 글자 스트리밍 ---------------------------------------
    def _on_stream_event(self, obj: dict) -> list[StreamEvent]:
        if obj.get("parent_tool_use_id"):
            return []  # 서브 에이전트의 글자 단위 출력은 화면에 섞지 않는다
        ev = obj.get("event") or {}
        if ev.get("type") == "message_start":
            return [StreamEvent("message_start")]
        if ev.get("type") == "content_block_delta":
            delta = ev.get("delta") or {}
            if delta.get("type") == "text_delta" and delta.get("text"):
                return [StreamEvent("text_delta", {"text": delta["text"]})]
        return []

    # ---- 완성된 메시지 --------------------------------------------
    def _on_assistant(self, obj: dict) -> list[StreamEvent]:
        msg = obj.get("message") or {}
        parent = obj.get("parent_tool_use_id")
        if parent:
            return self._subagent_message(parent, msg)

        events: list[StreamEvent] = []
        texts = []
        for block in msg.get("content") or []:
            if block.get("type") == "text":
                texts.append(block.get("text", ""))
            elif block.get("type") == "tool_use":
                name = block.get("name", "")
                inp = block.get("input") or {}
                tid = block.get("id", "")
                if name in SUBAGENT_TOOLS:
                    if tid in self._subagents:
                        continue
                    agent = inp.get("subagent_type", "general-purpose")
                    self._subagents[tid] = agent
                    events.append(StreamEvent("subagent_start", {
                        "tool_id": tid, "agent": agent,
                        "description": inp.get("description", ""),
                        "requested_model": inp.get("model", "")}))
                else:
                    events.append(StreamEvent("tool_use", {
                        "name": name, "input": inp, "text": describe_tool(name, inp)}))
        if texts:
            events.append(StreamEvent("assistant_text", {"text": "".join(texts)}))
        return events

    def _subagent_message(self, parent: str, msg: dict) -> list[StreamEvent]:
        events: list[StreamEvent] = []
        agent = self._subagents.get(parent, "")
        if not agent:
            return events
        model = msg.get("model")
        if model and model != "<synthetic>" and parent not in self._model_seen:
            self._model_seen.add(parent)
            events.append(StreamEvent("subagent_model", {"tool_id": parent, "agent": agent, "model": model}))
        for block in msg.get("content") or []:
            if block.get("type") == "tool_use":
                name, inp = block.get("name", ""), block.get("input") or {}
                events.append(StreamEvent("subagent_tool", {
                    "tool_id": parent, "agent": agent, "name": name, "input": inp,
                    "text": describe_tool(name, inp)}))
        return events

    def _on_user(self, obj: dict) -> list[StreamEvent]:
        msg = obj.get("message") or {}
        content = msg.get("content")
        if not isinstance(content, list):
            return []
        events = []
        for block in content:
            tid = block.get("tool_use_id") if isinstance(block, dict) else None
            if block.get("type") == "tool_result" and tid in self._subagents and tid not in self._tracked_by_task:
                events += self._done_event(tid, bool(block.get("is_error")))
        return events

    def _done_event(self, tid: str, is_error: bool) -> list[StreamEvent]:
        if tid in self._done:
            return []
        self._done.add(tid)
        return [StreamEvent("subagent_done", {"tool_id": tid, "agent": self._subagents[tid], "is_error": is_error})]

    def _on_result(self, obj: dict) -> list[StreamEvent]:
        return [StreamEvent("result", {
            "text": obj.get("result") or "",
            "is_error": bool(obj.get("is_error")) or obj.get("subtype") not in (None, "success"),
            "session_id": obj.get("session_id", ""),
            "duration_ms": obj.get("duration_ms", 0),
        })]
