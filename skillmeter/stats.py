"""Paired comparison of two arms over the same tasks, with bootstrap confidence intervals.

Unit of analysis: the task (repeats of a task are averaged first), so every task counts equally and
tasks are paired across arms.

Verdicts (see `decide`): better, cheaper, both, tradeoff, worse, no_difference, inconclusive. "no_difference"
is a positive finding (the intervals exclude any effect worth having); "inconclusive" means the
data cannot tell, so more tasks are needed.
"""
from __future__ import annotations

import math
import random
from statistics import mean, pstdev, stdev

CEILING = 0.95
MIN_TASKS_NO_DIFFERENCE = 10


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


def _trials(records: list[dict]) -> dict[str, list[float]]:
    by: dict[str, list[float]] = {}
    for r in records:
        if r.get("pass") is not None:
            by.setdefault(r["task"], []).append(float(r["pass"]))
    return by


def pass_all_k(records: list[dict], k: int | None = None) -> tuple[float | None, int]:
    """pass^k: the chance that k runs of a task all pass, averaged over tasks (unbiased per task).
    k defaults to the smallest number of runs any task has."""
    by = _trials(records)
    if not by:
        return None, 0
    k = k or min(len(v) for v in by.values())
    usable = [v for v in by.values() if len(v) >= k]
    if not usable:
        return None, k
    return mean(math.comb(int(sum(v)), k) / math.comb(len(v), k) for v in usable), k


def loaded_rate(records: list[dict]) -> float | None:
    """Share of runs that loaded the skill. None when that says nothing: loading was forced, or the
    arm has no skill to load."""
    free = [float(bool(r.get("loaded"))) for r in records
            if r.get("invoke") != "explicit" and r.get("loaded") is not None and r.get("arm") != "none"]
    return mean(free) if free else None


