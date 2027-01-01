"""Paired comparison of two arms over the same tasks, with bootstrap confidence intervals.

Unit of analysis: the task (repeats of a task are averaged first), so tasks are paired across arms.
Metrics per arm: pass rate, marginal tokens per run, cost per run, and cost-per-success
(sum of cost / sum of passes): the global score to minimise, guarded by pass rate.
"""
from __future__ import annotations

import random
from statistics import mean, pstdev


def per_task(records: list[dict], metric: str) -> dict[str, float]:
    by: dict[str, list] = {}
    for r in records:
        v = r.get(metric)
        if v is None:
            continue
        by.setdefault(r["task"], []).append(float(v))
    return {t: mean(v) for t, v in by.items()}


def _ratio(num: dict, den: dict, tasks: list[str]) -> float | None:
    d = sum(den[t] for t in tasks)
    return sum(num[t] for t in tasks) / d if d else None


def summarize(records: list[dict], cost_key: str = "marginal") -> dict:
    """Headline numbers for one arm."""
    if not records:
        return {"runs": 0}
    passes = per_task(records, "pass")
    costs = per_task(records, cost_key)
    tasks = sorted(set(passes) & set(costs))
    rep_sd = []
    for t in tasks:
        vals = [float(r["pass"]) for r in records if r["task"] == t]
        if len(vals) > 1:
            rep_sd.append(pstdev(vals))
    return {
        "runs": len(records), "tasks": len(tasks),
        "pass_rate": mean(passes[t] for t in tasks) if tasks else None,
        "loaded_rate": mean(float(r.get("loaded", False)) for r in records),
        "mean_cost": mean(costs[t] for t in tasks) if tasks else None,
        "cost_per_success": _ratio(costs, passes, tasks),
        "usd_per_run": mean(r["usd"] for r in records if r.get("usd") is not None) if any(r.get("usd") is not None for r in records) else None,
        "errors": sum(1 for r in records if r.get("error")),
        "pass_noise_sd": mean(rep_sd) if rep_sd else None,
    }


def _ci(samples: list[float], alpha: float = 0.05) -> tuple[float, float]:
    s = sorted(samples)
    lo = s[int(alpha / 2 * (len(s) - 1))]
    hi = s[int((1 - alpha / 2) * (len(s) - 1))]
    return lo, hi


def compare(base: list[dict], cand: list[dict], cost_key: str = "marginal", n_boot: int = 4000,
            seed: int = 0) -> dict:
    """Candidate minus base, paired on tasks both arms ran."""
    bp, cp = per_task(base, "pass"), per_task(cand, "pass")
    bc, cc = per_task(base, cost_key), per_task(cand, cost_key)
    tasks = sorted(set(bp) & set(cp) & set(bc) & set(cc))
    if not tasks:
        return {"tasks": 0}
    rng = random.Random(seed)
    d_pass, d_cost, rel_cps = [], [], []
    for _ in range(n_boot):
        sample = [rng.choice(tasks) for _ in tasks]
        d_pass.append(mean(cp[t] - bp[t] for t in sample))
        d_cost.append(mean(cc[t] - bc[t] for t in sample))
        b = _ratio(bc, bp, sample)
        c = _ratio(cc, cp, sample)
        if b and c:
            rel_cps.append(c / b - 1)
    point_b, point_c = _ratio(bc, bp, tasks), _ratio(cc, cp, tasks)
    return {
        "tasks": len(tasks),
        "pass_diff": mean(cp[t] - bp[t] for t in tasks), "pass_diff_ci": _ci(d_pass),
        "cost_diff": mean(cc[t] - bc[t] for t in tasks), "cost_diff_ci": _ci(d_cost),
        "cost_rel": (mean(cc[t] for t in tasks) / mean(bc[t] for t in tasks) - 1) if mean(bc[t] for t in tasks) else None,
        "cps_rel": (point_c / point_b - 1) if point_b and point_c else None,
        "cps_rel_ci": _ci(rel_cps) if len(rel_cps) > n_boot // 2 else None,
    }


def decide(cmp: dict, *, max_pass_drop: float = 0.0, max_cost_increase: float = 0.20,
           base_loaded: float | None = None, cand_loaded: float | None = None,
           max_trigger_drop: float = 0.05, min_tasks: int = 5, min_saving: float = 0.05) -> dict:
    """Significant improvement rule.

    Keep the candidate when either
      (a) cheaper:  cost-per-success CI is entirely below 0, the saving is at least min_saving
                    (practical, not just statistical, significance), and pass rate did not drop; or
      (b) better:   pass-rate difference CI is entirely above 0 and cost rose at most max_cost_increase;
    and no guardrail broke (trigger/load rate within max_trigger_drop).
    """
    reasons = []
    if cmp.get("tasks", 0) < min_tasks:
        return {"significant": False, "kind": None, "reasons": [f"only {cmp.get('tasks', 0)} paired tasks (< {min_tasks})"]}
    if base_loaded is not None and cand_loaded is not None and cand_loaded < base_loaded - max_trigger_drop:
        return {"significant": False, "kind": None,
                "reasons": [f"load rate fell {base_loaded:.2f} -> {cand_loaded:.2f}"]}
    cheaper = (bool(cmp.get("cps_rel_ci")) and cmp["cps_rel_ci"][1] < 0 and cmp["cps_rel"] <= -min_saving
               and cmp["pass_diff"] >= -max_pass_drop)
    better = cmp["pass_diff_ci"][0] > 0 and (cmp.get("cost_rel") is None or cmp["cost_rel"] <= max_cost_increase)
    if cheaper:
        reasons.append(f"cost per success {cmp['cps_rel']:+.1%} (CI {cmp['cps_rel_ci'][0]:+.1%}..{cmp['cps_rel_ci'][1]:+.1%}), pass {cmp['pass_diff']:+.2f}")
    if better:
        reasons.append(f"pass rate {cmp['pass_diff']:+.2f} (CI {cmp['pass_diff_ci'][0]:+.2f}..{cmp['pass_diff_ci'][1]:+.2f})")
    if not (cheaper or better):
        reasons.append("neither cost-per-success nor pass rate improved beyond noise")
    kind = "both" if cheaper and better else "cheaper" if cheaper else "better" if better else None
    return {"significant": bool(kind), "kind": kind, "reasons": reasons}


def pareto(points: list[dict]) -> list[dict]:
    """Non-dominated candidates: maximise pass_rate, minimise cost_per_success (or mean_cost)."""
    def key(p):
        return p.get("cost_per_success") if p.get("cost_per_success") is not None else p.get("mean_cost", float("inf"))
    front = []
    for p in points:
        if p.get("pass_rate") is None:
            continue
        dominated = any(q is not p and q.get("pass_rate") is not None and q["pass_rate"] >= p["pass_rate"]
                        and key(q) <= key(p) and (q["pass_rate"] > p["pass_rate"] or key(q) < key(p)) for q in points)
        if not dominated:
            front.append(p)
    return sorted(front, key=lambda p: (-p["pass_rate"], key(p)))
