# build-debugging improvement run (2027-01-01)

**Outcome: no change to the skill.** The first PR (software_factory #32) was closed unmerged.
Model: Haiku, explicit invocation, 3 runs per task.

## Final test: mutation-scored, preregistered, 14 new tasks
Pass = hidden behavior check, and the agent's tests pass a correct fix and catch at least 2 of 3
wrong fixes that the shipped test misses.

| Arm | Pass rate | Tokens/run | Cost per success |
|---|---:|---:|---:|
| current skill | 81% | 18,026 | 22,267 |
| reworded step 6 (candidate-c4.patch) | 81% | 18,072 | 22,324 |

Pass difference +0.00 (95% CI -0.07..+0.07). Hidden behavior checks passed in all 84 runs.

## What was wrong before
1. **Check favored the edit.** Candidate c1 ("always add an assertion") was scored by counting new
   `assert` lines. Its 72% to 100% measured obedience to the instruction, not better tests.
2. **Token counts were wrong.** `claude -p` stream-json puts placeholder output counts on assistant
   records (about 48 per run recorded, about 2,800 real). Fixed by reading `message_delta` events.
   Pass rates and dollar figures were not affected.
3. **First baseline rejected valid fixes** and was discarded.

## Corrected tokens per run for the earlier runs (from each run's final result)
| Run | Tokens/run |
|---|---|
| tuning baseline | no skill 12,939; skill 18,023 |
| round 1 | skill 17,740; c1 18,149; c2 (shortened skill) 16,744 |
| round 2 | c1 18,121; c3 17,294 |
| first held-back set | skill 16,849; c1 17,614 |
| assert-count confirmation | skill 16,832; c1 17,094 |

Decisions about c2 and c3 were made on the wrong counts. The shortened skill saves about 6%, more
than first recorded; it was not tested on held-back tasks.

## Later checks with the improved tool
- Verdict on the final test in dollars: no meaningful difference (pass +0.00, CI -0.07..+0.07; cost
  -0.0%, CI -3.3%..+3.2%).
- Loading, with the whole pack installed: Haiku picks the skill for 11% of prompts that need it
  (9 probes), Opus for 67% (6 probes). Neither loads it when it should not. The description is a
  better target than step 6.
- Task `minutes` never passes: its prompt does not say how strict the parser must be, and the agent's
  tests are stricter than the reference. It fails equally in both arms.
- 10 of the 14 tasks always pass, so they cannot show a gain.

## Known limitations
- One small model, tiny single-file bugs. The same author wrote the mutants and the candidate.
