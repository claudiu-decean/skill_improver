# skill_improver

Skills that teach an agent to **measure every item of a skill**: the tokens it costs and whether it
met its objective. The agent then **improves the skill**, making it more robust, more successful
and cheaper, and opens a PR when a significantly better version is found.

```
 real sessions ──hook──▶ live records ─┐
                                        ├─▶ per-item scorecard ─▶ bounded edits ─▶ dev Pareto front
 eval tasks ──claude -p──▶ bench runs ──┘                                             │
                                                              holdout check (once) ◀──┘
                                                                     │ significant?
                                                                     ▼
                                                               PR on the skill's repo
```

## Skills
| Skill | Does |
|---|---|
| [skill-instrument](skills/skill-instrument/SKILL.md) | Split a skill into items (S steps, H sections, R references, X scripts), with one objective and a `done_when` check per step |
| [skill-telemetry](skills/skill-telemetry/SKILL.md) | Local Claude Code hook that records per-item tokens, errors, loops and user corrections from real sessions |
| [skill-benchmark](skills/skill-benchmark/SKILL.md) | Fixed tasks (dev/holdout) run with `claude -p` under several arms: base, none, candidates |
| [skill-diagnose](skills/skill-diagnose/SKILL.md) | Scorecard per item, with share of tokens, objective met, lift, errors, plus ranked opportunities, traces and ablation |
| [skill-optimize](skills/skill-optimize/SKILL.md) | GEPA/SkillOpt-style loop: one bounded edit per candidate, measured on dev, kept on a Pareto front |
| [skill-improve](skills/skill-improve/SKILL.md) | End to end, holdout check, significance rule, then a PR |

The design sources (Anthropic, OpenAI, GEPA, SkillOpt) are summarized in [docs/research.md](docs/research.md).

## Install
```bash
scripts/install.sh            # links skills into ~/.claude/skills, puts `skillmeter` on ~/.local/bin
```
Live telemetry is opt-in: the `skill-telemetry` skill installs the hook after asking.

## skillmeter CLI (Python ≥ 3.9, stdlib only)
```bash
skillmeter parse      <skill_dir>                                    # items and sizes
skillmeter instrument <skill_dir> --items <repo>/evals/<skill>/items.json
skillmeter bench      --tasks T.json --items I.json --arm base=<dir> --arm none --runs 3 --out <dir>
                      [--invoke explicit] [--model haiku] [--max-budget-usd 0.5]
skillmeter compare    --runs <dir> --base base --cand c1 --split dev  # exit 0 = significant
skillmeter diagnose   --runs <dir> --arm base --skill-dir <dir> --items I.json
skillmeter diagnose   --live --skill <name>                           # from real sessions
skillmeter usage                                                      # which skills to work on
skillmeter ablate / candidate / pareto / trace / pr                   # see --help
```

### How tokens are attributed
An instrumented skill asks the agent to write `▶ Sk` when it starts step k (about 3 tokens).
For each model request:
- its **output** is charged to the step it is in;
- its **new input and cache writes** are charged to the step before it, since they are mostly
  the tool results that step's calls produced;
- right after loading, that input is the skill body itself, charged to `_load`.

Cache reads are reported apart. Subagent tokens go to the step that spawned the subagent.
Duplicate transcript records are removed by deduplicating on `requestId`.

### When an improvement is significant
Measured on holdout tasks, paired by task, with 95% bootstrap CIs. One of these must hold:
- **Cheaper**: cost per success fell by at least 5%, its CI is below 0, and the pass rate did
  not drop.
- **Better**: the pass-rate CI is above 0, and cost rose by at most 20%.

In both cases the load rate must not fall by more than 5 points.

## Example
`examples/build-debugging/` is a full run on software_factory's `build-debugging` skill, including
the mistakes. A first candidate seemed to raise the pass rate from 72% to 100%, but the check only
rewarded following the new instruction. Scored by mutation testing on new tasks, a reworded version
made no difference (81% vs 81%), so the skill was not changed. See
[REPORT.md](examples/build-debugging/REPORT.md).

## Known limitation
Per-step token numbers are not reliable when one model request passes several steps: its output is
charged to the last `▶ Sk` marker.

## Develop
```bash
python3 -m unittest discover -s tests
python3 scripts/validate.py
```
