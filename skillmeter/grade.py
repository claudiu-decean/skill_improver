"""Checks for tasks and for item objectives.

Deterministic checks come first; a `rubric` check asks a cheap judge model and is only used when
no deterministic check can express the goal.

Check types (JSON objects with a `type`):
  output_regex   {"pattern"}                  final answer matches
  trace_regex    {"pattern"}                  any assistant text or tool input in scope matches
  tool_used      {"tool", "input_regex"?}     a tool call in scope (optionally with matching input)
  file_exists    {"path"}                     relative to the task's work dir
  file_regex     {"path", "pattern"}
  command        {"cmd", "timeout"?}          shell command in the work dir exits 0
  skill_loaded   {}                           the skill under test was loaded
  max_tokens     {"limit"}                    marginal tokens in scope at most limit
  rubric         {"text"}                     judge model says the criterion holds
Any check may set "negate": true.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

JUDGE_PROMPT = """You are grading one criterion of an AI agent's work. Answer with JSON only:
{{"pass": true|false, "reason": "<one sentence>"}}

Criterion: {criterion}

Agent trace (truncated):
{trace}

Final answer (truncated):
{answer}
"""


def _judge(criterion: str, trace: str, answer: str, judge_cmd: list[str] | None, timeout: int = 180) -> tuple[bool | None, str]:
    if not judge_cmd:
        return None, "rubric not graded (no judge configured)"
    prompt = JUDGE_PROMPT.format(criterion=criterion, trace=trace[-12000:], answer=answer[-6000:])
    try:
        proc = subprocess.run(judge_cmd, input=prompt, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"judge failed: {exc}"
    out = proc.stdout
    try:
        wrapper = json.loads(out)
        if isinstance(wrapper, dict) and "result" in wrapper:
            out = str(wrapper["result"])
    except ValueError:
        pass
    m = re.search(r"\{.*\}", out, re.S)
    if not m:
        return None, f"judge gave no JSON: {out[:200]}"
    try:
        verdict = json.loads(m.group(0))
    except ValueError:
        return None, f"judge gave bad JSON: {m.group(0)[:200]}"
    return bool(verdict.get("pass")), str(verdict.get("reason", ""))[:300]


def run_check(check: dict, *, answer: str, trace: str, workdir: Path | None, loaded: bool,
              marginal_tokens: int, judge_cmd: list[str] | None = None) -> dict:
    t = check.get("type")
    ok: bool | None
    detail = ""
    if t == "output_regex":
        ok = re.search(check["pattern"], answer, re.I | re.M) is not None
    elif t == "trace_regex":
        ok = re.search(check["pattern"], trace, re.I | re.M) is not None
    elif t == "tool_used":
        pat = re.escape(f"[{check['tool']}]")
        if check.get("input_regex"):
            pat += r"[^\n]*" + check["input_regex"]
        ok = re.search(pat, trace, re.I) is not None
    elif t in ("file_exists", "file_regex"):
        if workdir is None:
            ok, detail = None, "no work dir (live run)"
        else:
            p = workdir / check["path"]
            ok = p.exists()
            if ok and t == "file_regex":
                ok = re.search(check["pattern"], p.read_text(encoding="utf-8", errors="replace"), re.M) is not None
    elif t == "command":
        if workdir is None:
            ok, detail = None, "no work dir (live run)"
        else:
            try:
                proc = subprocess.run(check["cmd"], shell=True, cwd=workdir, capture_output=True, text=True,
                                      timeout=int(check.get("timeout", 300)))
                ok = proc.returncode == 0
                detail = (proc.stdout + proc.stderr)[-300:]
            except subprocess.TimeoutExpired:
                ok, detail = False, "timed out"
    elif t == "skill_loaded":
        ok = loaded
    elif t == "max_tokens":
        ok = marginal_tokens <= int(check["limit"])
        detail = f"{marginal_tokens} tokens"
    elif t == "rubric":
        ok, detail = _judge(check["text"], trace, answer, judge_cmd)
    else:
        ok, detail = None, f"unknown check type {t!r}"
    if ok is not None and check.get("negate"):
        ok = not ok
    return {"type": t, "pass": ok, "detail": detail, "label": check.get("label") or check.get("text") or check.get("pattern") or check.get("cmd") or t}


def grade(checks: list[dict], **ctx) -> dict:
    """pass = every graded check passed (ungraded checks, pass None, are ignored but reported)."""
    results = [run_check(c, **ctx) for c in checks]
    graded = [r for r in results if r["pass"] is not None]
    return {"pass": bool(graded) and all(r["pass"] for r in graded), "checks": results,
            "ungraded": len(results) - len(graded)}


def grade_items(items: list[dict], texts: dict[str, str], record: dict, *, answer: str,
                workdir: Path | None, judge_cmd: list[str] | None = None) -> dict:
    """Evaluate each step's `done_when` on that step's own slice of the trace."""
    out = {}
    for it in items:
        if it.get("kind") != "step" or not it.get("done_when"):
            continue
        iid = it["id"]
        bucket = record["items"].get(iid, {})
        res = grade(it["done_when"], answer=answer, trace=texts.get(iid, ""), workdir=workdir,
                    loaded=True, marginal_tokens=bucket.get("marginal", 0), judge_cmd=judge_cmd)
        res["reached"] = iid in record.get("order", [])
        out[iid] = res
    return out
