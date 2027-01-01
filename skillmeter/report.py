"""Per-item scorecards, ranked improvement opportunities, and arm comparisons."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from statistics import mean

from . import items as items_mod, stats


def _norm(rec: dict) -> dict:
    """Bench records wrap the segment; live records are segments. Return one shape."""
    if "segment" in rec or "arm" in rec:
        return {"segment": rec.get("segment"), "pass": rec.get("pass"), "item_grades": rec.get("item_grades") or {},
                "loaded": rec.get("loaded"), "error": rec.get("error"), "marginal": rec.get("marginal")}
    return {"segment": rec, "pass": rec.get("outcome", {}).get("pass"), "item_grades": rec.get("item_grades") or {},
            "loaded": True, "error": None, "marginal": rec.get("totals", {}).get("marginal")}


def scorecard(records: list[dict], skill_dir: Path | None = None, items_spec: dict | None = None) -> dict:
    recs = [_norm(r) for r in records if not r.get("error")]
    segs = [r for r in recs if r["segment"]]
    n = len(segs)
    static = items_mod.parse_skill(skill_dir) if skill_dir else None
    spec_items = (items_spec or {}).get("items") or (static["items"] if static else [])
    titles = {it["id"]: it.get("title", "") for it in spec_items}
    kinds = {it["id"]: it.get("kind", "") for it in spec_items}
    static_tokens = {it["id"]: it.get("tokens") for it in (static["items"] if static else [])}

    agg: dict[str, dict] = defaultdict(lambda: defaultdict(list))
    for r in segs:
        s = r["segment"]
        ids = set(s["items"]) | {i for i in titles if kinds.get(i) == "step"}
        for iid in ids:
            b = s["items"].get(iid, {})
            a = agg[iid]
            a["marginal"].append(b.get("marginal", 0))
            a["cache_read"].append(b.get("usage", {}).get("cache_read_input_tokens", 0))
            a["share"].append(b.get("share", 0.0))
            a["reached"].append(1.0 if (b.get("visits", 0) or b.get("reads", 0) or iid.startswith("_")) and b else 0.0)
            a["tool_errors"].append(b.get("tool_errors", 0))
            a["loops"].append(b.get("loops", 0))
            a["subagent"].append(b.get("subagent_tokens", 0))
            a["corrections"].append(b.get("corrections", 0))
            g = r["item_grades"].get(iid)
            if g and g.get("checks") and any(c["pass"] is not None for c in g["checks"]):
                a["check"].append(1.0 if g["pass"] else 0.0)
                if r["pass"] is not None:
                    a["run_pass_if_ok" if g["pass"] else "run_pass_if_bad"].append(float(r["pass"]))

    rows = []
    for iid, a in agg.items():
        row = {"id": iid, "title": titles.get(iid, {"_pre": "(before first marker)", "_load": "(SKILL.md entering context)",
                                                    "_context": "(initial context, explicit invocation)"}.get(iid, "")),
               "kind": kinds.get(iid, "overhead" if iid.startswith("_") else "step"),
               "runs": n, "mean_tokens": round(mean(a["marginal"])) if a["marginal"] else 0,
               "mean_cache_read": round(mean(a["cache_read"])) if a["cache_read"] else 0,
               "share": round(mean(a["share"]), 3) if a["share"] else 0,
               "reached_rate": round(mean(a["reached"]), 2) if a["reached"] else 0,
               "tool_errors": round(mean(a["tool_errors"]), 2) if a["tool_errors"] else 0,
               "loops": sum(a["loops"]), "corrections": sum(a["corrections"]),
               "subagent_tokens": round(mean(a["subagent"])) if a["subagent"] else 0,
               "check_pass_rate": round(mean(a["check"]), 2) if a["check"] else None,
               "static_tokens": static_tokens.get(iid)}
        if a["run_pass_if_ok"] and a["run_pass_if_bad"]:
            row["lift"] = round(mean(a["run_pass_if_ok"]) - mean(a["run_pass_if_bad"]), 2)
        rows.append(row)
    order = {it["id"]: k for k, it in enumerate(spec_items)}
    rows.sort(key=lambda r: (not r["id"].startswith("_"), order.get(r["id"], 999), r["id"]))

    passes = [r["pass"] for r in recs if r["pass"] is not None]
    card = {
        "runs": len(recs), "segments": n,
        "pass_rate": round(mean(passes), 3) if passes else None,
        "loaded_rate": round(mean(1.0 if r["loaded"] else 0.0 for r in recs), 3) if recs else None,
        "marked_rate": round(mean(1.0 if r["segment"].get("marked") else 0.0 for r in segs), 3) if segs else None,
        "mean_tokens": round(mean(r["marginal"] for r in recs if r["marginal"] is not None)) if recs else None,
        "skipped": _freq([x for r in segs for x in r["segment"].get("skipped", [])], n),
        "unused_refs": _freq([x for r in segs for x in r["segment"].get("unused_refs", [])], n),
        "out_of_order_rate": round(mean(1.0 if r["segment"].get("out_of_order") else 0.0 for r in segs), 2) if segs else None,
        "items": rows, "static": {k: v for k, v in (static or {}).items() if k != "items"},
    }
    card["opportunities"] = opportunities(card, static)
    return card


def _freq(xs: list[str], n: int) -> dict:
    out: dict[str, float] = {}
    for x in xs:
        out[x] = out.get(x, 0) + 1
    return {k: round(v / n, 2) for k, v in sorted(out.items())} if n else {}


def opportunities(card: dict, static: dict | None) -> list[dict]:
    """Ranked, evidence-backed edit ideas. `impact` is a rough priority, not a promise."""
    ops = []
    rows = card["items"]
    total = sum(r["mean_tokens"] for r in rows) or 1
    steps = [r for r in rows if r["kind"] == "step"]
    for r in steps:
        if r["check_pass_rate"] is not None and r["check_pass_rate"] < 0.8:
            ops.append({"kind": "robustness", "item": r["id"], "impact": round((1 - r["check_pass_rate"]) * (1 + max(r.get("lift", 0), 0)), 2),
                        "evidence": f"objective met in {r['check_pass_rate']:.0%} of runs" + (f", lift on task pass {r['lift']:+.2f}" if "lift" in r else ""),
                        "edits": ["make the step's 'done when' explicit in the step text", "add the failure mode seen in traces as a gotcha", "add a verification sub-step or a script"]})
        if r["reached_rate"] < 0.5 and card["segments"]:
            ops.append({"kind": "dead-or-unclear", "item": r["id"], "impact": round(0.5 * (1 - r["reached_rate"]), 2),
                        "evidence": f"reached in {r['reached_rate']:.0%} of runs",
                        "edits": ["ablate it (skillmeter ablate) and delete if nothing drops", "or merge into the step that usually follows"]})
        if r["share"] > max(0.35, 2.0 / max(len(steps), 1)):
            ops.append({"kind": "cost", "item": r["id"], "impact": round(r["share"], 2),
                        "evidence": f"{r['share']:.0%} of skill tokens ({r['mean_tokens']} per run)",
                        "edits": ["move deterministic work into scripts/ (output only the result)", "narrow what the step reads (grep before read, line ranges)", "delegate to a cheaper subagent model if the work is mechanical"]})
        if r["tool_errors"] >= 1 or r["loops"]:
            ops.append({"kind": "robustness", "item": r["id"], "impact": round(min(1.0, 0.2 * r["tool_errors"] + 0.3 * (r["loops"] > 0)), 2),
                        "evidence": f"{r['tool_errors']} tool errors per run, {r['loops']} loops",
                        "edits": ["state the exact command or file location", "add the error and its fix as a gotcha"]})
        if r["corrections"]:
            ops.append({"kind": "robustness", "item": r["id"], "impact": 0.6, "evidence": f"{r['corrections']} user corrections after this step",
                        "edits": ["read those user messages and encode the expectation in the step"]})
    load = next((r for r in rows if r["id"] == "_load"), None)
    if load is None and static:  # explicit runs: use the static size of the body
        load = {"mean_tokens": static["body_tokens"]}
        total = max(total - sum(r["mean_tokens"] for r in rows if r["id"] == "_context"), 1)
    if load and load["mean_tokens"] / total > 0.3:
        ops.append({"kind": "cost", "item": "_load", "impact": round(load["mean_tokens"] / total, 2),
                    "evidence": f"loading the skill is {load['mean_tokens'] / total:.0%} of its tokens",
                    "edits": ["cut what the model already knows", "move long material into references/ linked from the step that needs it"]})
    for rid, rate in card["unused_refs"].items():
        if rate >= 0.9:
            ops.append({"kind": "cost", "item": rid, "impact": 0.2, "evidence": f"never read in {rate:.0%} of runs",
                        "edits": ["delete it or link it from the step that needs it"]})
    if card["marked_rate"] is not None and card["marked_rate"] < 0.8:
        ops.append({"kind": "measurement", "item": "-", "impact": 0.5, "evidence": f"only {card['marked_rate']:.0%} of runs wrote step markers",
                    "edits": ["per-item numbers are unreliable: check the telemetry note survived edits"]})
    if card["loaded_rate"] is not None and card["loaded_rate"] < 0.9:
        ops.append({"kind": "triggering", "item": "description", "impact": round(1 - card["loaded_rate"], 2),
                    "evidence": f"skill loaded in {card['loaded_rate']:.0%} of runs",
                    "edits": ["rewrite the description with the trigger words the task prompts use"]})
    if static:
        if static["body_lines"] > 500:
            ops.append({"kind": "cost", "item": "SKILL.md", "impact": 0.5, "evidence": f"{static['body_lines']} lines (> 500)",
                        "edits": ["split into references/"]})
        if static["description_chars"] > 500:
            ops.append({"kind": "cost", "item": "description", "impact": 0.3, "evidence": f"description is {static['description_chars']} chars (paid in every session)",
                        "edits": ["shorten to about 200 characters"]})
        for it in static["items"]:
            if it["kind"] == "reference" and not it.get("linked"):
                ops.append({"kind": "cost", "item": it["id"], "impact": 0.1, "evidence": f"{it['path']} is not linked from SKILL.md",
                            "edits": ["link it from a step, or delete it"]})
    return sorted(ops, key=lambda o: -o["impact"])


def scorecard_md(card: dict, title: str = "") -> str:
    out = [f"# Scorecard{': ' + title if title else ''}", ""]
    out.append(f"Runs {card['runs']} · pass rate {_pct(card['pass_rate'])} · loaded {_pct(card['loaded_rate'])} · "
               f"markers written {_pct(card['marked_rate'])} · mean tokens {card['mean_tokens']}")
    st = card.get("static") or {}
    if st:
        out.append(f"SKILL.md: {st.get('body_lines')} lines, ~{st.get('body_tokens')} tokens; description {st.get('description_chars')} chars")
    out += ["", "| Item | Title | Tokens/run | Share | Cache read | Reached | Objective met | Lift | Tool errs | Loops |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in card["items"]:
        out.append(f"| {r['id']} | {r['title'][:40]} | {r['mean_tokens']} | {r['share']:.0%} | {r['mean_cache_read']} | "
                   f"{r['reached_rate']:.0%} | {_pct(r['check_pass_rate'])} | {r.get('lift', '')} | {r['tool_errors']} | {r['loops']} |")
    if card["skipped"]:
        out += ["", "Skipped steps (share of runs): " + ", ".join(f"{k} {v:.0%}" for k, v in card["skipped"].items())]
    out += ["", "## Opportunities (ranked)", ""]
    for k, o in enumerate(card["opportunities"], 1):
        out.append(f"{k}. **{o['kind']}** `{o['item']}` (impact {o['impact']}): {o['evidence']}. Try: {'; '.join(o['edits'])}")
    if not card["opportunities"]:
        out.append("None found above thresholds.")
    return "\n".join(out) + "\n"


def _pct(x) -> str:
    return "n/a" if x is None else f"{x:.0%}"


VERDICTS = {"better": "BETTER", "cheaper": "CHEAPER", "both": "BETTER AND CHEAPER", "worse": "WORSE",
            "tradeoff": "BETTER BUT DEARER",
            "no_difference": "NO MEANINGFUL DIFFERENCE", "inconclusive": "NOT ENOUGH DATA"}


def cost_key_for(runs: list[dict], wanted: str) -> str:
    """Dollars, unless some run has none (then tokens, so arms stay comparable)."""
    ok = [r for r in runs if not r.get("error")]
    return "marginal" if wanted == "usd" and any(r.get("usd") is None for r in ok) else wanted


def compare_md(runs: list[dict], base: str, cand: str, split: str | None = None, cost_key: str = "usd",
               **decide_kw) -> tuple[str, dict]:
    sel = [r for r in runs if (split is None or r.get("split") == split)]
    for a in (base, cand):
        if not any(r["arm"] == a for r in sel):
            raise SystemExit(f"no runs for arm {a!r}" + (f" in split {split!r}" if split else ""))
    cost_key = cost_key_for(sel, cost_key)
    money = cost_key == "usd"
    cost = lambda x: "n/a" if x is None else f"${x:,.4f}" if money else f"{x:,.0f}"
    lines = ["# Comparison" + (f" ({split})" if split else ""), "",
             f"Cost is in {'dollars' if money else 'tokens (new input + cache writes + output)'}.", "",
             "| Arm | Runs | Errors | Pass rate | All k runs pass | Loaded | Cost/run | Cost/success | Tokens/run | Pass noise sd |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    sums = {}
    for a in sorted({r["arm"] for r in sel}):
        rs = [r for r in sel if r["arm"] == a]
        ok = [r for r in rs if not r.get("error")]
        s = stats.summarize(ok, cost_key)
        s["errors"] = len(rs) - len(ok)
        sums[a] = s
        forced = s.get("loaded_rate") is None and any(r.get("invoke") == "explicit" and r.get("loaded") for r in ok)
        reliable = f"{_pct(s.get('pass_all_k'))} (k={s.get('k')})"
        lines.append(f"| {a} | {s['runs']} | {s['errors']} | {_pct(s.get('pass_rate'))} | {reliable} | "
                     f"{'forced' if forced else _pct(s.get('loaded_rate'))} | {cost(s.get('mean_cost'))} | "
                     f"{cost(s.get('cost_per_success'))} | {_fmt(s.get('tokens_per_run'))} | {_fmt(s.get('pass_noise_sd'), 2)} |")
    b = [r for r in sel if r["arm"] == base and not r.get("error")]
    c = [r for r in sel if r["arm"] == cand and not r.get("error")]
    cmp = stats.compare(b, c, cost_key)
    dec = stats.decide(cmp, base_loaded=sums[base].get("loaded_rate"), cand_loaded=sums[cand].get("loaded_rate"), **decide_kw)
    lines += ["", f"## {cand} vs {base} (paired over {cmp.get('tasks', 0)} tasks)", ""]
    if cmp.get("tasks"):
        lo, hi = cmp["pass_diff_ci"]
        lines.append(f"- Pass rate: {cmp['pass_diff']:+.2f} (95% CI {lo:+.2f}..{hi:+.2f})")
        if cmp.get("cost_rel_ci"):
            lo, hi = cmp["cost_rel_ci"]
            lines.append(f"- Cost per run: {cmp['cost_rel']:+.1%} (CI {lo:+.1%}..{hi:+.1%})")
        if cmp.get("cps_rel") is not None:
            ci = cmp.get("cps_rel_ci")
            lines.append(f"- Cost per success: {cmp['cps_rel']:+.1%}" + (f" (CI {ci[0]:+.1%}..{ci[1]:+.1%})" if ci else ""))
    lines += ["", f"**Verdict: {VERDICTS[dec['verdict']]}.** " + "; ".join(dec["reasons"])]
    if dec["verdict"] == "inconclusive" and cmp.get("pass_diff_sd") is not None:
        gain = decide_kw.get("min_gain", 0.10)
        lines.append(f"To detect a {gain:.0%} pass-rate gain at this spread: about "
                     f"{stats.tasks_needed(cmp['pass_diff_sd'], gain)} new tasks.")
    counts = {len(v) for rs in (b, c) for v in stats._trials(rs).values()}
    if len(counts) > 1:
        lines.append(f"Runs per task differ ({min(counts)} to {max(counts)}, usually errors): reliability uses the smallest k.")
    if any(r.get("invoke") == "explicit" and r.get("loaded") for r in c):
        lines.append("Loading was forced in these runs: check it with `skillmeter trigger`.")
    return "\n".join(lines) + "\n", {"summaries": sums, "compare": cmp, "decision": dec, "cost": cost_key}


def _fmt(x, nd: int = 0) -> str:
    return "n/a" if x is None else f"{x:,.{nd}f}"
