"""Does the agent load the skill when it should, and leave it alone when it should not?

Measured apart from task success, because a forced load (`bench --invoke explicit`) says nothing
about it. A load counts even if another skill loaded first. Prompts come from evals/<skill>.json: `should_trigger` and `should_not_trigger`. Each
probe stops when the skill loads or after a few requests, so it is much cheaper than a full run. Tools that change
anything are off.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import bench, transcript

BLOCKED = "Bash,Edit,Write,NotebookEdit,WebFetch,WebSearch,Agent,Task"


def load_cases(path: Path) -> tuple[str, list[dict]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = [{"prompt": p, "should": True} for p in data.get("should_trigger", [])]
    cases += [{"prompt": p["prompt"] if isinstance(p, dict) else p, "should": False}
              for p in data.get("should_not_trigger", [])]
    if not any(c["should"] for c in cases) or all(c["should"] for c in cases):
        raise SystemExit(f"{path} needs both should_trigger and should_not_trigger prompts")
    return data["skill"], cases


def probe(case: dict, arm: str, skill_dir: Path, skill: str, extra: Path | None, *, claude: str,
          model: str | None, timeout: int, max_requests: int) -> dict:
    proj = bench.make_project({"files": {}}, Path("."), skill_dir, skill, extra, instrument=False)
    cmd = [claude, "-p", "--output-format", "stream-json", "--verbose", "--setting-sources", "project",
           "--no-session-persistence", "--allowedTools", "Skill,Read,Glob,Grep", "--disallowedTools", BLOCKED]
    if model:
        cmd += ["--model", model]
    loads, error, finished, recs = [], None, False, []
    timed_out = threading.Event()
    try:
        with tempfile.TemporaryFile() as err:
            proc = subprocess.Popen(cmd, cwd=proj, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err,
                                    text=True, start_new_session=True)
            bench.LIVE.add(proc)
            timer = threading.Timer(timeout, lambda: (timed_out.set(), bench._kill(proc)))
            timer.start()
            try:
                proc.stdin.write(case["prompt"])
                proc.stdin.close()
                for line in proc.stdout:
                    try:
                        rec = json.loads(line)
                    except ValueError:
                        continue
                    if rec.get("type") == "result":
                        finished = True
                        if rec.get("is_error"):
                            error = str(rec.get("result") or rec.get("subtype"))[:200]
                        break
                    if rec.get("type") != "assistant":
                        continue
                    recs.append(rec)
                    events = transcript.parse(recs)
                    loads = [e.skill for e in events if e.kind == "skill_load"]
                    if skill in loads or sum(e.kind == "request" for e in events) > max_requests:
                        finished = True
                        break
            finally:
                timer.cancel()
                if proc.poll() is None:
                    bench._kill(proc)
                proc.wait()
                proc.stdout.close()
                bench.LIVE.discard(proc)
            if not finished:
                err.seek(0)
                error = "timed out" if timed_out.is_set() else "no result: " + err.read().decode("utf-8", "replace")[-200:]
    except OSError as exc:
        error = repr(exc)
    finally:
        shutil.rmtree(proj, ignore_errors=True)
    return {"arm": arm, "prompt": case["prompt"], "should": case["should"], "first_skill": loads[0] if loads else "",
            "loaded": skill in loads, "error": error}


def summarize(results: list[dict]) -> dict:
    out = {}
    for arm in dict.fromkeys(r["arm"] for r in results):
        rs = [r for r in results if r["arm"] == arm]
        ok = [r for r in rs if not r["error"]]
        yes, no = [r["loaded"] for r in ok if r["should"]], [r["loaded"] for r in ok if not r["should"]]
        out[arm] = {"picked": sum(yes) / len(yes) if yes else None, "picked_n": len(yes),
                    "false_loads": sum(no) / len(no) if no else None, "false_n": len(no),
                    "errors": len(rs) - len(ok), "probes": len(rs)}
    return out


def gate(summary: dict, base: str | None, cand: str, *, min_picked: float = 0.8, max_false: float = 0.1,
         tolerance: float = 0.05) -> tuple[str, list[str]]:
    """('pass' | 'fail' | 'invalid', reasons). With a base the candidate must not be worse than it;
    without one it must meet the absolute limits."""
    for arm in filter(None, (base, cand)):
        s = summary[arm]
        if s["picked"] is None or s["false_loads"] is None or s["errors"] > 0.2 * s["probes"]:
            return "invalid", [f"{arm}: too many errors ({s['errors']} of {s['probes']})"]
    c, reasons = summary[cand], []
    if base:
        b = summary[base]
        if c["picked"] < b["picked"] - tolerance:
            reasons.append(f"picked when it should be: {b['picked']:.0%} -> {c['picked']:.0%}")
        if c["false_loads"] > b["false_loads"] + tolerance:
            reasons.append(f"loaded when it should not be: {b['false_loads']:.0%} -> {c['false_loads']:.0%}")
    else:
        if c["picked"] < min_picked:
            reasons.append(f"picked in {c['picked']:.0%} of prompts that need it (< {min_picked:.0%})")
        if c["false_loads"] > max_false:
            reasons.append(f"loaded in {c['false_loads']:.0%} of prompts that do not (> {max_false:.0%})")
    return ("fail" if reasons else "pass"), reasons


def run(evals_path: Path, arms: dict[str, Path], *, extra: Path | None = None, runs: int = 3, jobs: int = 4,
        claude: str = "claude", model: str | None = None, timeout: int = 180, max_requests: int = 4) -> list[dict]:
    skill, cases = load_cases(evals_path)
    todo = [(c, arm, d) for _ in range(runs) for c in cases for arm, d in arms.items()]
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futs = [pool.submit(probe, c, arm, d, skill, extra, claude=claude, model=model, timeout=timeout,
                            max_requests=max_requests) for c, arm, d in todo]
        try:
            return [f.result() for f in futs]
        except KeyboardInterrupt:
            for p in list(bench.LIVE):
                bench._kill(p)
            raise


def to_md(summary: dict, results: list[dict], verdict: str, reasons: list[str]) -> str:
    pct = lambda x: "n/a" if x is None else f"{x:.0%}"
    lines = ["# Loading", "", "| Arm | Picked when it should be | Loaded when it should not be | Errors |", "|---|---:|---:|---:|"]
    for arm, s in summary.items():
        lines.append(f"| {arm} | {pct(s['picked'])} ({s['picked_n']} probes) | {pct(s['false_loads'])} ({s['false_n']} probes) | {s['errors']} |")
    misses: dict = {}
    for r in results:
        if not r["error"] and r["loaded"] != r["should"]:
            key = (r["arm"], r["prompt"], "loaded, should not" if r["loaded"] else f"not loaded (first skill: {r['first_skill'] or 'none'})")
            misses[key] = misses.get(key, 0) + 1
    if misses:
        lines += ["", "Misses:"] + [f"- {arm}: {what} x{n}: {prompt[:100]}" for (arm, prompt, what), n in sorted(misses.items())]
    return "\n".join(lines + ["", f"**Gate: {verdict}**" + (f" ({'; '.join(reasons)})" if reasons else "")]) + "\n"
