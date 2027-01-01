# AGENTS.md

Skill pack plus `skillmeter`, a stdlib-only Python CLI that measures skills per item and gates improvements.

## Commands
- Test: `python3 -m unittest discover -s tests`
- Validate skills and evals: `python3 scripts/validate.py`
- CLI: `python3 -m skillmeter --help` (from the repo root)
- Regenerate test fixtures: `python3 tests/fixtures/make_fixtures.py`

## Layout
- `skills/<name>/SKILL.md`: the pack (frontmatter: name, description, license, metadata).
- `skillmeter/`: transcript parsing, attribution (`segment.py`), checks (`grade.py`), stats,
  bench runner, reports, PR helper.
- `hooks/`: Claude Code Stop/SessionEnd hook for live telemetry.
- `evals/<skill>.json`: trigger evals for this pack's own skills.

## Rules
- Python ≥ 3.9, stdlib only; no network except `claude` and `gh` subprocesses.
- Any change to attribution or the significance rule needs a test in `tests/test_skillmeter.py`.
- Skill bodies under 150 lines where possible; descriptions at most 500 chars, no `<` or `>`.
