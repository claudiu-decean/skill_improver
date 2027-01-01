# build-debugging improvement run (2027-01-01)

**Outcome: PR opened after a preregistered confirmation run (see the end).** The first holdout
was not significant. Model: Haiku, explicit invocation, 3 runs per task. Probe cost: $1.73 before the confirmation run, about $0.41 for it.

## Candidate c1 (candidate-c1.patch)
Step 6 now requires a new assertion for a missed input, even when a test already failed.

## Dev (10 tasks)
| Arm | Runs | Errors | Pass rate | Loaded | Tokens/run | Cost/success | $/run | Pass noise sd |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| base | 30 | 0 | 83% | 100% | 14,619 | 17,543 | 0.0061 | 0.14 |
| c1 | 30 | 0 | 100% | 100% | 14,868 | 14,868 | 0.0064 | 0.00 |
| c2 | 30 | 0 | 90% | 100% | 14,031 | 15,590 | 0.0057 | 0.09 |

## c1 vs base (paired over 10 tasks)

- Pass rate: +0.17 (95% CI +0.03..+0.33)
- Tokens per run: +249 (2%), CI -110..+622
- Cost per success: -15.2% (CI -32.3%..-0.8%)

**Decision: SIGNIFICANT (both)** — cost per success -15.2% (CI -32.3%..-0.8%), pass +0.17; pass rate +0.17 (CI +0.03..+0.33)

## Holdout (6 tasks, run once)
| Arm | Runs | Errors | Pass rate | Loaded | Tokens/run | Cost/success | $/run | Pass noise sd |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| base | 18 | 0 | 67% | 100% | 14,059 | 21,088 | 0.0057 | 0.00 |
| final | 18 | 0 | 100% | 100% | 14,455 | 14,455 | 0.0060 | 0.00 |

## final vs base (paired over 6 tasks)

- Pass rate: +0.33 (95% CI +0.00..+0.67)
- Tokens per run: +396 (3%), CI +101..+708
- Cost per success: -31.5% (CI -65.2%..+1.2%)

**Decision: not significant** — neither cost-per-success nor pass rate improved beyond noise

## Ledger
Baseline (baseline2): base pass 83%, 14,811 tok; none 70%, 11,505 tok.
Eval fixes before this: regression check counted new `def test_` only (rejected asserts added to
an existing test); 3 prompts did not state behavior the hidden check demanded. baseline/ is void.

| cand | parent | operator | hypothesis | expected |
|---|---|---|---|---|
| c1 | base | sharpen-objective (S6) | all 5 base fails are no new assertion (existing failing test taken as the regression test) | pass up, tokens ~flat |
| c2 | base | cut-known + narrow-reads | verbose steps/report cost output and round-trips | tokens down, pass flat |
| c3 | c2 | sharpen-objective (S6) | c2's savings plus c1's fix | pass ~100%, tokens down |

Round 1: c1 pass 100% vs 83%, tokens +2%, cost/success -15.2% (significant on dev). c2 pass 90%, tokens -4% (not significant).
Round 2: c3 vs c1 tokens -3%, pass equal. c3 rejected: it inherits c2's deletion of unexercised guardrails (PR/status.md record, similar-occurrence check).
Finalist: c1. Holdout run once.

## Limitations
- One model (Haiku), tiny single-file bugs; larger repos may behave differently.
- The gain is almost entirely "a regression assert was added"; hidden behavior checks passed on
  every holdout run in both arms.
- Per-step "objective met" figures use weak trace regexes; do not rely on them for steps 1, 3-5.
- The first baseline was discarded: its checks rejected valid solutions.
- The skill alone was not shown to lower cost per success against no skill (+8%, CI -13%..+24%).

## Confirmation (preregistered, 12 new tasks): significant
| Arm | Runs | Errors | Pass rate | Loaded | Tokens/run | Cost/success | $/run | Pass noise sd |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| base | 36 | 0 | 72% | 100% | 14,053 | 19,458 | 0.0057 | 0.12 |
| final | 36 | 0 | 100% | 100% | 14,229 | 14,229 | 0.0057 | 0.00 |

## final vs base (paired over 12 tasks)

- Pass rate: +0.28 (95% CI +0.08..+0.50)
- Tokens per run: +176 (1%), CI -33..+392
- Cost per success: -26.9% (CI -49.1%..-7.6%)

**Decision: SIGNIFICANT (both)** — cost per success -26.9% (CI -49.1%..-7.6%), pass +0.28; pass rate +0.28 (CI +0.08..+0.50)

PR: https://github.com/claudiu-decean/software_factory/pull/32
