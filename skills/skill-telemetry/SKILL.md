---
name: skill-telemetry
description: >-
  Records how skills perform in real Claude Code sessions (tokens, errors, corrections per step)
  with a local hook. Use to set up skill telemetry or usage tracking, or to see live skill usage.
license: MIT
metadata:
  version: 0.1.0
  inputs: skill_improver checkout; optionally instrumented skills (skill-instrument)
  outputs: hook in ~/.claude/settings.json; ~/.skill-metrics/sessions/*.jsonl
  next: skill-diagnose
---

# Live skill telemetry

## When to use / when not
- Use: to measure skills in real work, to find which skills are used most and which ones struggle.
- Not: to prove an edit helped. Live data has no fixed tasks, so use skill-benchmark for that.

## Procedure
1. **Check prerequisites.** `python3 --version` ≥ 3.9; note the absolute path of the
   skill_improver checkout (`<root>`).
2. **Ask before installing.** The hook goes in the user's `~/.claude/settings.json` and runs after
   every turn of every session. Say so and get a yes. The hook is local only: it reads the
   session transcript and writes to `~/.skill-metrics`. Nothing leaves the machine.
3. **Install.** Merge `<root>/hooks/settings.snippet.json` into `~/.claude/settings.json`, with
   `SKILLMETER_ROOT` replaced by `<root>`. Keep existing hooks: append to the `Stop` and
   `SessionEnd` arrays, never replace them. Validate the JSON after editing.
4. **Register repos.** Make sure every repo whose skills have `evals/<skill>/items.json` is in
   `roots` in `~/.skill-metrics/config.json`. Skills without items still get totals (load cost,
   turn cost, tool errors, follow-up corrections).
5. **Per-step data (optional).** Only skills instrumented with `skillmeter instrument --apply`
   write step markers. Without them, the record has `_load` (the cost of loading the skill) and
   `_pre` (everything else).
6. **Verify.** Run `skillmeter ingest ~/.claude/projects/<project>/<session>.jsonl --print` on a
   recent session that used a skill. It must print a record per skill invocation. After the next
   real session, `~/.skill-metrics/sessions/` must gain a file (errors go to `~/.skill-metrics/hook.log`).
7. **Read it.** `skillmeter diagnose --live --skill <name> --skill-dir <dir>` gives the scorecard.
   `skillmeter usage` ranks all skills by use and trouble (tool errors, loops, corrections,
   interrupts), which is where to start improving.

## Rules
- Never upload or share the session store. Records quote up to 300 characters of the user's
  follow-up message, which can be sensitive.
- `SKILLMETER_DISABLE=1` turns the hook off for one shell. To remove it, delete the two entries.
- Live outcome is a signal, not a grade. A follow-up correction ("no, you forgot…") or an
  interrupt counts against the last step, but a silent user is not proof of success.

## Definition of done
- [ ] User agreed; hook entries present; settings JSON valid; existing hooks intact
- [ ] A manual `ingest --print` on a real transcript produced records
- [ ] Repos with items registered in config.json
