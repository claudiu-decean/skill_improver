---
name: skill-optimize
description: >-
  Improves a skill by trying small, bounded edits and keeping only the ones that raise pass rate
  or cut tokens on dev tasks (a Pareto front). Use to optimize, harden or shrink a skill.
license: MIT
metadata:
  version: 0.1.0
  inputs: diagnosis.md (skill-diagnose), tasks.json, baseline runs
  outputs: ~/.skill-metrics/bench/<skill>/candidates/c<N>/ and ledger.md; best candidate
  next: skill-improve
---

# Optimize a skill

A reflective edit loop, in the style of GEPA (reflect on traces, keep a Pareto front) and
SkillOpt (bounded edits, each kept only if validation improves). You are the optimizer model:
read the evidence, propose one edit, measure it.

## When to use / when not
- Use: once diagnosis.md exists and the baseline has ≥3 runs per dev task.
- Not: without tasks (write them with skill-benchmark), or to decide on merging (skill-improve
  checks holdout and opens the PR).

## Procedure
Set `W=~/.skill-metrics/bench/<skill>`. Budget: the user's, or by default 6 candidates and
3 rounds.
1. **Seed the front** with the baseline: arm `base` = the current skill.
2. **Pick a hypothesis.** Take the top one from diagnosis.md that is not yet tried, or the top
   unexplained failure in the current best candidate's traces.
3. **Make a candidate:** `skillmeter candidate <parent_dir> --out $W/candidates/c<N>`, where
   the parent is a front member (not always the best one: that is how the Pareto search
   escapes local optima).
4. **Apply one bounded edit** from [references/edit-operators.md](references/edit-operators.md).
   Keep it small: about 30 changed lines or fewer, one idea. Two ideas in one candidate cannot
   be told apart. Respect the authoring limits: the description is at most 500 characters with
   no `<` or `>`, the body is under 500 lines, and references are one level deep.
5. **Log it** in `$W/ledger.md`: the candidate, its parent, the hypothesis, the operator, the
   diff summary, and the expected effect. Do this before running, so results cannot reshape
   the story.
6. **Measure on dev**, against its parent in the same run:
   `skillmeter bench --tasks … --items … --arm parent=<parent_dir> --arm c<N>=$W/candidates/c<N> --split dev --runs 3 --out $W/round<R>-c<N>`
   then `skillmeter compare --runs … --base parent --cand c<N> --split dev`.
7. **Keep or drop.** Run `skillmeter pareto --runs $W/round*` (add `--split dev`). Keep the
   candidate if it is on the front and did not lower the load rate. Record the numbers and the
   verdict in the ledger. A dropped candidate's lesson, such as "removing S3 broke X", goes into
   the ledger too: it constrains the next edits.
8. **Repeat** from step 2 until the budget runs out, or two rounds in a row add nothing to
   the front.
9. **Choose the finalist**: the front member with the best cost per success whose pass rate is
   at least the baseline's. If the user cares more about pass rate than cost, choose the
   highest-pass member instead, and say so. Hand it to skill-improve.

## Rules
- Dev only. Never run, read or score holdout tasks here.
- Never edit tasks, checks or fixtures to help a candidate.
- Candidates are full copies. Never edit the original skill folder in this skill.
- Keep step markers out of candidates (`skillmeter candidate` strips them; bench re-adds them
  to its temporary copy).
- An edit that only helps because of one task, such as a task-specific hint, is overfitting.
  Reject it even if it scores.

## Definition of done
- [ ] ledger.md lists every candidate: hypothesis, operator, numbers, verdict
- [ ] Pareto front printed; finalist named with its dev numbers, or "no candidate beat baseline"
