"""Attribute a session's tokens, tool calls and outcomes to the items of one skill.

Attribution rule, per model request:
- its *input side* is charged to the items whose tool results it carries, in proportion to result
  size, or to the item active before it when there are none; right after the skill loads, that is
  `_load` (the SKILL.md body entering context);
- its *output* is split between the steps written in it, in proportion to the characters (text and
  tool inputs) under each `▶ Sk` marker; text before the first marker belongs to the item carried
  over. Thinking tokens go to the step that the first visible content belongs to. The split is an
  estimate; the sum over items always equals the request's exact usage;
- cache reads are reported per item but kept apart from `marginal` tokens;
- tool results, errors and subagent tokens go to the item whose call produced them;
- a Read of a reference file counts as a read of that reference item.
"""
from __future__ import annotations

import json
import re
from collections import Counter

from .transcript import Event, add_usage, empty_usage

MARKER_RE = re.compile(r"▶\s*(S\d+|done)\b")
CORRECTION_RE = re.compile(
    r"^\s*(no\b|nope|wrong|that'?s not|that is not|undo|revert|stop\b|don'?t\b|you (forgot|missed|broke))",
    re.I)
PRE, LOAD, CONTEXT = "_pre", "_load", "_context"


def _bucket() -> dict:
    return {"usage": empty_usage(), "marginal": 0, "requests": 0, "tool_calls": 0, "tool_errors": 0,
            "subagent_tokens": 0, "result_chars": 0, "visits": 0, "reads": 0, "loops": 0}


def _segments(events: list[Event], skill: str) -> list[tuple[int, int]]:
    loads = [i for i, e in enumerate(events) if e.kind == "skill_load" and e.skill == skill]
    out = []
    for n, start in enumerate(loads):
        hard_end = loads[n + 1] if n + 1 < len(loads) else len(events)
        end, marked = hard_end, False
        for j in range(start + 1, hard_end):
            e = events[j]
            if e.kind == "request":
                found = MARKER_RE.findall(e.text)
                if found:
                    marked = True
                if "done" in found:
                    end = j + 1
                    break
            elif not marked and (e.kind == "user" or (e.kind == "skill_load" and e.skill != skill)):
                # Unmarked skill: assume it ends with its turn, or when the next skill takes over.
                # (A marked skill keeps going; nested skills then count toward its current step.)
                end = j
                break
        out.append((start, end))
    return out


def split_tokens(n: int, weights: dict[str, int]) -> dict[str, int]:
    """Split n tokens in proportion to weights; the parts always add up to n."""
    total = sum(weights.values())
    if total <= 0:
        return {}
    exact = {k: n * w / total for k, w in weights.items()}
    out = {k: int(v) for k, v in exact.items()}
    for k in sorted(exact, key=lambda k: out[k] - exact[k])[: n - sum(out.values())]:
        out[k] += 1
    return out


def split_request(e: Event, current: str) -> tuple[list[tuple], list[str], str]:
    """Cut one request at its markers: ([(item, kind, payload)], markers, item active at the end)."""
    pieces, markers = [], []
    for kind, payload in e.parts or [("text", e.text)] + [("tool", t) for t in e.tools]:
        if kind == "tool":
            pieces.append((current, "tool", payload))
            continue
        pos = 0
        for m in MARKER_RE.finditer(payload):
            if payload[pos:m.start()].strip():
                pieces.append((current, "text", payload[pos:m.start()]))
            markers.append(m.group(1))
            if m.group(1) != "done":
                current = m.group(1)
            pos = m.start()
        if payload[pos:].strip():
            pieces.append((current, "text", payload[pos:]))
    return pieces, markers, current


def _ref_item(path: str, refs: dict[str, str], skill: str) -> str | None:
    p = (path or "").replace("\\", "/")
    for rel, iid in refs.items():
        if p.endswith(f"{skill}/{rel}") or (p.endswith("/" + rel) and f"/{skill}/" in p):
            return iid
    return None


