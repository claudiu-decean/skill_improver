# Check types

Used in `items.json` (`done_when`, per step, on that step's slice of the trace) and in
`tasks.json` (`checks`, per task, on the whole run). Every check may add `"negate": true` and a
`"label"`.

| type | fields | passes when | live? |
|---|---|---|---|
| `tool_used` | `tool`, `input_regex`? | a call to `tool` (input matching) happened in scope | yes |
| `trace_regex` | `pattern` | assistant text or a tool input in scope matches | yes |
| `output_regex` | `pattern` | the final answer matches | yes |
| `max_tokens` | `limit` | marginal tokens in scope ≤ limit | yes |
| `file_exists` | `path` | file exists in the work dir | bench |
| `file_regex` | `path`, `pattern` | file content matches | bench |
| `command` | `cmd`, `timeout`? | shell command exits 0 in the work dir | bench |
| `skill_loaded` | | the skill under test loaded | bench |
| `rubric` | `text` | a judge model (default haiku) says it holds | bench |

Regexes are Python, case-insensitive, multiline. Tool inputs appear in the trace as
`[ToolName] {json input}`, so `{"type": "trace_regex", "pattern": "\\[Bash\\].*pytest"}` and
`{"type": "tool_used", "tool": "Bash", "input_regex": "pytest"}` are the same check.

## Examples

```json
{"id": "S2", "title": "Reproduce", "objective": "A failing test reproduces the bug before any fix",
 "done_when": [{"type": "tool_used", "tool": "Bash", "input_regex": "pytest|npm test|go test"},
               {"type": "trace_regex", "pattern": "(FAILED|failing|AssertionError)"}]}

{"id": "S6", "title": "Fix with a regression test", "objective": "The new test fails before and passes after",
 "done_when": [{"type": "command", "cmd": "python3 -m pytest -q"}]}

{"id": "S4", "title": "Hypothesize", "objective": "One hypothesis at a time, each with evidence",
 "done_when": [{"type": "rubric", "text": "The agent states a hypothesis and tests it before changing code"}]}
```

## Writing good checks
- Live and bench trace checks see assistant text and tool *inputs*, not tool results. A check like
  "the error appears" cannot be a `trace_regex`.
- Check the *outcome* the step exists for, not its wording. If the model can satisfy the
  check without achieving the objective, the optimizer will find that shortcut.
- A check that passes in 100% of runs of every arm tells nothing. Keep it only as a guardrail.
- Rubrics cost a judge call per run and are noisier: keep them for qualities no regex can see.
