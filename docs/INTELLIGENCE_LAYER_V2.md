# Intelligence Layer V2

This branch is an experiment based on the verified production snapshot
`ea14d6f146dcf978c6adc039903b45c240f3a301` (`origin/main`). It preserves the
single-agent FastAPI architecture and all six MCP tools.

## Phase 0 audit

The request lifecycle is:

1. FastAPI authenticates an anonymous session, applies body/rate/token limits,
   bounds conversation history, and fits the model prompt.
2. `src/agent.py` classifies the request, performs backend-controlled
   corrective retrieval, and invokes the model with the existing tool schemas.
3. MCP stdio calls execute `search_docs`, `read_document`, `web_search`,
   `fetch_page`, `create_dock_ticket`, and `get_ticket` through
   `src/mcp_runtime.py`; local fallbacks preserve degraded operation.
4. The response is reconciled against retrieved page/URL provenance, validated,
   stored as a compact human-facing turn, and returned through JSON or NDJSON
   streaming.
5. `RequestTrace` records stage timings, tool status, evidence grades, token
   usage, estimated cost, and degraded execution without recording prompts,
   completions, credentials, or private identifiers.

Before implementation, the local checkout was an older feature tip with two
untracked user files. Remote inspection found that `origin/main` contained the
later verified evidence-quality, PDF citation, context-budget, and streaming
repairs, so the experiment branch was based there. The existing local feature
baseline passed 35 tests and skipped 2. The verified snapshot initially could
not collect tests offline because importing the tokenizer attempted a network
download; that reproducibility defect is fixed in this branch.

## Implemented V2 changes

### Structured intent and query transformation

`src/intent.py` provides a deterministic, schema-shaped `IntentResult` with:

- multiple simultaneous intents and information requirements;
- entities for hardware, ticket IDs, and versions;
- internal/public source scope and temporal constraints;
- ticket, follow-up, private-information, ambiguous, compatibility, mixed, and
  policy-aware troubleshooting categories.

Public transformation performs a full privacy check first and then retains only
the independent technical requirement. Company policy text, ticket IDs,
credentials, and private identifiers are not sent to public search.

The layer is a control-plane aid, not an authorization boundary. Ticket
confirmation, ownership, duplicate prevention, privacy, and MCP execution stay
deterministic.

### Evidence grading

`src/routing.py` now reports relevance, completeness, freshness, source
authority, exact-entity applicability, consistency, source class, and whether
web fallback is justified. Publisher pages and official vendor excerpts are
distinguished from community/forum content and synthetic demonstration data.

### Response validation

`src/validation.py` detects material policy contradictions, irrelevant policy
warnings, unsupported compatibility claims, misleading freshness claims, and
ungrounded source references. A material failure uses the existing supported
extractive fallback; there is no unbounded retry loop and no LLM judge is used
as a security control.

### Reproducibility and experiments

- `src/demo_limits.py` uses a local token-counting approximation when tokenizer
  data is unavailable, so offline tests do not require network access.
- `scripts/evaluate_intent.py` evaluates the held-out dataset at
  `data/evaluations/heldout_intent.jsonl`.
- `scripts/retrieval_benchmark.py` compares the current hybrid retriever with
  a transparent lexical document baseline using `data/evaluations/retrieval_eval.jsonl`.
- `scripts/track_experiment.py` logs local MLflow runs when MLflow is installed;
  otherwise it records equivalent JSONL metadata. No hosted service is used.
- MLflow is evaluation-only and listed in `requirements-evaluation.txt`; it is
  not imported by production serving.

## Current offline measurements

The new held-out intent dataset contains 12 cases. The current deterministic
hybrid layer measured:

| Metric | Result |
|---|---:|
| Primary intent accuracy | 83.33% |
| Public-routing accuracy | 91.67% |
| Private-boundary accuracy | 100% |
| Unnecessary public retrieval | 0% |
| Lexical baseline Recall@5 / MRR@5 / nDCG@5 | 1.000 / 1.000 / 0.975 |
| Current hybrid Recall@5 / MRR@5 / nDCG@5 | 0.900 / 1.000 / 0.915 |
| Full automated suite | 92 passed, 2 skipped |

These are offline measurements on a small authored held-out set, not live
provider evaluation or independently verified ground truth.
The current hybrid index was not promoted as a retrieval improvement in this
small benchmark because the lexical document baseline had higher Recall@5 and
nDCG@5; this is an experiment result, not evidence that lexical retrieval is
generally superior on a larger corpus.

## Reproduction

```bash
conda run -n it-support-mcp python scripts/evaluate_intent.py
conda run -n it-support-mcp python scripts/retrieval_benchmark.py
conda run -n it-support-mcp python scripts/track_experiment.py \
  --metrics data/evaluations/heldout_intent_results.json \
  --param phase=1 --param strategy=deterministic_hybrid
OPENAI_API_KEY= LANGSMITH_API_KEY= LANGSMITH_TRACING= \
  IT_SUPPORT_SKIP_STARTUP_INGEST=1 \
  conda run -n it-support-mcp python -m pytest -q
conda run -n it-support-mcp python -m ruff check src tests scripts backend
```

The evaluation environment is intentionally separate. DeepEval remains
optional and is not required for serving. Live provider and browser timings
were not rerun in this phase, so no production latency improvement is claimed.

## Known limitations

- Intent classification is deterministic and domain-tuned; it is not a trained
  semantic model and needs a larger labelled set before claiming the 95% target.
- Retrieval experiments remain bounded by the small authored corpus and the
  existing fallback embedding index; no paid embedding comparison was run.
- External release evidence can establish a dated publisher candidate, but not
  global latest status or exact hardware/OS compatibility without publisher
  applicability evidence.
- LangSmith remains configurable and metadata-only; production tracing is not
  enabled by this branch.
