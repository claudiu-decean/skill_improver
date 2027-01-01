---
name: skill-improve
description: >-
  Runs the whole skill improvement loop (instrument, benchmark, diagnose, optimize, holdout
  check) and opens a PR when a clearly better or cheaper version is found. Use to improve a skill or a whole skill pack.
license: MIT
metadata:
  version: 0.1.0
  inputs: a skill folder, or a folder of skills; optional budget (USD or candidates)
  outputs: report.md; a PR on the skill's repo when the result is better or cheaper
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
   Fix `--min-gain` and `--min-saving` before the run and write them in the ledger.
   - **Exit 0: better or cheaper.** Either the pass rate rose by at least min-gain with its 95% CI
     above 0 and cost rose at most 20%; or cost per success fell by at least min-saving with its CI
     below 0 and no pass-rate drop.
   - **Exit 1: worse, or no meaningful difference.** Drop the candidate. If it says "better but
     dearer", show the user both numbers and let them decide.
   - **Exit 3: not enough data.** Write the number of new tasks it suggests; never rerun these.
   - **Loading:** `skillmeter trigger --evals … --arm base=<skill_dir> --arm final=<finalist>
     --base base --cand final --with-skills <pack>` must pass if the description changed.
   - Check on the model the user works with before the PR, not only on a cheap one.
7. **Report**: `$W/report.md` from [templates/report.md](templates/report.md). Include:
   - the baseline and holdout tables
   - per-item before/after (the two scorecards)
   - the ledger summary
   - what was tried and dropped
   - the limitations
8. **If better or cheaper, open the PR:**
   `skillmeter pr --skill-dir <skill_dir> --candidate <finalist> --report $W/report.md --title "improve(<skill>): <headline>"`
   - It works in a temporary worktree. It strips step markers, pushes a branch
     `skill-improver/<skill>-<time>` and opens the PR with `gh`.
   - Add the repo's commit trailers with `--trailer` if it uses them.
   - Use `--dry-run` first to show the diff.
   - The finalist replaces the skill folder as a whole. Also commit `evals/<skill>/` (items and
     tasks) if they are new: they let the next person reproduce the result.
9. **Otherwise:** no PR. Say whether it made no difference or the data could not tell, and what
   would settle it. Keep `$W` for the next attempt.

## Rules
- The holdout split is run once per finalist. Rerunning it until it passes is p-hacking. A new
  finalist needs new evidence from dev first.
- A PR needs exit 0 on holdout. A dev-only win is not enough.
- Never merge. The PR is for a human to review.
- Report faithfully: report errors, ungraded rubrics and dropped tasks, with their counts.

## Definition of done
- [ ] Baseline, diagnosis, ledger and holdout decision saved under `$W`
- [ ] report.md written
- [ ] If the result is better or cheaper, the PR is open and linked to the user; if not, the reason is given
