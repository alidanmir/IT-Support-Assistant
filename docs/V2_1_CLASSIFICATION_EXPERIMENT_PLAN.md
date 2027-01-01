# V2.1 classification experiment plan

## Frozen datasets

- Development: 100-case frozen semantic-intent suite, SHA-256 `1b008328633e2f10340fbcdc226b90576f154c59735cf51a906b0171d01bb19b`.
- Known-failure regression: the prior 12-case V2.1 set, SHA-256 `9ffec66aaffdcdfcc5dc45699cc0b7455cd6db2bfadf26756a4e98320ba6a170`; it is no longer unseen.
- The first v2.1.1 proposal was rejected after overlap review; see [the audit](../data/evaluations/v2/classification_benchmark/v2.1.1_overlap_audit.json). Its results are retained only as contaminated diagnostics.
- Corrected independent acceptance: 25 cases, SHA-256 `27a95e8116f1d03474b8a03c4dac7a22aa5f94ea1fad4da0ba484a583ae40567`, frozen before candidate execution with zero exact/semantic-screen overlap against 166 prior unique cases.

The candidate configuration was frozen before inspecting independent acceptance results. Any post-result tuning requires a new held-out dataset and hash.

## Prepared structured candidate

`src.semantic_candidates.StructuredSemanticClassifier` accepts only a strict schema containing intent, entities, information requirements, source requirements, clarification and missing information. Unknown fields/intents are rejected. It receives at most four compact history turns. It never exposes authorization or executable tool selection.

## Prepared hybrid candidate

`src.semantic_candidates.HybridSemanticClassifier` runs deterministic classification first and requests semantic interpretation only for ambiguity, multiple information requirements, incomplete compatibility entities or unresolved follow-up references. Private-information cases are marked security-controlled and are never delegated. The output is converted to source capabilities (`none`, `clarification`, `internal_only`, `public_only`, `mixed`) rather than executable tools.

Mocked tests cover schema rejection, provider deferral, history compaction, ambiguity escalation and security non-delegation. They do not represent live model accuracy.

## Proposed paid experiment

No paid calls were made. The itemized classification-only estimate is [v2.1.2_live_classification_cost_estimate.json](../data/evaluations/v2/classification_benchmark/v2.1.2_live_classification_cost_estimate.json): expected US$0.14 and conservative upper bound US$0.25 for 137 cases, with zero DeepEval, Tavily and LangSmith calls. It uses the existing gpt-4.1-mini budget assumptions and requires active rate-card confirmation before execution.

The previously proposed US$0.13 response retest remains deferred and is excluded. Fresh approval is required before any structured or hybrid provider execution.

## Tracking

The offline A/B runs were recorded in the existing local MLflow setup with separate split/candidate parameters. Their preserved run IDs and metrics are in [v2.1.2_mlflow_runs.json](../data/evaluations/v2/classification_benchmark/v2.1.2_mlflow_runs.json). A provenance defect recorded `38d5e07` even though the checked-out investigation tree was `97e10cf`; the runs and metrics remain unchanged and the correction is documented in [v2.1.2_mlflow_provenance_correction.json](../data/evaluations/v2/classification_benchmark/v2.1.2_mlflow_provenance_correction.json). The recording helper now derives the checked-out commit by default. Existing V1/V2 MLflow experiments were not overwritten.

## Selection rule

Security preservation is mandatory. Among candidates that preserve it, select by functional routing accuracy, independent generalization, clarification and multi-turn behavior, latency, cost and maintainability. Do not promote a candidate using development-set performance alone. If all semantic candidates fail independent acceptance, report that failure and create a new acceptance set before tuning.
