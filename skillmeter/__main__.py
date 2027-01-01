"""skillmeter: measure and improve agent skills item by item.

    python3 -m skillmeter parse      SKILL_DIR                       items, sizes, links
    python3 -m skillmeter instrument SKILL_DIR --items ITEMS.json [--apply|--strip]
    python3 -m skillmeter ingest     [--hook] [TRANSCRIPT ...] [--skill NAME]
    python3 -m skillmeter bench      --tasks TASKS.json --arm NAME=DIR|none ... --out DIR
    python3 -m skillmeter diagnose   (--runs DIR --arm NAME | --live --skill NAME) [--skill-dir DIR] [--items F]
    python3 -m skillmeter compare    --runs DIR --base NAME --cand NAME [--split holdout]
    python3 -m skillmeter ablate     SKILL_DIR --out DIR [--only S2,H1]
    python3 -m skillmeter candidate  SKILL_DIR --out DIR
    python3 -m skillmeter pareto     --runs DIR [DIR ...]
    python3 -m skillmeter trace      --runs DIR --arm NAME --task ID [--rep N] [--item S3]
    python3 -m skillmeter usage                                      rank skills from live telemetry
    python3 -m skillmeter pr         --skill-dir DIR --candidate DIR --report FILE [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from . import bench, ingest, items as items_mod, pr, report, segment, stats, transcript


def _write(out: str | None, text: str) -> None:
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(text, encoding="utf-8")
        print(f"wrote {out}")
    else:
        sys.stdout.write(text)


def cmd_parse(a):
    info = items_mod.parse_skill(a.skill_dir)
    print(json.dumps(info, indent=2))


def cmd_instrument(a):
    d = Path(a.skill_dir)
    md = d / "SKILL.md"
    if a.strip:
        md.write_text(items_mod.strip_markers(md.read_text(encoding="utf-8")), encoding="utf-8")
        print(f"stripped markers from {md}")
        return
    existing = items_mod.load_items(a.items) if a.items and Path(a.items).exists() else None
    spec = items_mod.scaffold_items(d, existing)
    if a.items:
        _write(a.items, json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
    else:
        print(json.dumps(spec, indent=2, ensure_ascii=False))
    if a.apply:
        md.write_text(items_mod.instrument_text(md.read_text(encoding="utf-8")), encoding="utf-8")
        print(f"added step markers to {md}")
    todo = [i["id"] for i in spec["items"] if i["kind"] == "step" and (not i.get("done_when") or str(i.get("objective", "")).startswith("TODO"))]
    if todo:
        print(f"fill in objective and done_when for: {', '.join(todo)}", file=sys.stderr)


def cmd_ingest(a):
    if a.hook:
        sys.exit(ingest.from_hook())
    only = set(a.skill) if a.skill else None
    for t in a.transcripts:
        recs = ingest.ingest_transcript(Path(t), only)
        if a.print:
            for r in recs:
                print(json.dumps(r))
        else:
            p = ingest.write_session(Path(t).stem, recs)
            print(f"{t}: {len(recs)} skill invocations" + (f" -> {p}" if p else ""))


def _arms(specs: list[str]) -> dict:
    arms = {}
    for s in specs:
        if s == "none":
            arms["none"] = None
            continue
        name, _, path = s.partition("=")
        if not path:
            raise SystemExit(f"--arm wants NAME=DIR or none, got {s!r}")
        arms[name] = None if path == "none" else Path(path).expanduser().resolve()
        if arms[name] and not (arms[name] / "SKILL.md").exists():
            raise SystemExit(f"{arms[name]} has no SKILL.md")
    return arms


def cmd_bench(a):
    runs = bench.run(Path(a.tasks), _arms(a.arm), Path(a.out), split=a.split, runs=a.runs, jobs=a.jobs,
                     claude=a.claude, model=a.model, tools=a.tools, timeout=a.timeout,
                     extra_skills=Path(a.with_skills) if a.with_skills else None, instrument=not a.no_instrument,
                     items_path=Path(a.items) if a.items else None, judge_model=None if a.no_judge else a.judge_model,
                     budget=a.max_budget_usd, task_ids=a.task.split(",") if a.task else None, keep=a.keep, invoke=a.invoke)
    errs = sum(1 for r in runs if r.get("error"))
    print(f"{len(runs)} probes, {errs} errors -> {a.out}/runs.jsonl")
    if errs > len(runs) / 2:
        sys.exit(2)


def cmd_diagnose(a):
    if a.live:
        recs = ingest.load_live(a.skill)
    else:
        recs = [r for r in bench.load_runs(Path(a.runs)) if r.get("arm") == a.arm and (not a.split or r.get("split") == a.split)]
    if not recs:
        raise SystemExit("no records to diagnose")
    spec = items_mod.load_items(a.items) if a.items else None
    card = report.scorecard(recs, Path(a.skill_dir) if a.skill_dir else None, spec)
    if a.json:
        _write(a.out, json.dumps(card, indent=2) + "\n")
    else:
        _write(a.out, report.scorecard_md(card, a.skill or a.arm or ""))


def cmd_compare(a):
    runs = bench.load_runs(Path(a.runs))
    md, res = report.compare_md(runs, a.base, a.cand, a.split, a.cost, max_cost_increase=a.max_cost_increase,
                                min_tasks=a.min_tasks, min_saving=a.min_saving)
    _write(a.out, md)
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=2, default=list))
    sys.exit(0 if res.get("decision", {}).get("significant") else 1)


def cmd_ablate(a):
    src = Path(a.skill_dir)
    info = items_mod.parse_skill(src)
    text = (src / "SKILL.md").read_text(encoding="utf-8")
    only = set(a.only.split(",")) if a.only else None
    out = Path(a.out)
    made = []
    for it in info["items"]:
        if it["kind"] not in ("step", "section") or (only and it["id"] not in only):
            continue
        dest = out / f"minus-{it['id']}"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest, ignore=pr.IGNORE)
        (dest / "SKILL.md").write_text(items_mod.ablate_text(text, it), encoding="utf-8")
        made.append(f"minus-{it['id']}={dest}")
    print("\n".join(made))
    print("bench them with: " + " ".join(f"--arm {m}" for m in made), file=sys.stderr)


def cmd_candidate(a):
    src, dest = Path(a.skill_dir), Path(a.out)
    if dest.exists():
        raise SystemExit(f"{dest} exists")
    shutil.copytree(src, dest, ignore=pr.IGNORE)
    md = dest / "SKILL.md"
    md.write_text(items_mod.strip_markers(md.read_text(encoding="utf-8")), encoding="utf-8")
    print(dest)


def cmd_pareto(a):
    points = []
    for d in a.runs:
        runs = bench.load_runs(Path(d))
        for arm in sorted({r["arm"] for r in runs}):
            ok = [r for r in runs if r["arm"] == arm and not r.get("error") and (not a.split or r.get("split") == a.split)]
            s = stats.summarize(ok, a.cost)
            s.update(arm=arm, runs_dir=d)
            points.append(s)
    front = stats.pareto(points)
    for p in points:
        mark = "*" if p in front else " "
        print(f"{mark} {p['arm']:<20} pass {report._pct(p.get('pass_rate')):>5}  cost/success {report._fmt(p.get('cost_per_success')):>10}  ({p['runs_dir']})")
    print("* = on the Pareto front (higher pass, lower cost per success)")


def cmd_trace(a):
    runs = bench.load_runs(Path(a.runs))
    rec = next((r for r in runs if r["arm"] == a.arm and r["task"] == a.task and r.get("rep", 0) == a.rep), None)
    if not rec:
        raise SystemExit("no such run")
    events = transcript.parse_file(Path(a.runs) / rec["stream"])
    current = "_pre"
    print(f"# {a.arm} / {a.task} / rep {a.rep}: pass={rec.get('pass')} tokens={rec.get('marginal')}")
    for c in rec.get("checks", []):
        print(f"  check {c['type']}: {c['pass']}  {c['label'][:80]}  {c.get('detail', '')[:120]}")
    for e in events:
        if e.kind == "request":
            ms = segment.MARKER_RE.findall(e.text)
            current = next((m for m in reversed(ms) if m != "done"), current)
        if a.item and current != a.item:
            continue
        if e.kind == "request":
            txt = " ".join(e.text.split())[: a.width]
            print(f"[{current}] ({transcript.marginal(e.usage)} tok) {txt}")
            for t in e.tools:
                print(f"    -> {t['name']} {json.dumps(t['input'])[: a.width]}")
        elif e.kind == "tool_result":
            print(f"    <- {'ERROR ' if e.is_error else ''}{e.result_chars} chars")
        elif e.kind == "user":
            print(f"USER: {e.text[: a.width]}")
        elif e.kind == "skill_load":
            print(f"== skill loaded: {e.skill}")


def cmd_usage(a):
    by: dict = {}
    for r in ingest.load_live():
        s = by.setdefault(r["skill"], {"uses": 0, "tokens": 0, "trouble": 0, "sessions": set()})
        s["uses"] += 1
        s["sessions"].add(r.get("session"))
        s["tokens"] += r["totals"]["marginal"] + r["totals"].get("subagent_tokens", 0)
        sig = r.get("signals", {})
        s["trouble"] += (r["totals"]["tool_errors"] + sum(b.get("loops", 0) for b in r["items"].values())
                         + sig.get("corrections", 0) + int(bool(sig.get("interrupted"))))
    rows = sorted(by.items(), key=lambda kv: -(kv[1]["uses"] * (1 + kv[1]["trouble"] / kv[1]["uses"])))
    print(f"{'skill':<34} {'uses':>5} {'sessions':>8} {'tokens/use':>10} {'trouble/use':>11}")
    for name, s in rows[: a.top]:
        print(f"{name:<34} {s['uses']:>5} {len(s['sessions']):>8} {s['tokens'] // s['uses']:>10} {s['trouble'] / s['uses']:>11.2f}")


def cmd_pr(a):
    print(pr.open_pr(Path(a.skill_dir), Path(a.candidate), Path(a.report), a.title, a.base, a.trailer,
                     a.draft, a.dry_run, not a.no_push))


def main(argv=None):
    p = argparse.ArgumentParser(prog="skillmeter", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("parse"); s.add_argument("skill_dir"); s.set_defaults(f=cmd_parse)

    s = sub.add_parser("instrument"); s.add_argument("skill_dir"); s.add_argument("--items")
    g = s.add_mutually_exclusive_group(); g.add_argument("--apply", action="store_true"); g.add_argument("--strip", action="store_true")
    s.set_defaults(f=cmd_instrument)

    s = sub.add_parser("ingest"); s.add_argument("transcripts", nargs="*"); s.add_argument("--hook", action="store_true")
    s.add_argument("--skill", action="append"); s.add_argument("--print", action="store_true"); s.set_defaults(f=cmd_ingest)

    s = sub.add_parser("bench")
    s.add_argument("--tasks", required=True); s.add_argument("--arm", action="append", required=True)
    s.add_argument("--out", required=True); s.add_argument("--split", default="dev", choices=["dev", "holdout", "all"])
    s.add_argument("--runs", type=int, default=3); s.add_argument("--jobs", type=int, default=4)
    s.add_argument("--claude", default="claude"); s.add_argument("--model")
    s.add_argument("--tools", default=bench.DEFAULT_TOOLS); s.add_argument("--timeout", type=int, default=900)
    s.add_argument("--with-skills", help="also install the other skills in this folder (realistic competition)")
    s.add_argument("--items"); s.add_argument("--no-instrument", action="store_true")
    s.add_argument("--judge-model", default="haiku"); s.add_argument("--no-judge", action="store_true")
    s.add_argument("--max-budget-usd", type=float); s.add_argument("--task", help="comma-separated task ids")
    s.add_argument("--keep", action="store_true", help="keep work dirs for inspection")
    s.add_argument("--invoke", default="task", choices=["task", "implicit", "explicit"],
                   help="explicit runs '/<skill> prompt' so per-step cost is measured even if the model would not pick the skill")
    s.set_defaults(f=cmd_bench)

    s = sub.add_parser("diagnose"); s.add_argument("--runs"); s.add_argument("--arm"); s.add_argument("--split")
    s.add_argument("--live", action="store_true"); s.add_argument("--skill"); s.add_argument("--skill-dir")
    s.add_argument("--items"); s.add_argument("--json", action="store_true"); s.add_argument("--out")
    s.set_defaults(f=cmd_diagnose)

    s = sub.add_parser("compare"); s.add_argument("--runs", required=True); s.add_argument("--base", required=True)
    s.add_argument("--cand", required=True); s.add_argument("--split"); s.add_argument("--cost", default="marginal", choices=["marginal", "usd"])
    s.add_argument("--max-cost-increase", type=float, default=0.20); s.add_argument("--min-tasks", type=int, default=5)
    s.add_argument("--min-saving", type=float, default=0.05)
    s.add_argument("--out"); s.add_argument("--json"); s.set_defaults(f=cmd_compare)

    s = sub.add_parser("ablate"); s.add_argument("skill_dir"); s.add_argument("--out", required=True); s.add_argument("--only")
    s.set_defaults(f=cmd_ablate)

    s = sub.add_parser("candidate"); s.add_argument("skill_dir"); s.add_argument("--out", required=True); s.set_defaults(f=cmd_candidate)

    s = sub.add_parser("pareto"); s.add_argument("--runs", nargs="+", required=True); s.add_argument("--split")
    s.add_argument("--cost", default="marginal", choices=["marginal", "usd"]); s.set_defaults(f=cmd_pareto)

    s = sub.add_parser("trace"); s.add_argument("--runs", required=True); s.add_argument("--arm", required=True)
    s.add_argument("--task", required=True); s.add_argument("--rep", type=int, default=0); s.add_argument("--item")
    s.add_argument("--width", type=int, default=240); s.set_defaults(f=cmd_trace)

    s = sub.add_parser("usage"); s.add_argument("--top", type=int, default=30); s.set_defaults(f=cmd_usage)

    s = sub.add_parser("pr"); s.add_argument("--skill-dir", required=True); s.add_argument("--candidate", required=True)
    s.add_argument("--report", required=True); s.add_argument("--title"); s.add_argument("--base")
    s.add_argument("--trailer", action="append"); s.add_argument("--draft", action="store_true")
    s.add_argument("--dry-run", action="store_true"); s.add_argument("--no-push", action="store_true")
    s.set_defaults(f=cmd_pr)

    a = p.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
