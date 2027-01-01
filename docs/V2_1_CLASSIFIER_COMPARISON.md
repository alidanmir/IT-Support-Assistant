# V2.1 classifier candidate comparison

## Candidates

| Candidate | Status | Description |
|---|---|---|
| A | measured offline | Current deterministic V2.1 classifier and routing gate |
| B | measured offline | Existing local embedding prototype with representative intent prototypes |
| C | measured in approved v2.2.0 live classification experiment | Validated structured semantic output using the existing OpenAI model interface; security controls remain external to the interpretation |
| D | measured in approved v2.2.0 live classification experiment | Deterministic security + straightforward local classification + semantic escalation for ambiguity/multiple requirements/incomplete entities |

Candidate C and D only have mocked schema/routing tests. No mocked result is reported as provider performance.

## Offline measured results

| Dataset | Candidate | Primary accuracy | Macro F1 | Public recall | Unnecessary public rate | Clarification accuracy |
|---|---|---:|---:|---:|---:|---:|
| Frozen development, 100 | A | 89.00% | 88.995% | 73.810% | 13.793% | 90.00% |
| Frozen development, 100 | B | 33.00% | 24.906% | 52.381% | 36.207% | 85.00% |
| Known failure, 12 | A | 50.00% | 41.333% | 50.00% | 25.00% | 83.333% |
| Known failure, 12 | B | 41.667% | 31.852% | 75.00% | 12.50% | 83.333% |
| Contaminated v2.1.1 proposal, 25 | A | 60.00% | 50.389% | 70.00% | 13.333% | 64.00% |
| Contaminated v2.1.1 proposal, 25 | B | 36.00% | 28.444% | 50.00% | 26.667% | 68.00% |
| Corrected independent v2.1.2, 25 | A | 40.00% | 35.872% | 20.00% | 6.667% | 60.00% |
| Corrected independent v2.1.2, 25 | B | 20.00% | 12.190% | 30.00% | 33.333% | 72.00% |

The first v2.1.1 proposal was rejected after overlap review found five exact duplicates and twelve semantic-screen hits against prior cases. Its results remain preserved as contaminated diagnostics, not acceptance. The corrected v2.1.2 set has 10 public-required cases: A's public recall is 2/10 and B's is 3/10. The unnecessary-public denominator is 15 non-public cases: A 1/15 and B 5/15. These are small-sample results and are not calibrated probabilities.

The complete confusion matrices and per-class precision/recall/F1 are in [the corrected candidate benchmark artifact](../data/evaluations/v2/classification_benchmark/v2.1.2_candidate_benchmark_results.json). The embedding candidate is not competitive as a standalone classifier in this corpus; raw similarity margins are not probabilities and do not justify a release decision.

## Functional interpretation

Candidate A's errors are concentrated in missing entities, unfamiliar vocabulary and conversational reference resolution. Some primary-label errors do not cause wrong routing: V2.1's `policy_aware_troubleshooting` for local safe checks is functionally internal-only even when a reference calls it `general_technical`. Conversely, HO-004 and HO-010 are true functional routing failures because the system plans no-retrieval/public research incorrectly.

Candidate D was the most maintainable next experiment because it preserves deterministic security and escalates only when the deterministic interpretation is ambiguous or structurally incomplete. Its live result is now measured but does not satisfy the independent acceptance gate.

The subsequent approved live experiment measured C and D and did not promote either candidate. See the [V2.2 live classification report](V2_2_LIVE_CLASSIFICATION_REPORT.md) for the frozen-selection order, acceptance results, confusion matrices, cost and hybrid escalation analysis.

## Security

Security remains outside semantic classification. The deterministic V2.1 boundary and ticket state machine continue to pass their regression tests. A structured classifier cannot authorize retrieval, external research or ticket actions.
