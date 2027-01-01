---
name: skill-instrument
description: >-
  Splits a skill into measurable items (steps, sections, references) and gives each step an
  objective and a done-when check. Use to instrument a skill, or before measuring or improving one.
license: MIT
metadata:
  version: 0.1.0
  inputs: path to a skill folder (with SKILL.md)
  outputs: <repo>/evals/<skill>/items.json
  next: skill-benchmark
---

# Instrument a skill

`skillmeter` is the CLI in this pack (`python3 -m skillmeter` from the skill_improver checkout, or
the `skillmeter` wrapper that `scripts/install.sh` puts on PATH).

## When to use / when not
- Use: first step of measuring or improving any skill; after a skill's steps were added, removed or reordered.
- Not: to run evals (use skill-benchmark) or read results (use skill-diagnose).

## Procedure
1. **Locate.** Find the skill folder and its git repo root. Items live in that repo:
   `<repo>/evals/<skill>/items.json` (commit it with the skill).
2. **Scaffold.** Run `skillmeter instrument <skill_dir> --items <repo>/evals/<skill>/items.json`.
   It numbers steps S1..Sn (top-level numbered lines), sections H1..Hn (headed blocks without
   steps), references R1..Rn and scripts X1..Xn, and keeps objectives already written.
3. **Write one objective per step**: the observable result the step must leave behind, in one
   sentence ("a failing test reproduces the bug"), not the activity ("reproduce").
4. **Add `done_when` checks** per step, evaluated on that step's slice of the trace. Prefer
   deterministic checks (`tool_used`, `trace_regex`, `file_regex`, `command`); use `rubric` only
   when nothing else can express it. Types and examples: [references/checks.md](references/checks.md).
   At most 2 checks per step; a step with no checkable outcome is a candidate for deletion, so say so.
5. **Check the split.** Run `skillmeter parse <skill_dir>` and confirm the steps match what a
   reader would call the steps. If a step is two steps, or the body has no numbered procedure,
   note it for skill-optimize rather than rewriting the skill now.
6. **Register the repo** for live telemetry: add `<repo>` to `roots` in
   `~/.skill-metrics/config.json` (create it as `{"roots": ["<repo>"]}`).
7. **Markers.** Benchmarks instrument a temporary copy automatically, so the committed skill stays
   clean. Only for live per-step telemetry run `skillmeter instrument <skill_dir> --apply`: it
   tags steps `[Sk]` and adds a note asking the agent to write `▶ Sk` when it starts each step
   (about 3 tokens a step). `--strip` removes them.

## Rules
- Do not change what the skill says while instrumenting; measurement first, edits later.
- Item IDs are positional: re-run step 2 after any structural edit, and review merged objectives.
- Live checks run inside a hook, so only `trace_regex`, `tool_used`, `output_regex` and
  `max_tokens` are evaluated live; the rest run in benchmarks.

## Definition of done
- [ ] items.json exists, every step has an objective (no TODO) and 1–2 checks, or a note why not
- [ ] `skillmeter parse` split reviewed
- [ ] Repo registered in `~/.skill-metrics/config.json` if live telemetry is wanted
