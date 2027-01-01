# Edit operators

Pick the operator that matches the diagnosis. Each one is a single bounded edit. The sources
are in `docs/research.md` of the skill_improver repo.

## Robustness (raise pass rate)
| Operator | When the evidence shows | Edit |
|---|---|---|
| **sharpen-objective** | step reached but objective unmet; the agent did "something" | Rewrite the step so it ends in its observable result ("…until a failing test reproduces it") |
| **add-gotcha** | the same mistake in several failing traces | One line naming the trap and the fix, in the step where it happens (not a generic rules list) |
| **add-check** | the agent moves on too early | Add a verify sub-step with the exact command and the expected output |
| **add-example** | the output format or style is wrong | One short input → output example, or a template in `templates/` |
| **reorder** | steps done out of order in passing runs, or order-dependent failures | Move a step, or state the dependency ("only after S2 passes") |
| **split-step** | one step does two things; its objective is half met | Two steps, each with its own objective |
| **script-it** | a fragile, deterministic operation goes wrong (parsing, formatting, multi-file edits) | Move it into `scripts/` with clear errors; the step says "run X" |
| **clarify-trigger** | the load rate is below 0.9 | Rewrite the description: what it does, then "Use when/for …" with the words users type |

## Cost (fewer tokens for the same pass rate)
| Operator | When the evidence shows | Edit |
|---|---|---|
| **cut-known** | text that explains what the model already knows (ablation shows no drop) | Delete it. Anthropic's rule: assume the model is smart; add only what it would not know |
| **delete-item** | ablation: pass rate holds without the item | Delete the step or section |
| **progressive-disclosure** | high `_load` share; long sections used by a few tasks only | Move them to `references/<topic>.md`, linked from the step that needs them |
| **inline-reference** | a small reference read in almost every run (an extra Read round-trip each time) | Inline it |
| **narrow-reads** | a step's share is driven by tool-result size | Say what to read: grep first, line ranges, `--stat`, `head` |
| **script-it** | the LLM does deterministic work over many turns | A script prints only the result, so one call replaces many turns |
| **delegate-cheap** | a mechanical, high-token step (search, summarizing logs) | Run it in a subagent on a cheaper model and return a short summary |
| **cache-friendly** | large cache writes on every turn | Keep stable content (rules, templates) first and variable instructions last; avoid per-run text at the top |
| **trim-description** | description over about 300 characters | Shorten it: every skill's description is paid in every session |

## Anti-patterns (reject even if the numbers improve)
- Hints that name a task, a fixture file or an expected answer (overfitting).
- Deleting a guardrail such as a safety rule or a confirmation step because the evals do not
  exercise it. Put it back, and add a task that covers it.
- Replacing steps with "use your judgment": it is cheaper only until the model changes.
