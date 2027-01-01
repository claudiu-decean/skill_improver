"""Test the checks before spending money on runs.

For each task, on copies of its starting project and without any model call:
- the unfixed project must fail at least one check, or the task measures nothing;
- the `reference` answer must pass every check, or the eval rejects valid work;
- each `wrong` answer must fail at least one check, or the eval accepts bad work.

tasks.json fields (never copied into a probe's project):
  "reference": {"files": {"path": "content"}}
  "wrong": [{"label": "...", "files": {"path": "content"}}]
Only checks on the final files run here (command, file_exists, file_regex). Checks on the answer,
trace or a rubric are skipped and reported.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from . import bench, grade

STATIC = {"command", "file_exists", "file_regex"}


def _failed(task: dict, tasks_dir: Path, overlay: dict, checks: list[dict]) -> list[str]:
    """Labels of the checks that fail on the starting project plus `overlay`."""
    proj = bench.make_project(task, tasks_dir, None, "", None, False)
    try:
        for rel, content in overlay.items():
            p = proj / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        res = grade.grade(checks, answer="", trace="", workdir=proj, loaded=True, marginal_tokens=0)
        return [str(c["label"]) for c in res["checks"] if not c["pass"]]
    finally:
        shutil.rmtree(proj, ignore_errors=True)


def verify_task(task: dict, tasks_dir: Path) -> tuple[list[str], list[str]]:
    """(problems, warnings) for one task."""
    problems, warnings = [], []
    checks = [c for c in task["checks"] if c.get("type") in STATIC]
    skipped = len(task["checks"]) - len(checks)
    if not checks:
        return [], ["no check on the final files, so nothing can be verified without a model"]
    if skipped:
        warnings.append(f"{skipped} check(s) not verified (answer, trace or rubric)")
    elif not _failed(task, tasks_dir, {}, checks):
        problems.append("the unfixed project already passes every check")
    ref = task.get("reference")
    if not ref:
        warnings.append("no reference answer: valid work might be rejected")
    else:
        bad = _failed(task, tasks_dir, ref["files"], checks)
        if bad:
            problems.append(f"the reference answer fails: {', '.join(bad)}")
    wrong = task.get("wrong") or []
    if not wrong:
        warnings.append("no wrong answers: bad work might be accepted")
    for i, w in enumerate(wrong):
        if not _failed(task, tasks_dir, w["files"], checks):
            problems.append(f"wrong answer {w.get('label', i)!r} passes every check")
    return problems, warnings


def verify(tasks_path: Path, split: str = "all", task_ids: list[str] | None = None) -> dict:
    data = bench.load_tasks(tasks_path)
    out = {"problems": {}, "warnings": {}, "tasks": 0}
    for t in data["tasks"]:
        if (split != "all" and t["split"] != split) or (task_ids and t["id"] not in task_ids):
            continue
        out["tasks"] += 1
        problems, warnings = verify_task(t, tasks_path.parent)
        if problems:
            out["problems"][t["id"]] = problems
        if warnings:
            out["warnings"][t["id"]] = warnings
    return out
