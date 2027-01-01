# skill_improver

Skills that teach an agent to **measure every item of a skill**: the tokens it costs and whether it
met its objective. The agent then **improves the skill**, making it more robust, more successful
and cheaper, and opens a PR when a clearly better or cheaper version is found.

```
 real sessions ──hook──▶ live records ─┐
                                        ├─▶ per-item scorecard ─▶ bounded edits ─▶ dev Pareto front
 eval tasks ──claude -p──▶ bench runs ──┘                                             │
                                                              holdout check (once) ◀──┘
                                                                     │ better or cheaper?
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
| [skill-improve](skills/skill-improve/SKILL.md) | End to end, holdout check, verdict, then a PR |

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
skillmeter verify-tasks --tasks T.json                                # test the checks, no model calls
skillmeter trigger    --evals E.json --arm base=<dir> --with-skills <pack>  # does it load when it should?
skillmeter compare    --runs <dir> --base base --cand c1 --split dev  # exit 0 = better or cheaper
skillmeter plan       --runs <dir> --base base --cand c1              # how many tasks are needed
skillmeter select     --runs <dir> --arm base                         # which tasks are informative
skillmeter diagnose   --runs <dir> --arm base --skill-dir <dir> --items I.json
skillmeter diagnose   --live --skill <name>                           # from real sessions
skillmeter usage                                                      # which skills to work on
skillmeter ablate / candidate / pareto / trace / pr                   # see --help
```

### How tokens are attributed
An instrumented skill asks the agent to write `▶ Sk` when it starts step k. For each model request:
- its **output** is split between the steps written in it, by the amount of text and tool input
  under each marker (an estimate; the sum is exact);
- its **new input and cache writes** are charged to the steps whose tool results it carries;
- right after loading, that input is the skill body itself, charged to `_load`.

Cache reads are reported apart. Subagent tokens go to the step that spawned the subagent.
Duplicate transcript records are removed by `requestId`.

### How success is measured
- **A run passes** if every check passes. **A task's score** is its share of passing runs.
  **The pass rate** is the average task score.
- **Reliability (pass^k)** is the chance that k runs of a task all pass.
- **Loading** is tested apart, with prompts that should and should not load the skill.
- **Cost** is in dollars, per run and per success.

`compare` pairs the arms by task, uses 95% bootstrap intervals, and gives one verdict, based on the
smallest effects worth having (default 10 points of pass rate, 10% of cost):

| Verdict | Exit | Meaning |
|---|---:|---|
| better | 0 | pass-rate gain of at least the minimum, interval above 0, cost up at most 20% |
| cheaper | 0 | cost per success down by at least the minimum, interval below 0, pass rate not lower |
| better but dearer | 1 | pass rate better, but cost up more than 20%: a person decides |
| worse | 1 | pass rate clearly lower, clearly dearer with no gain worth having, or the skill loads less often |
| no meaningful difference | 1 | intervals rule out any effect worth having |
| not enough data | 3 | anything else; suggests how many new tasks to add |

Tasks that both versions nearly always pass, or nearly always fail, give "not enough data".

Other exit codes: `trigger` 0 pass, 1 fail, 2 too many errors. `verify-tasks` 0 sound, 1 broken or no
tasks. `bench` 2 when over half the runs errored.

## Example
`examples/build-debugging/` is a full run on software_factory's `build-debugging` skill, including
the mistakes. A first candidate seemed to raise the pass rate from 72% to 100%, but the check only
rewarded following the new instruction. Scored by mutation testing on new tasks, a reworded version
made no difference (81% vs 81%), so the skill was not changed. See
[REPORT.md](examples/build-debugging/REPORT.md).

## Known limitations
- Intervals are too narrow with few tasks. Treat results from under about 15 tasks as rough.
- Quality (messy or oversized fixes) is not measured unless a task checks it.

## Develop
```bash
python3 -m unittest discover -s tests
python3 scripts/validate.py
```
