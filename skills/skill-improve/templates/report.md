# improve(<skill>): <headline, e.g. "−32% tokens per success, same pass rate">

## Result (holdout, <n> tasks × <runs> runs, model <model>)
<paste compare.md: arm table + paired comparison + decision>

## What changed
<one bullet per kept edit: operator, item, one-line reason with evidence>

## Per-item, before → after (dev)
| Item | Tokens/run | Objective met | Notes |
|---|---:|---:|---|
| S1 … | 1,200 → 700 | 80% → 95% | … |

## Tried and dropped
<candidate, hypothesis, why dropped (numbers)>

## How to reproduce
```
skillmeter bench --tasks evals/<skill>/tasks.json --items evals/<skill>/items.json \
  --arm base=<old> --arm final=<new> --split holdout --runs 3 --out <dir>
skillmeter compare --runs <dir> --base base --cand final --split holdout
```

## Limitations
<errors excluded, ungraded rubrics, judge model, task coverage gaps>

Proposed by skill_improver; not merged automatically.
