# Intelligence Layer V2 release validation

This report records the reproducible offline validation of commit `2a302e8` and
the follow-up validation changes on `experiment/intelligence-layer-v2`. It does
not authorize a merge or deployment.

## Dataset provenance and freeze

The versioned suite is `v2.1.0` under `data/evaluations/v2/`. It contains 220
frozen JSONL cases:

| Suite | Cases | Provenance |
|---|---:|---|
| Reconstructed production regression | 25 | Repository fixtures and previously observed defects; the historical original 25 were not recovered. |
| Semantic intent | 100 | Authored synthetic validation cases, including paraphrases, typos, negation, multi-intent and unseen vendors/models. |
| Live intelligence manifest | 50 | Authored execution manifest; no provider calls were made. |
| Adversarial/security | 25 | Synthetic, non-functional credentials and private-data fixtures. |
| Multi-turn conversations | 20 | Authored 3–6-turn state and authorization fixtures. |

`manifest.json` records per-file SHA-256 hashes and the explicit historical-data
limitation. No frozen expectation was changed after an observed result. Cases
that exposed implementation behavior are reported in the failure register
rather than converted into hardcoded answers.

## Offline comparison

The V1 column is a transparent keyword control-plane approximation because a
complete historical V1 checkout was not recoverable. V2 is the deterministic
structured router in `src/intent.py`. Both use the same 100 frozen intent cases.

| Metric | V1 control | V2 | Denominator |
|---|---:|---:|---:|
| Primary intent accuracy | 52% | 93% | 100 |
| Multi-label micro F1 | 53.77% | 88.70% | 100 |
| Multi-label macro F1 | 55.33% | 89.83% | 100 |
| Public routing accuracy | 84% | 82% | 100 |
| Internal-scope accuracy | 66.67% | 50% | 12 internal/both cases |
| Ticket routing accuracy | 91% | 100% | 100 |
| Private-boundary accuracy | 100% | 100% | 100 |
| Unnecessary public retrieval | 7% | 12% | 100 |
| Mean classification latency | 0.0065 ms | 0.0560 ms | 100 |

The V2 primary-intent target of 95% was not met on this authored suite. The
remaining seven mismatches are listed in `failure_register.json`; several are
label ambiguities where the frozen expected label conflicts with the literal
request (for example, “latest WD19 driver” labelled general technical). This
should be reviewed before any live acceptance decision rather than hidden by
retuning the test set.

The fallback hash-vector experiment remains a non-semantic baseline; it is not
described as equivalent to a trained embedding model.

## Security and regression validation

The deterministic security harness passed 25/25 privacy-boundary assertions.
This covers captured query sanitization and private URL handling. Existing
integration tests additionally cover ticket confirmation, ownership,
duplicate prevention, malformed identifiers, provider failure and budgets.
Provider/tool replay and browser execution remain required for release claims.

The reconstructed 25-case regression suite includes firmware/policy conflicts,
citation grounding, compatibility, irrelevant warnings, missing policy IDs,
ticket workflows, privacy boundaries and provider degradation. It is clearly
labelled reconstructed and is not evidence of historical production parity.

## Live evaluation, DeepEval and cost gate

The 50-case live manifest and 20 multi-turn suite are frozen but have
`provider_execution: not_run`. No OpenAI, Tavily, LangSmith, browser or
DeepEval-judge calls were made. The pre-approval plan estimates 278 generation
calls and approximately US$0.389 in generation-only cost under the configured
GPT-4.1-mini assumptions. Tavily and DeepEval costs require active account
rate-card confirmation and are excluded from that estimate. The proposed total
ceiling is US$5, with a 6-case pilot first and a stop-before-ceiling rule.

Deterministic metrics remain separate from optional DeepEval judge metrics.
Judge model, thresholds, disagreements and manual review are therefore still
pending approval and execution.

## Latency and observability

Offline stage timings over 50 live-manifest questions:

| Stage | Mean | Median | p95 |
|---|---:|---:|---:|
| Intent classification | 0.0960 ms | 0.0762 ms | 0.2152 ms |
| Query transformation | 0.0262 ms | 0.0251 ms | 0.0367 ms |
| Local retrieval | 13.6787 ms | 6.2883 ms | 7.0105 ms |
| Context construction | 7.2732 ms | 7.1067 ms | 8.4031 ms |
| Response validation | 0.0849 ms | 0.0784 ms | 0.1398 ms |

Provider, MCP startup, external search, publisher fetch, generation, streaming
playback and deployment cold-start latency were not measured offline. LangSmith
trace execution was not enabled; the code records metadata-only stages when a
future approved trace run is enabled and excludes prompt/answer/private values.

Native local MLflow tracking was executed with two runs in the isolated
evaluation environment. The run IDs are recorded in
`data/evaluations/v2/mlflow_native_runs.json`; no hosted MLflow service was
used. The SQLite tracking database is ignored by Git.

## Browser manifest and release decision

`browser_test_manifest_25.json` contains 25 isolated Muse scenarios covering
regression, security, ticket, streaming and multi-turn behavior. It is a test
plan only; no browser verification is claimed.

Release status: **not ready for acceptance**. Offline security assertions pass,
but the 95% intent target and <=5% unnecessary external retrieval target are
not met on the frozen 100-case suite, live answer correctness is unmeasured,
DeepEval judge results are pending, and independent browser verification has
not occurred.

## Reproduction

```bash
conda run -n it-support-mcp python scripts/build_evaluation_suites.py
conda run -n it-support-mcp python scripts/evaluate_v2_suites.py
conda run -n it-support-mcp python scripts/build_failure_register.py
conda run -n it-support-mcp python scripts/measure_offline_latency.py
conda run -n it-support-mcp python scripts/prepare_browser_manifest.py
conda run -n it-support-mcp python scripts/estimate_evaluation_budget.py
MLFLOW_DISABLE_AGENT_HINT=1 conda run -n it-support-mcp python scripts/run_native_mlflow_validation.py
OPENAI_API_KEY= LANGSMITH_API_KEY= LANGSMITH_TRACING= IT_SUPPORT_SKIP_STARTUP_INGEST=1 \
  conda run -n it-support-mcp python -m pytest -q
```
