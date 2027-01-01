"""Parse Claude Code transcripts (session JSONL) and `claude -p --output-format stream-json` output
into a flat, deduplicated list of events.

Why deduplication matters: Claude Code writes one record per content block, and every record of one
API request repeats that request's full `usage`. Summing raw records counts a request 2-10 times.
We keep one usage per request (key: `requestId`, else `message.id`), taking the largest output count
seen, because early streaming records can carry placeholder values.

In stream-json output EVERY assistant record carries a placeholder output count. The final usage only
arrives in `message_delta` stream events, so run `claude -p` with `--include-partial-messages`.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

USAGE_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")


def empty_usage() -> dict:
    return {k: 0 for k in USAGE_KEYS}


def add_usage(a: dict, b: dict) -> dict:
    for k in USAGE_KEYS:
        a[k] = a.get(k, 0) + int(b.get(k) or 0)
    return a


def marginal(u: dict) -> int:
    """Tokens a request added: new input, cache writes and output. Cache reads re-read context
    already paid for, so they are reported apart (they still cost money, at a discount)."""
    return int(u.get("input_tokens", 0)) + int(u.get("cache_creation_input_tokens", 0)) + int(u.get("output_tokens", 0))


def total(u: dict) -> int:
    return sum(int(u.get(k, 0)) for k in USAGE_KEYS)


@dataclass
class Event:
    """One ordered step of a session.

    kind: 'request' (one model call: text, tool calls, usage), 'tool_result', 'user' (a human
    message), 'skill_load' (a skill was invoked), 'result' (final stream-json result).
    """
    kind: str
    seq: int
    text: str = ""
    usage: dict = field(default_factory=empty_usage)
    tools: list = field(default_factory=list)  # [{"id", "name", "input"}]
    parts: list = field(default_factory=list)  # [("text", str) | ("tool", tool)] in written order
    tool_use_id: str = ""
    is_error: bool = False
    result_chars: int = 0
    subagent_tokens: int = 0
    skill: str = ""
    sidechain: bool = False
    meta: dict = field(default_factory=dict)


def _note_thinking(ev: Event, usage: dict) -> None:
    tokens = (usage.get("output_tokens_details") or {}).get("thinking_tokens")
    if tokens is not None:
        ev.meta["thinking_tokens"] = int(tokens)


def _skill_name(raw) -> str:
    if not raw:
        return ""
    return str(raw).rsplit(":", 1)[-1].strip().lstrip("/")


def _blocks(message) -> list:
    content = (message or {}).get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in (content or []) if isinstance(b, dict)]


def read_jsonl(path: Path) -> Iterator[dict]:
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict):
                yield rec


def parse(records: Iterable[dict], include_sidechains: bool = False) -> list[Event]:
    """Turn transcript or stream-json records into ordered, deduplicated events."""
    events: list[Event] = []
    by_request: dict[str, Event] = {}
    seen_tool_ids: set[str] = set()
    by_message: dict[str, Event] = {}
    open_message = ""  # id of the main-loop message now streaming

    for rec in records:
        rtype = rec.get("type")
        side = bool(rec.get("isSidechain") or rec.get("parent_tool_use_id"))
        if side and not include_sidechains:
            continue

        if rtype == "stream_event":
            inner = rec.get("event") or {}
            if inner.get("type") == "message_start":
                open_message = (inner.get("message") or {}).get("id", "")
            elif inner.get("type") == "message_delta":
                ev, final = by_message.get(open_message), inner.get("usage") or {}
                if ev is not None:
                    ev.usage = {k: int(final[k] if final.get(k) is not None else ev.usage.get(k, 0))
                                for k in USAGE_KEYS}
                    _note_thinking(ev, final)
            continue

        if rtype == "assistant":
            msg = rec.get("message") or {}
            key = rec.get("requestId") or msg.get("id") or f"anon-{len(events)}"
            ev = by_request.get(key)
            if ev is None:
                ev = Event(kind="request", seq=len(events), sidechain=side,
                           meta={"model": msg.get("model", ""), "request": key})
                by_request[key] = ev
                events.append(ev)
            by_message[msg.get("id", "")] = ev
            usage = msg.get("usage") or {}
            # Keep the most complete usage seen for this request (streaming placeholders are smaller).
            if int(usage.get("output_tokens") or 0) >= int(ev.usage.get("output_tokens") or 0):
                ev.usage = {k: int(usage.get(k) or 0) for k in USAGE_KEYS}
                _note_thinking(ev, usage)
            for b in _blocks(msg):
                bt = b.get("type")
                if bt == "text":
                    ev.text += b.get("text", "") + "\n"
                    ev.parts.append(("text", b.get("text", "")))
                elif bt == "thinking":
                    ev.meta.setdefault("thinking", "")
                    ev.meta["thinking"] += b.get("thinking", "")
                elif bt == "tool_use":
                    tid = b.get("id", "")
                    if tid and tid in seen_tool_ids:
                        continue
                    seen_tool_ids.add(tid)
                    tool = {"id": tid, "name": b.get("name", ""), "input": b.get("input") or {}}
                    ev.tools.append(tool)
                    ev.parts.append(("tool", tool))
                    if tool["name"] == "Skill":
                        inp = tool["input"]
                        name = _skill_name(inp.get("skill") or inp.get("command") or inp.get("name"))
                        if name:
                            events.append(Event(kind="skill_load", seq=len(events), skill=name,
                                                sidechain=side, meta={"via": "tool"}))

        elif rtype == "user":
            msg = rec.get("message") or {}
            tur = rec.get("toolUseResult")
            for b in _blocks(msg):
                bt = b.get("type")
                if bt == "tool_result":
                    content = b.get("content")
                    chars = len(content) if isinstance(content, str) else len(json.dumps(content or ""))
                    sub = 0
                    if isinstance(tur, dict) and isinstance(tur.get("totalTokens"), int):
                        sub = tur["totalTokens"]
                    events.append(Event(kind="tool_result", seq=len(events), tool_use_id=b.get("tool_use_id", ""),
                                        is_error=bool(b.get("is_error")), result_chars=chars,
                                        subagent_tokens=sub, sidechain=side))
                elif bt == "text":
                    text = b.get("text", "")
                    if "<command-name>" in text:
                        start = text.find("<command-name>") + len("<command-name>")
                        name = _skill_name(text[start:text.find("</command-name>", start)])
                        if name:
                            events.append(Event(kind="skill_load", seq=len(events), skill=name,
                                                sidechain=side, meta={"via": "slash"}))
                        continue
                    if rec.get("isMeta"):
                        continue
                    events.append(Event(kind="user", seq=len(events), text=text, sidechain=side))

        elif rtype == "result":
            events.append(Event(kind="result", seq=len(events), is_error=bool(rec.get("is_error")),
                                text=str(rec.get("result") or ""),
                                meta={"total_cost_usd": rec.get("total_cost_usd"),
                                      "num_turns": rec.get("num_turns"),
                                      "duration_ms": rec.get("duration_ms"),
                                      "usage": rec.get("usage") or {}}))

    return events


def parse_file(path, include_sidechains: bool = False) -> list[Event]:
    return parse(read_jsonl(Path(path)), include_sidechains=include_sidechains)


def session_usage(events: list[Event]) -> dict:
    u = empty_usage()
    for ev in events:
        if ev.kind == "request":
            add_usage(u, ev.usage)
    return u


def final_text(events: list[Event]) -> str:
    for ev in reversed(events):
        if ev.kind == "result" and ev.text:
            return ev.text
    for ev in reversed(events):
        if ev.kind == "request" and ev.text.strip():
            return ev.text
    return ""
