# tasks.json

```json
{"skill": "<name as in SKILL.md>",
 "tasks": [{"id": "...", "split": "dev|holdout", "prompt": "...",
            "fixture": "fixtures/<dir>", "files": {"path": "content"}, "setup": "shell, run once in the work dir",
            "checks": [ ... see skill-instrument references/checks.md ... ],
            "reference": {"files": {"path": "a correct answer"}},
            "wrong": [{"label": "...", "files": {"path": "a plausible wrong answer"}}]}]}
```

- `fixture` is a folder, relative to tasks.json, copied into the temporary project; `files` adds
  or overrides single files; `setup` runs after both (for example `git init -q && git add -A && git commit -qm init`).
- `reference` and `wrong` are only for `verify-tasks`; they are never copied into a run.
- A task passes when every graded check passes. An ungraded check (a rubric with no judge) is
  reported but ignored.

## What makes a good task set
- **Realistic prompts.** Write tasks the way users type them. Include some that do not name the
  skill, so triggering is tested as well.
- **Discriminating.** A task every arm passes, or every arm fails, measures only cost. Keep a few
  for cost, but most should be tasks where doing the procedure right matters.
- **Outcome, process, efficiency** (from OpenAI's skill-eval guidance): check the result first,
  then the key process points (was a regression test written?), and put token budgets in
  `max_tokens` checks only when cost is a hard requirement.
- **Hard enough.** Aim for tasks the current skill passes 20–80% of the time.
- **Clear.** `verify-tasks` cannot see an unclear prompt. If the agent can reasonably be stricter than
  the reference, say in the prompt what is expected.
- **Not circular.** A check must measure the goal, not whether the edit's wording was followed.
  Counting added asserts rewards "add an assert"; mutation testing (do the agent's tests catch
  wrong fixes?) measures test strength. See `examples/build-debugging/make_mutation.py`.
- **Cheap to check.** Prefer `command` checks with the repo's own tests. Rubrics cost a judge call
  and add noise.
- **Stable.** No network, no wall-clock dependence, pinned dependencies in fixtures.

## How many runs
Agent runs are noisy. With 3 runs per task, the comparison pairs tasks and bootstraps a
confidence interval. If the interval is wider than the change you hope to detect, add tasks
rather than repeats: more tasks improve both power and coverage.
