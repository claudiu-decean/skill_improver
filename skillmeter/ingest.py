"""Live telemetry: turn real Claude Code sessions into per-item skill records.

Run by the Stop / SessionEnd hook (hooks/skillmeter-hook.sh) with the hook JSON on stdin, or by
hand on transcript files. Each session is reprocessed whole and its record file overwritten, so
running it every turn is idempotent.

Store (default ~/.skill-metrics, override with SKILLMETER_HOME):
  config.json             {"roots": ["~/work/repos/software_factory", ...]}  where evals/<skill>/items.json live
  sessions/<id>.jsonl     one record per skill invocation in that session
Live runs have no task checks, so `outcome.pass` stays null unless every graded step objective
passed; signals (tool errors, loops, user corrections, interruptions) stand in for outcome.
Only trace-based checks run live: no command or file checks, and no judge calls, from a hook.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from . import grade, items as items_mod, segment, transcript

LIVE_SAFE = {"trace_regex", "tool_used", "max_tokens", "output_regex"}


def home() -> Path:
    return Path(os.environ.get("SKILLMETER_HOME", "~/.skill-metrics")).expanduser()


def config() -> dict:
    p = home() / "config.json"
    return json.loads(p.read_text()) if p.exists() else {"roots": []}


def find_items(skill: str, roots: list[str]) -> dict | None:
    for root in roots:
        r = Path(root).expanduser()
        for cand in (r / "evals" / skill / "items.json", r / skill / "items.json"):
            if cand.exists():
                return items_mod.load_items(cand)
    return None


def ingest_transcript(path: Path, only: set[str] | None = None, cfg: dict | None = None) -> list[dict]:
    cfg = cfg or config()
    events = transcript.parse_file(path)
    skills = [e.skill for e in events if e.kind == "skill_load"]
    session = path.stem
    out = []
    for skill in dict.fromkeys(skills):
        if only and skill not in only:
            continue
        spec = find_items(skill, cfg.get("roots", [])) or {"items": []}
        for rec in segment.segment(events, skill, spec["items"], session=session, source="live"):
            texts = rec.pop("_texts", {})
            live_items = [dict(it, done_when=[c for c in it.get("done_when", []) if c.get("type") in LIVE_SAFE])
                          for it in spec["items"]]
            rec["item_grades"] = grade.grade_items(live_items, texts, rec, answer=texts.get(rec["order"][-1], "") if rec["order"] else "",
                                                   workdir=None)
            graded = [g["pass"] for g in rec["item_grades"].values() if g["checks"]]
            rec["outcome"] = {"pass": (all(graded) if graded else None), "graded_steps": len(graded),
                              "instrumented": bool(spec["items"])}
            rec["transcript"] = str(path)
            out.append(rec)
    return out


def write_session(session: str, records: list[dict]) -> Path | None:
    if not records:
        return None
    d = home() / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{session}.jsonl"
    tmp = p.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    tmp.replace(p)
    return p


def from_hook(stdin=sys.stdin) -> int:
    try:
        data = json.load(stdin)
    except ValueError:
        return 0
    tp = data.get("transcript_path")
    if not tp or not Path(tp).exists():
        return 0
    recs = ingest_transcript(Path(tp))
    write_session(data.get("session_id") or Path(tp).stem, recs)
    return 0


def load_live(skill: str | None = None) -> list[dict]:
    d = home() / "sessions"
    out = []
    for p in sorted(d.glob("*.jsonl")) if d.exists() else []:
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if not skill or r.get("skill") == skill:
                    out.append(r)
    return out
