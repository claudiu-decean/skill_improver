---
name: skill-improve
description: >-
  Runs the whole skill improvement loop (instrument, benchmark, diagnose, optimize, holdout
  check) and opens a PR when a significantly better version is found. Use to improve a skill or a whole skill pack.
license: MIT
metadata:
  version: 0.1.0
  inputs: a skill folder, or a folder of skills; optional budget (USD or candidates)
  outputs: report.md; a PR on the skill's repo when the result is significant
  next: ""
---

# Improve a skill, end to end

## When to use / when not
- Use: "improve / optimize / make cheaper / make more reliable" a skill or every skill in a pack.
- Not: for a single phase (use skill-instrument, skill-benchmark, skill-diagnose or skill-optimize).

## Procedure
1. **Scope and budget.** Set `W=~/.skill-metrics/bench/<skill>`.
   - One skill, or a pack: for a pack, rank skills with `skillmeter usage` if live telemetry
     exists (skill-telemetry), or else by size. Take
     the top 3.
   - Agree a budget with the user. Estimate it as tasks × arms × runs × candidates.
2. **Instrument**: follow skill-instrument. Items and tasks go in `<repo>/evals/<skill>/`.
3. **Baseline**: follow skill-benchmark, with arms `base` and `none`, on dev, with ≥3 runs.
   If `base` does not beat `none`, report that first: the skill may need a rethink, not tuning.
4. **Diagnose**: follow skill-diagnose and write diagnosis.md.
5. **Optimize**: follow skill-optimize and get the finalist.
6. **Holdout check**, once per finalist, in one fresh run:
   `skillmeter bench … --arm base=<skill_dir> --arm final=<finalist> --split holdout --runs 3 --out $W/holdout`
   then `skillmeter compare --runs $W/holdout --base base --cand final --split holdout --json $W/holdout/decision.json --out $W/holdout/compare.md`.
   - Exit 0 means significant. The rule: either cost per success fell by at least 5% with its
     95% CI below 0 and no pass-rate drop, or pass rate rose with its CI above 0 and cost rose
     at most 20%. In both cases the load rate must not drop by more than 5 points.
   - If the target repo has a trigger eval (for example `scripts/trigger_evals.py`), run it
     with the finalist vs base as well; it must pass its own gate.
7. **Report**: `$W/report.md` from [templates/report.md](templates/report.md). Include:
   - the baseline and holdout tables
   - per-item before/after (the two scorecards)
   - the ledger summary
   - what was tried and dropped
   - the limitations
8. **If significant, open the PR:**
   `skillmeter pr --skill-dir <skill_dir> --candidate <finalist> --report $W/report.md --title "improve(<skill>): <headline>"`
   - It works in a temporary worktree. It strips step markers, pushes a branch
     `skill-improver/<skill>-<time>` and opens the PR with `gh`.
   - Add the repo's commit trailers with `--trailer` if it uses them.
   - Use `--dry-run` first to show the diff.
   - The finalist replaces the skill folder as a whole. Also commit `evals/<skill>/` (items and
     tasks) if they are new: they let the next person reproduce the result.
9. **If not significant:** no PR. Tell the user the closest result and what would settle it
   (more tasks, a different hypothesis), and keep `$W` for the next attempt.

## Rules
- The holdout split is run once per finalist. Rerunning it until it passes is p-hacking. A new
  finalist needs new evidence from dev first.
- A PR needs the significance rule met on holdout. A dev-only win is not enough.
- Never merge. The PR is for a human to review.
- Report faithfully: report errors, ungraded rubrics and dropped tasks, with their counts.

## Definition of done
- [ ] Baseline, diagnosis, ledger and holdout decision saved under `$W`
- [ ] report.md written
- [ ] If the result is significant, the PR is open and linked to the user; if not, the reason is given