def summarize(records: list[dict], cost_key: str = "marginal") -> dict:
    """Headline numbers for one arm."""
    if not records:
        return {"runs": 0}
    passes = per_task(records, "pass")
    costs = per_task(records, cost_key)
    tasks = sorted(set(passes) & set(costs))
    rep_sd = [pstdev(v) for v in _trials(records).values() if len(v) > 1]
    usd = [r["usd"] for r in records if r.get("usd") is not None]
    tokens = [r["marginal"] for r in records if r.get("marginal") is not None]
    reliable, k = pass_all_k(records)
    return {
        "runs": len(records), "tasks": len(tasks),
        "pass_rate": mean(passes[t] for t in tasks) if tasks else None,
        "pass_all_k": reliable, "k": k,
        "loaded_rate": loaded_rate(records),
        "mean_cost": mean(costs[t] for t in tasks) if tasks else None,
        "cost_per_success": _ratio(costs, passes, tasks) if tasks else None,
        "usd_per_run": mean(usd) if usd else None,
        "tokens_per_run": mean(tokens) if tokens else None,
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
    d_pass, d_cost, rel_cost, rel_cps = [], [], [], []
    for _ in range(n_boot):
        sample = [rng.choice(tasks) for _ in tasks]
        d_pass.append(mean(cp[t] - bp[t] for t in sample))
        d_cost.append(mean(cc[t] - bc[t] for t in sample))
        base_cost = sum(bc[t] for t in sample)
        if base_cost:
            rel_cost.append(sum(cc[t] for t in sample) / base_cost - 1)
        b = _ratio(bc, bp, sample)
        c = _ratio(cc, cp, sample)
        if b and c:
            rel_cps.append(c / b - 1)
    point_b, point_c = _ratio(bc, bp, tasks), _ratio(cc, cp, tasks)
    base_mean = mean(bc[t] for t in tasks)
    return {
        "tasks": len(tasks),
        "base_pass": mean(bp[t] for t in tasks), "cand_pass": mean(cp[t] for t in tasks),
        "pass_diff": mean(cp[t] - bp[t] for t in tasks), "pass_diff_ci": _ci(d_pass),
        "cost_diff": mean(cc[t] - bc[t] for t in tasks), "cost_diff_ci": _ci(d_cost),
        "cost_rel": (mean(cc[t] for t in tasks) / base_mean - 1) if base_mean else None,
        "cost_rel_ci": _ci(rel_cost) if rel_cost else None,
        "cps_rel": (point_c / point_b - 1) if point_b and point_c else None,
        "cps_rel_ci": _ci(rel_cps) if len(rel_cps) > n_boot // 2 else None,
        # spread of the per-task differences, for planning the next run
        "pass_diff_sd": stdev(cp[t] - bp[t] for t in tasks) if len(tasks) > 1 else None,
        "cost_rel_sd": (stdev(cc[t] - bc[t] for t in tasks) / base_mean) if len(tasks) > 1 and base_mean else None,
    }


def decide(cmp: dict, *, min_gain: float = 0.10, min_saving: float = 0.10, max_pass_drop: float = 0.0,
           max_cost_increase: float = 0.20, base_loaded: float | None = None,
           cand_loaded: float | None = None, max_trigger_drop: float = 0.05, min_tasks: int = 5) -> dict:
    """Turn a comparison into a verdict, given the smallest effects worth having.

    better         pass-rate CI above 0, gain at least min_gain, cost up at most max_cost_increase
    cheaper        cost-per-success CI below 0, saving at least min_saving, pass rate not lower
    both           both of the above
    tradeoff       pass rate as for better, but cost rose more than max_cost_increase
    worse          pass-rate CI below 0; or clearly dearer with no gain worth having; or the skill
                   loads less often
    no_difference  CIs for pass rate and cost lie inside the smallest worthwhile effects
    inconclusive   anything else: the data cannot tell
    `significant` is True only for better, cheaper and both.
    """
    def out(verdict: str, *reasons: str) -> dict:
        good = verdict in ("better", "cheaper", "both")
        return {"significant": good, "verdict": verdict, "kind": verdict if good else None, "reasons": list(reasons)}

    n = cmp.get("tasks", 0)
    if n < min_tasks:
        return out("inconclusive", f"only {n} paired tasks (< {min_tasks})")
    if base_loaded is not None and cand_loaded is not None and cand_loaded < base_loaded - max_trigger_drop:
        return out("worse", f"load rate fell {base_loaded:.2f} -> {cand_loaded:.2f}")

    lo, hi = cmp["pass_diff_ci"]
    gain, cost_rel, cost_ci = cmp["pass_diff"], cmp.get("cost_rel"), cmp.get("cost_rel_ci")
    pass_text = f"pass rate {gain:+.2f} (CI {lo:+.2f}..{hi:+.2f})"
    cost_text = f"cost per run {cost_rel:+.1%} (CI {cost_ci[0]:+.1%}..{cost_ci[1]:+.1%})" if cost_ci else "cost unknown"
    eps = 1e-9
    better = lo > 0 and gain >= min_gain - eps and (cost_rel is None or cost_rel <= max_cost_increase)
    cps_ci = cmp.get("cps_rel_ci")
    cheaper = bool(cps_ci) and cps_ci[1] < 0 and cmp["cps_rel"] <= -min_saving + eps and gain >= -max_pass_drop - eps
    if better or cheaper:
        reasons = [pass_text]
        if cheaper:
            reasons.append(f"cost per success {cmp['cps_rel']:+.1%} (CI {cps_ci[0]:+.1%}..{cps_ci[1]:+.1%})")
        return out("both" if better and cheaper else "better" if better else "cheaper", *reasons)
    if lo > 0 and gain >= min_gain - eps:  # a real gain, but over the cost limit
        return out("tradeoff", pass_text, cost_text, f"over the {max_cost_increase:.0%} cost limit: a person must decide")
    if hi < 0:
        return out("worse", pass_text)
    if cost_ci and cost_ci[0] > min_saving and hi < min_gain:
        return out("worse", cost_text, "and no pass-rate gain worth having")

    ceiling = min(cmp.get("base_pass", 0), cmp.get("cand_pass", 0)) >= CEILING
    floor = max(cmp.get("base_pass", 1), cmp.get("cand_pass", 1)) <= 1 - CEILING
    inside = -min_gain < lo and hi < min_gain and bool(cost_ci) and -min_saving < cost_ci[0] and cost_ci[1] < min_saving
    if inside and n >= MIN_TASKS_NO_DIFFERENCE and not ceiling and not floor:
        return out("no_difference", pass_text, cost_text,
                   f"both inside the smallest effects worth having ({min_gain:.0%} pass, {min_saving:.0%} cost)")
    reasons = [pass_text, cost_text]
    if floor:
        reasons.append("both arms fail almost everything: the tasks are too hard or a check is broken")
    if ceiling:
        reasons.append("both arms pass almost everything: these tasks are too easy to show a gain")
    if inside and n < MIN_TASKS_NO_DIFFERENCE:
        reasons.append(f"{n} tasks are too few to claim no difference (need {MIN_TASKS_NO_DIFFERENCE})")
    return out("inconclusive", *reasons)


# Normal quantiles for a two-sided 5% test with 80% power.
_Z = 1.960 + 0.842


def tasks_needed(sd: float, effect: float) -> int:
    """Paired tasks needed to detect `effect` with 80% power, given the sd of per-task differences."""
    if effect <= 0:
        raise ValueError("the smallest effect worth having must be above 0")
    return max(MIN_TASKS_NO_DIFFERENCE, math.ceil((_Z * sd / effect) ** 2))


def detectable(sd: float, n: int) -> float:
    return _Z * sd / math.sqrt(n)


def pilot_sd(records: list[dict], effect_spread: float = 0.2) -> float:
    """Estimate the sd of per-task pass differences from one arm: run-to-run noise in both arms
    plus an assumed spread of the true effect between tasks."""
    by = _trials(records)
    noise = mean(2 * (mean(v) * (1 - mean(v))) / len(v) for v in by.values()) if by else 0.0
    return math.sqrt(noise + effect_spread ** 2)


def task_bands(records: list[dict]) -> dict[str, list[tuple[str, float, int]]]:
    """Sort tasks by how much they can tell: always_pass, informative, never_pass."""
    out: dict[str, list] = {"informative": [], "always_pass": [], "never_pass": []}
    for t, v in sorted(_trials(records).items()):
        p = mean(v)
        out["always_pass" if p == 1 else "never_pass" if p == 0 else "informative"].append((t, p, len(v)))
    return out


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
