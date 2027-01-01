---
name: skill-diagnose
description: >-
  Turns skill benchmark or telemetry records into a per-step scorecard (tokens, objective met,
  errors) and ranked, evidence-backed fixes. Use to find why a skill fails or costs too much.
license: MIT
metadata:
  version: 0.1.0
  inputs: a runs dir (skill-benchmark) or live records (skill-telemetry), skill folder, items.json
  outputs: scorecard.md and diagnosis.md next to the runs
  next: skill-optimize
---

# Diagnose a skill

## When to use / when not
- Use: after a benchmark or once live telemetry has collected records; before editing a skill.
- Not: to run evals (skill-benchmark) or to edit the skill (skill-optimize).

## Procedure
1. **Scorecard.**
   `skillmeter diagnose --runs <out> --arm base --split dev --skill-dir <dir> --items <items.json> --out <out>/scorecard.md`
   (live data: `--live --skill <name>` instead of `--runs/--arm`). Check first that the numbers
   can be trusted: if markers were written in under 80% of runs, fix instrumentation first.
2. **Read per item.** Each row gives:
   - tokens per run and share of skill tokens
   - cache reads
   - how often the step was reached
   - whether its objective was met
   - **lift**: the task pass rate when the objective was met, minus when it was not
   - tool errors and loops

   A high-lift step that often fails is the best robustness target. A high-share step whose lift
   is near 0 is the best cost target.
3. **Read the traces behind the top opportunities**, not just the numbers:
   `skillmeter trace --runs <out> --arm base --task <id> --rep <n> --item <Sk>`. Read at least
   two failing runs and one passing run per hypothesis. This is the "reflection" step of GEPA:
   say *why* it fails in words.
4. **Ablate what looks like dead weight** (optional, costs a benchmark):
   `skillmeter ablate <dir> --out <out>/ablations --only S3,H2`, then bench those arms against
   `base` on dev. If pass rate holds without an item, the item is a deletion candidate.
5. **Static cost checks** (in the scorecard header and opportunities):
   - SKILL.md over 500 lines
   - description over 500 characters (it is paid in every session)
   - unlinked or never-read references
   - load cost (`_load`) over 30% of the skill's tokens
6. **Write `<out>/diagnosis.md`:** 3–5 hypotheses, ranked. Each has:
   - the item
   - the evidence: numbers plus a trace quote
   - the proposed edit operator (see skill-optimize)
   - the expected effect on pass rate and on tokens

## Rules
- Tokens are *marginal* (new input + cache writes + output). Cache reads are reported apart:
  they are cheap per token, but grow with context length, so a long skill costs on every turn.
- One run is an anecdote. Do not claim a pattern from a single trace.
- Diagnose on `dev` only; holdout stays unseen.

## Definition of done
- [ ] scorecard.md saved; marker rate and error rate checked
- [ ] Traces read for each hypothesis
- [ ] diagnosis.md with ranked, evidence-backed hypotheses
