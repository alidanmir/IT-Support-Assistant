# Evaluation and benchmark methodology

The 50-scenario JSONL corpus covers internal policy, troubleshooting, ticket
authorization, privacy, web fallback, injection resistance, freshness, and MCP
failure handling. `scripts/evaluate.py` reports answer relevancy, faithfulness,
contextual precision/recall, answer correctness, abstention correctness, plus
deterministic privacy, citation, routing, and authorization checks.

The benchmark compares three fixed approaches: traditional local-only RAG,
always-web RAG, and agentic corrective RAG. Each record includes the answer,
contexts, web-use flag, latency, token estimate, cost estimate, metrics, and
configuration. The default is offline and reproducible. A limited live pilot
requires explicit `--live-pilot` and an approved, non-compromised credential;
the full paid benchmark is intentionally not run.

DeepEval support is optional. Install `requirements-evaluation.txt` in an
evaluation-only environment and use the adapter in `src/evaluation.py`; serving
does not import or require DeepEval.

The Intelligence Layer V2 held-out intent benchmark is separate from the
50-scenario answer benchmark. Run `python scripts/evaluate_intent.py` for its
deterministic routing, privacy-boundary, and unnecessary-public-retrieval
metrics. Local experiment metadata can be recorded with
`python scripts/track_experiment.py --metrics data/evaluations/heldout_intent_results.json`.
MLflow is optional and local-only; when unavailable the tracker writes an
equivalent JSONL record and does not alter serving dependencies.

Use `python scripts/prepare_live_manifest.py --limit 25` to prepare a current
corpus subset for review. It explicitly reports that the historical original 25
were not recovered. Live provider execution and DeepEval judge calls require
explicit budget approval.

The comprehensive V2.1 freeze and release assessment is documented in
`docs/V2_RELEASE_VALIDATION.md`. Reproduce its 220-case dataset with
`python scripts/build_evaluation_suites.py`; hashes are recorded in
`data/evaluations/v2/manifest.json`. The frozen live and multi-turn suites are
manifests only until provider budget approval is granted.
