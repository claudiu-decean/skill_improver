# Evals

- `evals/<skill>.json`: trigger evals for this pack's skills, in the same format as
  software_factory's (`should_trigger`, `should_not_trigger` with `expect`, `expected_behavior`).
  Measure them with software_factory's `scripts/trigger_evals.py`, or any runner that reads that format.
- The skills that this pack improves keep their own measurement files in *their* repo:
  `<repo>/evals/<skill>/items.json` (items, objectives, checks; see
  skills/skill-instrument/references/checks.md) and `<repo>/evals/<skill>/tasks.json`
  (see skills/skill-benchmark/references/tasks.md).
