# V2.2 live classification experiment

## Decision

The approved classification-only experiment completed, but the classification gate still **fails**. No semantic candidate is integrated and no retrieval, evidence, ranking, context or generation optimization was started. PR #16 remains draft; nothing was merged or deployed.

The development-only selection froze candidate A (the existing deterministic classifier) before either acceptance set was evaluated. Ranking was A, D, C, B by primary accuracy, then required-public recall, clarification accuracy and lower unnecessary-public rate. The selected candidate is not a semantic improvement; it is the existing baseline. No acceptance data was used for selection or tuning.

## Results

| Split / candidate | Primary accuracy | Macro F1 | Required-public recall | Unnecessary public | Clarification accuracy |
|---|---:|---:|---:|---:|---:|
| Development A | 89.00% | 88.995% | 31/42 = 73.810% | 8/58 = 13.793% | 90.00% |
| Development B | 33.00% | 24.906% | 22/42 = 52.381% | 21/58 = 36.207% | 85.00% |
| Development C | 73.00% | 74.109% | 34/42 = 80.952% | 5/58 = 8.621% | 47.00% |
| Development D | 85.00% | 80.744% | 37/42 = 88.095% | 2/58 = 3.448% | 73.00% |
| v2.1.2 A | 40.00% | 35.872% | 2/10 = 20.00% | 1/15 = 6.667% | 60.00% |
| v2.1.2 B | 20.00% | 12.190% | 3/10 = 30.00% | 5/15 = 33.333% | 72.00% |
| v2.1.2 C | 64.00% | 54.231% | 9/10 = 90.00% | 1/15 = 6.667% | 88.00% |
| v2.1.2 D | 68.00% | 48.139% | 6/10 = 60.00% | 1/15 = 6.667% | 88.00% |
| Balanced v2.2.0 A | 36.667% | 31.939% | 2/10 = 20.00% | 2/20 = 10.00% | 53.333% |
| Balanced v2.2.0 B | 23.333% | 18.571% | 5/10 = 50.00% | 8/20 = 40.00% | 66.667% |
| Balanced v2.2.0 C | 66.667% | 57.667% | 7/10 = 70.00% | 3/20 = 15.00% | 83.333% |
| Balanced v2.2.0 D | 63.333% | 56.621% | 6/10 = 60.00% | 2/20 = 10.00% | 90.00% |

The balanced acceptance results are below the previously defined classification gate. C and D improve on A’s balanced primary accuracy, but neither reaches the required acceptance level, and D’s independent v2.1.2 result is only 68%. The result does not justify integration or downstream architecture work.

## Public-routing confusion matrices

Matrices are `(TP, FP, TN, FN)`; required-public recall uses `TP/(TP+FN)` and unnecessary public uses `FP/(FP+TN)`.

| Split | A | B | C | D |
|---|---|---|---|---|
| v2.1.2 / 25 | (2, 1, 14, 8) | (3, 5, 10, 7) | (9, 1, 14, 1) | (6, 1, 14, 4) |
| v2.2.0 / 30 | (2, 2, 18, 8) | (5, 8, 12, 5) | (7, 3, 17, 3) | (6, 2, 18, 4) |

Complete multiclass confusion matrices and per-intent precision, recall and F1 are in [the final result artifact](../data/evaluations/v2/classification_benchmark/v2.2.0_live_classification_results_final_repaired.json). The frozen datasets were not changed.

## Hybrid escalation effectiveness

On the balanced set, deterministic routing had 23 cases with at least one error. Hybrid escalated 20 of them, fixed 7, missed 6 because they never triggered escalation, and worsened 1 previously correct case. On v2.1.2, deterministic had 17 errors; hybrid escalated 14, fixed 7, missed 5 without escalation, and worsened 1 case.

The exact per-split lists are in [v2.2.0_hybrid_escalation_analysis.json](../data/evaluations/v2/classification_benchmark/v2.2.0_hybrid_escalation_analysis.json). The recurring missed-escalation pattern is entity/generalization failure in otherwise “straightforward” questions; escalation logic therefore cannot repair the full problem. Security-sensitive cases remain outside semantic authorization and are covered independently by deterministic controls.

## Provider usage and MLflow

The actual cumulative OpenAI spend was **US$0.1949800**, including retries and the 13-case provider-error repair pass, within the US$0.25 cap. Remaining headroom was approximately US$0.05502. The confirmed GPT‑4.1 mini rate was US$0.40/M input and US$1.60/M output; see [pricing record](../data/evaluations/v2/classification_benchmark/v2.2.0_live_classification_pricing.json).

The final native MLflow runs are recorded in [v2.2.0_native_mlflow_runs_final_repaired.json](../data/evaluations/v2/classification_benchmark/v2.2.0_native_mlflow_runs_final_repaired.json). Run IDs:

`ccc903f5540a45ff934d441fa9b7f954`, `e99a6903798a45c5a9a01d6b5d844139`, `16b753c94c854af58456cb03a4746057`, `b08b9692bc1d483291fa8f128987aeba`, `6a17eee5b865410688b2b4169f309760`, `d65000b47fa64956a536e4b5dcbc7dc9`, `f88c629092854b36b7f5085b1770f5d8`, `adb568b3483947e9b4c841a66cd4c84c`, `4219111457144d6c9c075b18a1063f6c`, `285a3b3a3b8c45dcb2869dfd21da9d51`, `686c89b2978140aca900e27413ebf1b2`, `b7a0425cd3774a0eb336dc9eb9446eb2`, `3573c0f030ae43caa4421958977dec1f`, `cceb6c4ea7e1469ea0de5639c5364b2e`, `a05d1ea9b7d045c0895e3922698df947`, `96ce5b20457a43e1ba0ff8962dab4fba`.

The first base-environment recording was JSONL fallback because MLflow was unavailable there; it is preserved but not treated as native MLflow. The final metrics were re-recorded in the existing isolated MLflow environment.

## Security and tests

Security-focused tests: **43 passed**. The complete automated suite: **112 passed, 2 skipped**. The two skips are the existing environment-dependent MCP tests. No Tavily, DeepEval, LangSmith or answer-generation calls were made. Existing authorization, privacy, ticket confirmation, duplicate prevention and direct-MCP safeguards remain unchanged and passing.

## Case-level failure artifacts

The final result artifact contains actual structured outputs, token usage, latency, retries, provider errors, escalation decisions and case-level predictions for all four candidates. The previously frozen v2.1.2 dataset and the v2.2.0 balanced dataset remain unchanged. The provider-error repair was limited to truncated JSON completion and did not inspect or tune against acceptance outcomes.

Release status remains **blocked**. Stop here; do not introduce keyword rules, integrate C/D, or begin dependent retrieval/evidence/context optimization without a new approved experiment.
