# Confirmation run, fixed before running

- Question: does candidate c1 (candidate-c1.patch) beat the current build-debugging skill?
- Tasks: confirm.json, 12 new tasks. Arms: base, final=c1. Haiku, explicit, 3 runs, once.
- Rule: unchanged (`skillmeter compare` defaults). Only these 12 tasks decide; not pooled with
  earlier runs. Significant: open the PR. Not significant: no PR, no further attempts on c1.
- Disclosure: this is a second test of c1, run because the first holdout (6 tasks) was borderline,
  so the overall false-positive risk is higher than a single 95% interval suggests.

# Mutation run, fixed before running (after review of PR #32)

- Candidate c4 (candidate-c4.patch): reworded step 6, version 1.1.0. Never benchmarked before.
- Tasks: mutation.json, 14 new tasks. Pass = hidden behavior AND the agent's tests pass the
  reference fix and catch at least 2 of 3 mutants the shipped test misses.
- Arms base, final=c4. Haiku, explicit, 3 runs, once. Token counts from message_delta events.
- Rule: `skillmeter compare` defaults. Significant and the review passes: merge PR #32 with c4.
  Otherwise close the PR. No further attempts on these tasks.
- Disclosure: the same author wrote the mutants and the candidate.
