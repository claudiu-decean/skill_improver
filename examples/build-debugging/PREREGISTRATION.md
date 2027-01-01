# Confirmation run, fixed before running

- Question: does candidate c1 (candidate-c1.patch) beat the current build-debugging skill?
- Tasks: confirm.json, 12 new tasks. Arms: base, final=c1. Haiku, explicit, 3 runs, once.
- Rule: unchanged (`skillmeter compare` defaults). Only these 12 tasks decide; not pooled with
  earlier runs. Significant: open the PR. Not significant: no PR, no further attempts on c1.
- Disclosure: this is a second test of c1, run because the first holdout (6 tasks) was borderline,
  so the overall false-positive risk is higher than a single 95% interval suggests.