def segment(events: list[Event], skill: str, items: list[dict] | None = None,
            session: str = "", source: str = "live") -> list[dict]:
    """One record per invocation of `skill` in the session."""
    items = items or []
    step_ids = [it["id"] for it in items if it.get("kind") == "step"]
    refs = {it["path"]: it["id"] for it in items if it.get("kind") == "reference" and it.get("path")}
    records = []

    for start, end in _segments(events, skill):
        buckets: dict[str, dict] = {}
        tool_owner: dict[str, str] = {}
        calls_seen: dict[str, Counter] = {}
        order: list[str] = []
        # With an explicit `/skill` prompt the first request also carries the whole initial context
        # (system prompt, tools): charge it to _context, not to the skill's load cost.
        current = PRE
        prev_item = CONTEXT if events[start].meta.get("via") == "explicit" else LOAD
        user_msgs, corrections, interrupted = 0, 0, False
        terminated = False
        texts: dict[str, list] = {}
        pending: dict[str, int] = {}  # item -> characters of tool results the next request will carry

        def b(iid: str) -> dict:
            return buckets.setdefault(iid, _bucket())

        for e in events[start + 1:end]:
            if e.kind == "request":
                for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
                    for iid, n in split_tokens(e.usage.get(k, 0), pending or {prev_item: 1}).items():
                        b(iid)["usage"][k] += n
                        if k != "cache_read_input_tokens":
                            b(iid)["marginal"] += n
                pending = {}
                pieces, found, current = split_request(e, current)
                for m in found:
                    if m == "done":
                        terminated = True
                    elif not order or order[-1] != m:
                        order.append(m)
                        b(m)["visits"] += 1
                weights: dict[str, int] = {}
                for iid, kind, payload in pieces:
                    size = len(payload) if kind == "text" else len(payload["name"]) + len(json.dumps(payload["input"]))
                    weights[iid] = weights.get(iid, 0) + size
                output = e.usage.get("output_tokens", 0)
                thinking = min(e.meta.get("thinking_tokens", 0), output)
                out_split = split_tokens(output - thinking, weights or {current: 1})
                first = pieces[0][0] if pieces else current
                out_split[first] = out_split.get(first, 0) + thinking
                for iid, n in out_split.items():
                    b(iid)["usage"]["output_tokens"] += n
                    b(iid)["marginal"] += n
                b(current)["requests"] += 1
                for owner, kind, t in pieces:
                    bk = b(owner)
                    if kind == "text":
                        texts.setdefault(owner, []).append(t)
                        continue
                    texts.setdefault(owner, []).append(f"[{t['name']}] " + json.dumps(t["input"])[:2000])
                    bk["tool_calls"] += 1
                    tool_owner[t["id"]] = owner
                    sig = t["name"] + json.dumps(t["input"], sort_keys=True)[:500]
                    c = calls_seen.setdefault(owner, Counter())
                    c[sig] += 1
                    if c[sig] == 3:
                        bk["loops"] += 1
                    if t["name"] == "Read":
                        rid = _ref_item(str(t["input"].get("file_path", "")), refs, skill)
                        if rid:
                            b(rid)["reads"] += 1
                            tool_owner[t["id"] + ":ref"] = rid
                prev_item = current
            elif e.kind == "tool_result":
                owner = tool_owner.get(e.tool_use_id, current)
                if e.tool_use_id in tool_owner:
                    pending[owner] = pending.get(owner, 0) + max(e.result_chars, 1)
                bk = b(owner)
                bk["result_chars"] += e.result_chars
                bk["subagent_tokens"] += e.subagent_tokens
                if e.is_error:
                    bk["tool_errors"] += 1
                rid = tool_owner.get(e.tool_use_id + ":ref")
                if rid:
                    b(rid)["result_chars"] += e.result_chars
            elif e.kind == "user":
                user_msgs += 1
                if "[Request interrupted" in e.text:
                    interrupted = True
                elif CORRECTION_RE.search(e.text):
                    corrections += 1
                    b(current).setdefault("corrections", 0)
                    buckets[current]["corrections"] += 1

        # The first human message after the skill finished is the best live outcome signal there is.
        followup = None
        for e in events[end:]:
            if e.kind == "skill_load":
                break
            if e.kind == "user":
                followup = e.text
                break
        followup_correction = bool(followup and CORRECTION_RE.search(followup))
        if followup_correction:
            last = next((o for o in reversed(order)), current)
            b(last).setdefault("corrections", 0)
            buckets[last]["corrections"] += 1
            corrections += 1

        totals = _bucket()
        for bk in buckets.values():
            add_usage(totals["usage"], bk["usage"])
            for k in ("marginal", "requests", "tool_calls", "tool_errors", "subagent_tokens", "result_chars"):
                totals[k] += bk[k]
        for bk in buckets.values():
            bk["share"] = round(bk["marginal"] / totals["marginal"], 4) if totals["marginal"] else 0.0
            bk["est_ref_tokens"] = bk["result_chars"] // 4 if bk["reads"] else 0

        seen = set(order)
        records.append({
            "skill": skill, "session": session, "source": source, "start_seq": start,
            "terminated": terminated, "marked": bool(order),
            "totals": totals, "items": buckets, "order": order,
            "skipped": [s for s in step_ids if s not in seen],
            "out_of_order": _out_of_order(order, step_ids),
            "unused_refs": [iid for rel, iid in refs.items() if buckets.get(iid, {}).get("reads", 0) == 0],
            "signals": {"user_messages": user_msgs, "corrections": corrections, "interrupted": interrupted,
                        "followup_correction": followup_correction, "followup": (followup or "")[:300]},
            "_texts": {k: "\n".join(v) for k, v in texts.items()},
        })
    return records


def _out_of_order(order: list[str], step_ids: list[str]) -> bool:
    pos = {s: i for i, s in enumerate(step_ids)}
    idx = [pos[s] for s in order if s in pos]
    first = []
    for i in idx:
        if i not in first:
            first.append(i)
    return first != sorted(first)
