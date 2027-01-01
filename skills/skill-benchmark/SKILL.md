---
name: skill-benchmark
description: >-
  Runs a skill on fixed eval tasks with claude -p and measures pass rate, tokens and cost per
  step, against a base version or no skill. Use to benchmark a skill, write skill evals, or A/B two versions.
license: MIT
metadata:
  version: 0.1.0
  inputs: skill folder, items.json (skill-instrument)
  outputs: <repo>/evals/<skill>/tasks.json; ~/.skill-metrics/bench/<skill>/<tag>/runs.jsonl
  next: skill-diagnose
---

# Benchmark a skill

## When to use / when not
- Use: to get a baseline, to compare a candidate to the current skill, or to check a skill still
  helps after a model upgrade (newer models can make parts of a skill dead weight).
- Not: for loading only. `skillmeter trigger` is far cheaper (step 7).

## Procedure
1. **Write tasks** in `<repo>/evals/<skill>/tasks.json` from
   [templates/tasks.json](templates/tasks.json). Format and advice: [references/tasks.md](references/tasks.md).
   - 10–20 tasks from real requests: easy, typical, and the edge cases the skill exists for.
   - Split before running anything: about 60–70% `dev`, and at least 5 `holdout` tasks (the
     comparison refuses to decide on fewer). Once any run has seen
     the holdout split, it is locked. Optimization never reads holdout traces or scores.
   - Each task gets 1–3 checks on the outcome, with deterministic checks first. Every behavior a
     hidden check demands must follow from the prompt.
   - After the first run, read a failing trace per failing check before trusting the numbers:
     a check that rejects a valid solution is a bug in the eval.
2. **Test the checks:** add a `reference` answer and 2+ plausible `wrong` answers to each task, then
   run `skillmeter verify-tasks --tasks <tasks.json>`. It makes no model calls. The unfixed project
   must fail, the reference must pass, and each wrong answer must fail. `bench` refuses to start
   on a broken task.
3. **Set the smallest gain worth having** before running (default: 10 points of pass rate, 10% of
   cost). `skillmeter plan --runs <pilot> --base base [--cand c1]` estimates the tasks needed.
4. **Estimate cost first.** Probes = tasks × arms × runs. Each probe is a full agent run, so tell
   the user the count, set `--max-budget-usd` per probe, and start with `--runs 1` on 2 tasks
   (`--task a,b`) to catch broken fixtures before the full run.
5. **Run** (from the skill_improver checkout, or the `skillmeter` wrapper):
   ```
   skillmeter bench --tasks <repo>/evals/<skill>/tasks.json --items <repo>/evals/<skill>/items.json \
     --arm base=<skill_dir> --arm none --split dev --runs 3 \
     --out ~/.skill-metrics/bench/<skill>/<tag>
   ```
   - `none` is the no-skill baseline: if the skill does not beat it, that is the headline.
   - `--with-skills <dir>` installs the rest of the pack, so triggering competes realistically.
   - `--model` pins the model; keep it fixed across everything you compare.
   - `--invoke explicit` runs `/<skill> <prompt>`, so every step is measured even if the model
     would not choose the skill. Loading then counts as "forced" and is not scored.
6. **Check the run is valid.** Errors (timeouts, crashes) are not failures and are excluded from
   the rates. If more than 10% of probes errored, fix that before reading the numbers.
   If `loaded` is low for the skill arm, the task prompts do not trigger the skill: fix the
   prompts, or record a triggering problem.
   Then run `skillmeter select --runs <out> --arm base`. Tasks that always pass cannot show a gain;
   read a trace of every task that never passes, since unclear prompts and broken checks end up there.
   Keep the tasks that pass sometimes, add harder ones from real failures, and rerun the base.
7. **Test loading separately:** `skillmeter trigger --evals <repo>/evals/<skill>.json --arm base=<dir>
   --with-skills <pack>`. The file lists prompts that should and should not load the skill.
8. **Compare:** `skillmeter compare --runs <out> --base none --cand base --split dev`. Cost is in
   dollars. "All k runs pass" is reliability: the chance that k runs in a row succeed.
   The verdict is better, cheaper, better but dearer, worse, no meaningful difference, or not
   enough data.
9. **Hand over** the runs directory to skill-diagnose.

## Rules
- Compare arms only within one run directory (same model, same tasks, runs interleaved).
- Never change a task or a check to make a candidate pass. A task may change only for a reason
  stated in the report, and then the baseline is rerun.
- Probes run real tools (Bash on) in temporary folders. Run them in a container or on a
  machine where that is fine. WebFetch and WebSearch are off by default.

## Definition of done
- [ ] tasks.json with dev and holdout splits; `verify-tasks` shows no problems; smoke run clean
- [ ] Baseline run with ≥3 repeats; error rate under 10%; the skill arm loaded the skill
- [ ] Loading tested with prompts that should and should not load the skill
- [ ] Comparison table saved next to runs.jsonl
