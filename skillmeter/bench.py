"""Offline benchmark: run a skill's tasks under several arms with `claude -p`, record per-item cost
and outcomes.

Each probe runs in a fresh temporary project:
  <tmp>/                    task fixture (copied) or inline files
  <tmp>/.claude/skills/<n>  copy of the arm's skill, instrumented with step markers
User settings are off (`--setting-sources project`), so hooks, user skills and memory do not leak
in. Tools default to a local-only set; Bash is on because most tasks need it. Run this on a
machine or container where that is acceptable.

Outputs under --out:
  runs.jsonl                       one record per probe (arm, task, rep, pass, tokens, items, ...)
  streams/<arm>/<task>/<rep>.jsonl raw stream-json, for diagnosis and reflection
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import grade, items as items_mod, segment, transcript

DEFAULT_TOOLS = "Skill,Read,Glob,Grep,Edit,Write,Bash"
DEFAULT_DISALLOWED = "WebFetch,WebSearch"
LIVE: set = set()


def load_tasks(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    for t in data.get("tasks", []):
        t.setdefault("split", "dev")
        t.setdefault("checks", [])
    return data


def _kill(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, AttributeError):
        proc.kill()


def make_project(task: dict, tasks_dir: Path, arm_skill: Path | None, skill_name: str,
                 extra_skills: Path | None, instrument: bool) -> Path:
    proj = Path(tempfile.mkdtemp(prefix="skillmeter-"))
    if task.get("fixture"):
        shutil.copytree(tasks_dir / task["fixture"], proj, dirs_exist_ok=True)
    for rel, content in (task.get("files") or {}).items():
        p = proj / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    sk = proj / ".claude/skills"
    sk.mkdir(parents=True, exist_ok=True)
    if extra_skills:
        for d in sorted(p for p in extra_skills.iterdir() if (p / "SKILL.md").is_file()):
            if d.name != skill_name:
                (sk / d.name).symlink_to(d.resolve(), target_is_directory=True)
    if arm_skill is not None:
        dest = sk / skill_name
        shutil.copytree(arm_skill, dest, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        if instrument:
            md = dest / "SKILL.md"
            md.write_text(items_mod.instrument_text(md.read_text(encoding="utf-8")), encoding="utf-8")
    if task.get("setup"):
        subprocess.run(task["setup"], shell=True, cwd=proj, capture_output=True, timeout=300)
    return proj


def run_probe(cmd: list[str], prompt: str, cwd: Path, timeout: int, stream_path: Path) -> tuple[list[dict], str | None, float]:
    stream_path.parent.mkdir(parents=True, exist_ok=True)
    recs: list[dict] = []
    error = None
    t0 = time.time()
    with open(stream_path, "w", encoding="utf-8") as out, tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err,
                                text=True, start_new_session=True)
        LIVE.add(proc)
        timer = threading.Timer(timeout, lambda: _kill(proc))
        timer.start()
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
            for line in proc.stdout:
                out.write(line)
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict):
                    recs.append(rec)
            proc.wait()
        finally:
            timer.cancel()
            if proc.poll() is None:
                _kill(proc)
                proc.wait()
            LIVE.discard(proc)
        if not any(r.get("type") == "result" for r in recs):
            err.seek(0)
            tail = err.read().decode("utf-8", "replace")[-300:]
            error = f"no result (exit {proc.returncode}, {time.time() - t0:.0f}s): {tail}"
    return recs, error, time.time() - t0


def probe(arm: str, arm_skill: Path | None, skill_name: str, task: dict, rep: int, *, tasks_dir: Path,
          out_dir: Path, claude: str, model: str | None, tools: str, timeout: int, extra_skills: Path | None,
          instrument: bool, item_spec: list[dict], judge_cmd: list[str] | None, budget: float | None,
          keep: bool, invoke: str = "task") -> dict:
    proj = make_project(task, tasks_dir, arm_skill, skill_name, extra_skills, instrument)
    cmd = [claude, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
           "--setting-sources", "project",
           "--no-session-persistence", "--allowedTools", tools, "--disallowedTools", DEFAULT_DISALLOWED]
    if model:
        cmd += ["--model", model]
    if budget:
        cmd += ["--max-budget-usd", str(budget)]
    stream = out_dir / "streams" / arm / task["id"] / f"{rep}.jsonl"
    try:
        mode = task.get("invoke", "implicit") if invoke == "task" else invoke
        prompt = f"/{skill_name} {task['prompt']}" if mode == "explicit" and arm_skill is not None else task["prompt"]
        recs, error, secs = run_probe(cmd, prompt, proj, timeout, stream)
        events = transcript.parse(recs)
        answer = transcript.final_text(events)
        usage = transcript.session_usage(events)
        result = next((e for e in events if e.kind == "result"), None)
        if mode == "explicit" and arm_skill is not None and not any(e.kind == "skill_load" for e in events):
            # `claude -p "/skill ..."` expands the skill before the first request; stream-json may not
            # echo the command, so mark the load at the start.
            events.insert(0, transcript.Event(kind="skill_load", seq=-1, skill=skill_name, meta={"via": "explicit"}))
        loaded = any(e.kind == "skill_load" and e.skill == skill_name for e in events)
        segs = segment.segment(events, skill_name, item_spec, session=f"{arm}/{task['id']}/{rep}", source="bench") if loaded else []
        seg = segs[0] if segs else None
        texts = seg.pop("_texts", {}) if seg else {}
        full_trace = "\n".join(e.text + "\n".join(f"[{t['name']}] " + json.dumps(t["input"])[:2000] for t in e.tools)
                               for e in events if e.kind == "request")
        total_marginal = transcript.marginal(usage)
        # The final result is the ground truth: flag a run whose per-request sum disagrees with it.
        reported = (result.meta.get("usage") or {}) if result else {}
        mismatch = bool(reported) and abs(transcript.marginal(reported) - total_marginal) > 0.02 * total_marginal
        g = grade.grade(task["checks"], answer=answer, trace=full_trace, workdir=proj, loaded=loaded,
                        marginal_tokens=total_marginal, judge_cmd=judge_cmd)
        item_grades = grade.grade_items(item_spec, texts, seg, answer=answer, workdir=proj,
                                        judge_cmd=judge_cmd) if seg else {}
        return {
            "arm": arm, "task": task["id"], "split": task["split"], "rep": rep, "error": error, "invoke": mode,
            "pass": g["pass"] if not error else None, "checks": g["checks"],
            "loaded": loaded if arm_skill is not None else None,  # no skill, nothing to load
            "usage": usage, "marginal": total_marginal, "usage_mismatch": mismatch, "cache_read": usage["cache_read_input_tokens"],
            "usd": (result.meta.get("total_cost_usd") if result else None),
            "turns": (result.meta.get("num_turns") if result else None), "seconds": round(secs, 1),
            "segment": seg, "item_grades": item_grades, "stream": str(stream.relative_to(out_dir)),
        }
    finally:
        if keep:
            (out_dir / "workdirs").mkdir(exist_ok=True)
            shutil.move(str(proj), out_dir / "workdirs" / f"{arm}-{task['id']}-{rep}")
        else:
            shutil.rmtree(proj, ignore_errors=True)


def run(tasks_path: Path, arms: dict[str, Path | None], out_dir: Path, *, split: str = "dev", runs: int = 1,
        jobs: int = 4, claude: str = "claude", model: str | None = None, tools: str = DEFAULT_TOOLS,
        timeout: int = 900, extra_skills: Path | None = None, instrument: bool = True,
        items_path: Path | None = None, judge_model: str | None = "haiku", budget: float | None = None,
        task_ids: list[str] | None = None, keep: bool = False, invoke: str = "task", check_tasks: bool = True, log=print) -> list[dict]:
    data = load_tasks(tasks_path)
    skill_name = data["skill"]
    tasks = [t for t in data["tasks"] if (split == "all" or t["split"] == split) and (not task_ids or t["id"] in task_ids)]
    if not tasks:
        raise SystemExit(f"no tasks in split {split!r} of {tasks_path}")
    if check_tasks:
        from . import verify
        bad = verify.verify(tasks_path, split, task_ids)["problems"]
        if bad:
            raise SystemExit("broken checks, nothing was run (see `skillmeter verify-tasks`):\n"
                             + "\n".join(f"  {t}: {p}" for t, ps in bad.items() for p in ps))
    item_spec = items_mod.load_items(items_path)["items"] if items_path and items_path.exists() else []
    judge_cmd = [claude, "-p", "--output-format", "json", "--setting-sources", "project",
                 "--no-session-persistence", "--tools", "", "--model", judge_model] if judge_model else None
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "config.json").write_text(json.dumps({
        "tasks": str(tasks_path), "arms": {k: (str(v) if v else None) for k, v in arms.items()}, "split": split,
        "runs": runs, "model": model, "tools": tools, "invoke": invoke, "instrument": instrument, "judge_model": judge_model,
        "started": time.strftime("%Y-%m-%dT%H:%M:%S")}, indent=2))
    jobs_list = [(arm, path, t, r) for r in range(runs) for t in tasks for arm, path in arms.items()]
    results = []
    with open(out_dir / "runs.jsonl", "a", encoding="utf-8") as fh, ThreadPoolExecutor(max_workers=jobs) as pool:
        futs = {pool.submit(probe, arm, path, skill_name, t, r, tasks_dir=tasks_path.parent, out_dir=out_dir,
                            claude=claude, model=model, tools=tools, timeout=timeout, extra_skills=extra_skills,
                            instrument=instrument, item_spec=item_spec, judge_cmd=judge_cmd, budget=budget,
                            keep=keep, invoke=invoke): (arm, t["id"], r) for arm, path, t, r in jobs_list}
        try:
            for f in as_completed(futs):
                arm, tid, r = futs[f]
                try:
                    rec = f.result()
                except Exception as exc:  # a crashed probe is an error, not a failure of the skill
                    rec = {"arm": arm, "task": tid, "rep": r, "error": f"runner crash: {exc!r}", "pass": None}
                results.append(rec)
                fh.write(json.dumps(rec) + "\n")
                fh.flush()
                status = "ERR" if rec.get("error") else ("pass" if rec.get("pass") else "fail")
                log(f"[{len(results)}/{len(jobs_list)}] {arm:<10} {tid:<16} rep{r} {status:<4} "
                    f"{rec.get('marginal', 0):>8} tok  loaded={rec.get('loaded')}")
        except KeyboardInterrupt:
            for p in list(LIVE):
                _kill(p)
            raise
    bad = sum(1 for r in results if r.get("usage_mismatch"))
    if bad:
        log(f"WARNING: {bad} runs have per-request tokens that disagree with the final result; "
            "token numbers are unreliable")
    return results


def load_runs(out_dir: Path) -> list[dict]:
    path = out_dir / "runs.jsonl" if out_dir.is_dir() else out_dir
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
