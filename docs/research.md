# What the design draws on

Surveyed January 2027. Claims marked *(authors)* are the authors' own and were not reproduced here.

## Anthropic
- **Skill authoring best practices**
  ([docs](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices))
  - Concision matters: the context window is shared, and a skill's tokens compete with
    everything else.
  - Skills use progressive disclosure: only name and description load up front; SKILL.md is an
    overview that points to references.
  - Keep SKILL.md under about 500 lines.
  - Assume the model is smart and add only what it would not know.
  - Use scripts for deterministic work.
  - Here these became the cost operators `cut-known`, `progressive-disclosure` and `script-it`,
    plus the static checks in skill-diagnose.
- **skill-creator evals and benchmarks**
  ([blog](https://claude.com/blog/improving-skill-creator-test-measure-and-refine-agent-skills))
  - Benchmark mode tracks pass rate, elapsed time and token usage.
  - Evals run in parallel, each in an isolated agent.
  - A blind comparator runs A/B tests of two versions, or of the skill against no skill.
  - Description tuning cuts false and missed triggers.
  - Evals keep skills working as models change. "Capability uplift" skills can become
    unnecessary as models improve.
  - Here these became the arms (`base`, `none`, candidates), the load-rate guardrail and the
    model-upgrade rerun.
- **Claude Code telemetry** ([monitoring](https://code.claude.com/docs/en/monitoring-usage))
  - OTel exports token metrics by type and tool spans.
  - Local JSONL transcripts in `~/.claude/projects/` carry per-request `usage`.
  - Records repeat a request's usage once per content block, and early streaming records can hold
    placeholders ([issue #28197](https://github.com/anthropics/claude-code/issues/28197)).
  - Here that is why `skillmeter/transcript.py` deduplicates by `requestId` and keeps the
    largest output count.

## OpenAI
- **Testing Agent Skills Systematically with Evals**
  ([blog](https://developers.openai.com/blog/eval-skills), Jan 2026)
  - A skill is a set of prompts, so evaluate it like one.
  - An eval is a prompt, a captured run (trace and artifacts), a few checks, and a score to
    compare over time.
  - Use deterministic checks plus rubric grading.
  - Cover outcome, process, style and efficiency goals.
  - 10–20 prompts per skill is enough to start.
  - Test both explicit and implicit invocation.
  - Use `codex exec` for CI runs.
  - Here these became `tasks.json`, the check types, and per-step `done_when` (process checks
    per item).

## Open source and research
- **GEPA**, Genetic-Pareto reflective prompt evolution
  ([paper](https://arxiv.org/abs/2507.19457), ICLR 2026 oral; [code](https://github.com/gepa-ai/gepa))
  - It reflects in plain language on sampled trajectories (reasoning, tool calls, outputs) to
    propose prompt edits.
  - It keeps a **Pareto front** of candidates to avoid local optima.
  - It beats GRPO with up to 35× fewer rollouts *(authors)*.
  - It ships an agent skill and `gskill` (skills learned from rollouts).
  - Here this became skill-diagnose step 3 (read traces and explain why) and the Pareto front
    over pass rate and cost per success in skill-optimize.
- **SkillOpt**, self-evolving agent skills
  ([paper](https://arxiv.org/abs/2605.23904), NeurIPS 2026; [code](https://github.com/microsoft/skillopt))
  - An optimizer model turns scored rollouts into **bounded add/delete/replace edits** on one
    skill document.
  - An edit is accepted only if a **held-out validation** score improves.
  - Gains hold across Claude Code, Codex and direct chat *(authors)*.
  - Here this became the one-idea-per-candidate rule, the dev/holdout split, and holdout run once.
- **Related:** Trace2Skill, EvoSkill, SkillForge (distilling skills from traces), and the
  GEPA/SkillOpt study on local models ([arXiv 2610.26020](https://arxiv.org/pdf/2610.26020)).

## What is new here
1. **Per-item attribution.** The agent writes `▶ Sk` (about 3 tokens) when a step starts.
   Each request's input side is charged to the step whose tool results it carries, and its
   output to the step that wrote it. Cost and outcome are then measured per step, not just per
   skill.
2. **Objective lift per step**: the task pass rate when a step's objective was met, minus when
   it was not. It separates steps that matter from steps that only cost tokens.
3. **Leave-one-out ablation** of steps and sections, to find dead weight empirically.
4. **Cost per success** as the single score (tokens ÷ passes), so a cheaper skill that fails
   more cannot win. The decision needs a CI that excludes 0 and at least 5% practical effect.
5. **The same record format** for live sessions (hook) and benchmarks, so production telemetry
   picks what to benchmark and benchmarks prove what to merge.
