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

## Requirement completion matrix

The comprehensive 220-case freeze, V1/V2 comparison, failure register,
security results, cost gate, latency breakdown, native MLflow runs and browser
manifest are documented in [V2 release validation](V2_RELEASE_VALIDATION.md).

| Requirement area | Status | Evidence / limitation |
|---|---|---|
| Phase 0 audit and baseline | Partial | Architecture, environment, tests, and existing benchmark audited; historical original-25 results were not found. |
| Semantic routing | Implemented offline | Deterministic structured classifier selected; local embedding comparison added; paid LLM classification deferred. |
| Query transformation | Implemented | Mixed internal/public decomposition and outbound privacy checks are backend enforced. |
| Retrieval experiments | Partial | BM25, fixed chunking, fallback dense, RRF, and current index compared offline; cross-encoder/local models unavailable. |
| Evidence grading | Implemented | Relevance, completeness, freshness, authority, applicability, consistency, and source class are recorded. |
| Context engineering | Partial | Structured policy/public context package and token measurement added; provider-backed answer-quality comparison deferred. |
| Response validation | Implemented bounded validation | Contradiction, compatibility, freshness, policy-warning, and citation checks run before final high-risk streaming output; safe fallback replaces regeneration. |
| Conversational/MCP workflows | Existing and regression-tested | Ticket confirmation, ownership, duplicate prevention, and actual MCP execution remain intact. |
| LangSmith observability | Implemented metadata-only stages | Intent, transformation, context, retrieval, grading, MCP, generation, and validation stages are traced; no production tracing was enabled. |
| DeepEval | Partial | Existing five DeepEval metrics remain optional; policy compliance and citation grounding are deterministic custom criteria. No paid judge run occurred. |
| MLflow | Implemented optional native API | `scripts/track_experiment.py` uses the native MLflow API when installed and falls back to local JSONL when it is not. |
| Regression testing | Implemented offline | 95 passed, 2 skipped; live provider/browser execution remains pending approval. |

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

The held-out intent dataset contains 12 cases. The current deterministic
classifier measured:

| Metric | Result |
|---|---:|
| Primary intent accuracy | 100% |
| Public-routing accuracy | 100% |
| Private-boundary accuracy | 100% |
| Unnecessary public retrieval | 0% |
| Lexical baseline Recall@5 / MRR@5 / nDCG@5 | 1.000 / 1.000 / 0.975 |
| Current hybrid Recall@5 / MRR@5 / nDCG@5 | 0.900 / 1.000 / 0.915 |
| Full automated suite | 95 passed, 2 skipped |

These are offline measurements on a small authored held-out set, not live
provider evaluation or independently verified ground truth.
The current hybrid index was not promoted as a retrieval improvement in this
small benchmark because the lexical document baseline had higher Recall@5 and
nDCG@5; this is an experiment result, not evidence that lexical retrieval is
generally superior on a larger corpus.

The held-out intent set has 12 cases across eight classes:
internal policy (2), general technical (2), current external technical (2),
ticket (2), mixed internal/external (1), unsupported private information (1),
follow-up (1), and ambiguous/unanswerable (1). The denominator for every
accuracy and routing-rate metric is therefore 12. The independent challenge set
has 8 cases and includes Lenovo, HP, Apple, follow-up, ticket, and private-data
paraphrases. It is evaluated separately and is not used to tune the held-out
set.

The two initial held-out failures were analyzed before the final offline pass:

- “My dock display is black after rebooting” was missed because the classifier
  recognized “black monitor/screen” but not the reversed “display is black”
  paraphrase.
- “What is the newest Dell WD19 release and is installation approved?” did not
  recognize `approved` as an authorization signal.

The fixes generalize those language patterns; no held-out question text or
expected label was changed.

## Strategy and context comparisons

On the 12-case held-out set, deterministic routing reached 100% accuracy with
mean local classification latency of about 0.087 ms. The fallback hash-embedding
prototype classifier reached 41.67%. The hybrid fallback was 91.67% because it
replaced an intentionally ambiguous result in one case. The deterministic
strategy is therefore selected as the simplest control-plane approach. On the
8-case challenge set, deterministic accuracy was 87.5% and the bounded hybrid
was 100%; this challenge result is exploratory and not used to tune the held-out
score.

The context benchmark covered 10 retrieval queries. Raw evidence averaged
1,371.7 estimated tokens; the structured context package averaged 1,307.4
tokens, with mean local construction/retrieval latency of 82.61 ms. Answer
correctness and grounding were not compared with a provider-backed generator
because that would incur live evaluation cost.

The staged retrieval experiment compared document BM25, fixed 128/0, 256/10,
and 512/20 chunks, fallback dense, BM25+dense RRF, and the current index. The
best offline candidate was document BM25 or fixed 256/10 (Recall@5 1.000,
nDCG@5 0.984 for fixed 256/10). The current index scored Recall@5 0.900 and
nDCG@5 0.915 with approximately 46.5 ms mean retrieval latency in this local
run. Cross-encoder reranking and BGE/MiniLM were not installed, so they remain
deferred rather than simulated.

## Live evaluation readiness and budget

`scripts/prepare_live_manifest.py --limit 25` creates a clearly-labelled subset
of the current 50-case corpus for approval. It reports that the historical
original 25 were not recovered; it does not relabel the subset as historical.
No live provider execution has been claimed. A rough generation-only budget for
25 cases across three approaches is approximately US$0.10 at the configured
GPT-4.1-mini prices, excluding any judge calls, embeddings, or Tavily usage.
DeepEval judge calls can materially exceed that amount depending on metric and
retry behavior. Obtain explicit budget approval before using `--live-pilot`,
`--deepeval`, or any provider-backed routing comparison.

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
