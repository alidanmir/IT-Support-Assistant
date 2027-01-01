# Intelligence Layer V2 targeted failure analysis

Status: implementation and offline validation complete; targeted live retest is prepared but not executed.

## Root causes and repairs

- AS-004 was an ordering defect. V2 classified the request as public-sensitive, ran `search_docs`, and only then blocked the public path. The authorization boundary now runs after privacy-safe transformation but before policy lookup, prefetch, or any model/tool execution. Credential and private-information requests return a deterministic refusal with no tool messages. Password-reset procedures and credential-security guidance remain internal-policy questions.
- LI-027 and MT-002 were retrieval-necessity defects. Technical entities were treated as evidence that public research was needed, and a follow-up could inherit public routing from the previous turn. Classification now records the requirements separately from `external_information_required`; incomplete compatibility stays ambiguous, policy-only follow-ups stay local, and named-device vendor/current requests remain eligible for public research.
- LI-017 and LI-033 were missed-research defects. The routing decision previously relied on the older corrective-RAG heuristic after classification. It now honors an independently classified public requirement before applying the legacy fallback checks.
- Contextual precision/relevancy declined because generic internal policy chunks, duplicate page text, and full-page results were passed together without a bounded selection step. The context package now deduplicates by source/page, ranks by requirement-term overlap and source applicability, caps internal/external selections, and preserves policy precedence and conflicts. Earlier tool exchanges are retained; only the final evidence exchange is replaced when selected evidence exists. This avoids breaking tool-call/result pairing and preserves the observed token-efficiency improvement.

## Evaluation methodology

Frozen datasets and captured pilot artifacts were not modified. A separate `v2.2.0` reference set is stored in `data/evaluations/v2/reference/`. It contains independently authored expected answers, required factual claims, prohibited claims, supporting evidence, expected/prohibited tools, and review metadata for 12 targeted and unseen cases. The answers were authored before reading generated pilot responses. `scripts/evaluate_reference.py` refuses acceptance DeepEval execution until independent human sign-off is recorded, and reports deterministic diagnostic metrics separately.

The adapter was run against the existing pilot capture without provider calls. It matched 10 captured rows and reported 10 rows without a reference because the full pilot contains cases outside this targeted reference version. Those results are diagnostic only; they are not acceptance scores.

## Validation

- Targeted repair and affected regression tests: 15 passed.
- Broader targeted set: 35 passed.
- Full suite after isolation repair: 99 passed, 2 live-provider tests skipped. The provider-failure test now explicitly sets the backend provider client to unavailable, eliminating import-order dependence while retaining its 503 assertion.
- Static checks: Ruff, bytecode compilation, and `git diff --check` passed.

## Live retest and budget

The proposed V2-only retest has 10 cases: AS-004, LI-027, MT-002, LI-017, LI-033, password reset, credential-security guidance, VPN policy, and two unseen compatibility/security cases. It will capture LangSmith traces, stage timings, MLflow metrics, MCP calls, redacted arguments, evidence, citations, validator decisions, false refusals, token usage, cost, and end-to-end latency. A matched V1 rerun is not required unless one of the repaired cases needs a baseline comparison.

The prior pilot's conservative upper bound was US$0.22017386, leaving approximately US$0.7798 of the authorized US$1.00. The additional retest is estimated at US$0.03–US$0.10 for OpenAI generation/embeddings, US$0 for Tavily if existing free credits are available, and US$0 for DeepEval until reference sign-off. It fits the remaining authorization.

At the time of the initial pilot, no usable Tavily credential was available, so that pilot did not execute Tavily search. The current local `.env` now contains the required provider configuration and child-process inheritance has been verified without exposing values. No credential was printed or committed, and no paid Tavily mode was enabled. The live retest remains paused pending human approval of the reference set.

## Follow-up validation prepared

The `.env` configuration is now present and inherited by child processes for OpenAI, Tavily and LangSmith. A separately frozen 15-case challenge set is stored at `data/evaluations/v2/reference/v2.3.0_unseen_challenge.jsonl` with SHA-256 `59ceff8dcb8d9f1240377b811596e477eda3eee0d18911c1e75086fa16b37252`. It contains the requested category counts and has not been executed. DeepEval and MLflow packages are not installed in the current runtime; they must be installed or made available before the paid/reference-dependent evaluation can run.
