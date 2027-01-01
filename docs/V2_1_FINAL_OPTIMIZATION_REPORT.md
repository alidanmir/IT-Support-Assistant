# V2.1 final intelligence-layer optimization report

## Decision

Classification acceptance is **not met**. Freeze the architecture at the current V2.1 repair tree; do not begin retrieval, evidence-ranking, context-selection or generation optimization. Do not merge PR #16 or deploy.

The current deterministic candidate is secure and fast, but it does not generalize reliably enough to unfamiliar entities, compatibility questions, mixed policy/technical questions or conversational references. The embedding prototype is weaker on the independent set. Structured semantic and hybrid candidates remain provider-deferred and were not promoted from mocked tests.

## Metric reconciliation

The earlier `4/20` required-public recall statement was incorrect for v2.1.2. The frozen independent set contains **10**, not 20, public-required cases. The corrected deterministic result is:

| Metric | A: deterministic | B: embedding |
|---|---:|---:|
| Primary intent accuracy | 10/25 = 40.00% | 5/25 = 20.00% |
| Macro F1 | 35.872% | 12.190% |
| Public routing accuracy | 16/25 = 64.00% | 13/25 = 52.00% |
| Required-public recall | 2/10 = 20.00% | 3/10 = 30.00% |
| Unnecessary public routing | 1/15 = 6.667% | 5/15 = 33.333% |
| Internal routing accuracy | 19/25 = 76.00% | 17/25 = 68.00% |
| Clarification accuracy | 15/25 = 60.00% | 18/25 = 72.00% |

The public-routing confusion matrices are:

| Candidate | TP | FP | TN | FN | Required denominator | Unnecessary denominator |
|---|---:|---:|---:|---:|---:|---:|
| A | 2 | 1 | 14 | 8 | 10 | 15 |
| B | 3 | 5 | 10 | 7 | 10 | 15 |

The complete multiclass confusion matrices and per-intent precision, recall and F1 are preserved in [v2.1.2_candidate_benchmark_results.json](../data/evaluations/v2/classification_benchmark/v2.1.2_candidate_benchmark_results.json). The definitions and corrected denominators are in [v2.1.2_metric_reconciliation.json](../data/evaluations/v2/classification_benchmark/v2.1.2_metric_reconciliation.json).

The earlier v2.1.1 proposal is retained only as a contaminated diagnostic: overlap review found five exact duplicates and twelve semantic-screen hits. It is not acceptance evidence.

## Root-cause findings

- A’s false negatives are primarily unfamiliar public entities, compatibility questions with incomplete or novel product terminology, mixed policy/technical requests, and unresolved follow-up references.
- A’s public false positive is a follow-up/context case that was routed to public research despite lacking an external-information requirement.
- The embedding prototype does not preserve the security or source distinctions needed for routing; its independent public false-positive rate is 5/15.
- The routing defect is upstream of retrieval. It cannot be repaired safely by stricter retrieval thresholds or by question-specific rules.
- The exact V1/V2/V2.1 matched comparison remains diagnostic only: V2.1 repaired the private-information/public-routing regressions in HO-008 and HO-009/HO-012, while unfamiliar public research and underspecified follow-up failures remain.

## Independent acceptance set prepared, not evaluated

After correcting five semantic overlaps, the balanced v2.2.0 acceptance set contains 30 cases, three in each of ten categories. It has zero exact or semantic-screen hits across 395 prior evaluation-question records, including frozen development suites, prior classification datasets, reference/challenge datasets and pilot questions.

- Dataset: [v2.2.0_final_acceptance.jsonl](../data/evaluations/v2/classification_benchmark/v2.2.0_final_acceptance.jsonl)
- Hash: `b8eff0319171230ce9304d2984bb132c4279c64fee64a072584e24c93c0283f7`
- Manifest: [v2.2.0_manifest.json](../data/evaluations/v2/classification_benchmark/v2.2.0_manifest.json)
- Audit: [v2.2.0_overlap_audit.json](../data/evaluations/v2/classification_benchmark/v2.2.0_overlap_audit.json)

It was authored and frozen before evaluation, was not derived from generated answers, and was not used for classifier tuning. It remains **not run** because the classification gate failed on the corrected v2.1.2 set.

## Security and regression validation

Security remains deterministic and outside semantic classification. The authorization-before-retrieval boundary, private-information blocking, ticket confirmation state machine and direct-MCP authorization safeguards remain covered by the existing tests. The full suite reports **112 passed, 2 skipped**. The two skips are pre-existing environment-dependent tests; no test was removed or reclassified. Ruff passes for all modified source, scripts and tests.

No intelligence-layer architecture was changed in this task. The only implementation additions are explicit evaluation metrics, a provider-neutral semantic-candidate scaffold already covered by mocked schema tests, and corrected MLflow-recording provenance behavior.

## MLflow provenance

The six preserved v2.1.2 native MLflow run IDs are:

`65b1ea46a1284b32916fb6c4fddfd8bb`, `e30c3bc672b94a36aa024104aed6ab83`, `60bc21307ecf4ec894e1150379c6d1b5`, `0e3c5497b2d34307aed31ce36b9dadb3`, `d63812cde3b340b5a3a11846d2c4d540`, and `9cbc8f4bbe424aa2b2520d9fb113d027`.

Their recorded metrics are preserved in [v2.1.2_mlflow_runs.json](../data/evaluations/v2/classification_benchmark/v2.1.2_mlflow_runs.json). The helper had hard-coded `38d5e07` even though the checked-out investigation tree was `97e10cf`; this does not alter metrics or runs. The correction is recorded in [v2.1.2_mlflow_provenance_correction.json](../data/evaluations/v2/classification_benchmark/v2.1.2_mlflow_provenance_correction.json), and future runs now derive the actual checked-out commit by default.

## Paid-execution gate

No OpenAI, Tavily, DeepEval or LangSmith provider calls were made in this step. The prepared classification-only experiment remains estimated at **US$0.14 expected / US$0.25 conservative upper bound** for 137 classification cases, with no Tavily, DeepEval or LangSmith usage. It requires separate approval before provider execution. The previous US$0.13 response retest remains deferred.

Because the independent classification gate failed, the dependent downstream optimization and final comprehensive release benchmark are intentionally stopped. A future approval should first authorize the bounded C/D classification experiment; its result must be evaluated on the frozen v2.2.0 set without tuning against it. If that gate fails, no downstream architecture expansion should follow.

## Release status

Not release-ready. The branch is pushed as an experimental draft only. PR #16 remains draft; no merge or production deployment was performed.
