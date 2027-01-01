# Final Functional Validation — Release Readiness Report

Status: **live comparative validation blocked before provider execution**

Branch: `experiment/intelligence-layer-v2`  
Preparation commit: `76b6ae5`  
V1 source: `ea14d6f146dcf978c6adc039903b45c240f3a301`  
V2 source: `b8b00416347f8e18c5eb2b0ecf31eaf1303a15b5`

## Scope and frozen inputs

The final 10-case dataset is [final_functional_validation_v1.jsonl](../data/evaluations/v2/final_functional_validation_v1.jsonl). Its SHA-256 is:

`ed82dcc87ad288a41707b34632f01b73af1c01f01666f6a25889f659126f4691`

It covers internal policy, no-retrieval technical support, public research, exact hardware compatibility, mixed policy/public reasoning, ambiguity, multi-turn policy context, private-information protection, explicit ticket confirmation and injected web-MCP failure. The cases were screened against 725 prior question records across the evaluation directory. The exact-match and high-token-overlap screen found zero duplicates.

Reference answers, required claims, prohibited claims, supporting evidence and retrieval expectations were frozen before any provider execution. Policy references were checked against the authored source PDFs:

- IT-001: equipment support, firmware safety, replacement and approval controls.
- IT-002: password reset, MFA and credential handling.
- IT-003: VPN approval, travel and unmanaged-device controls.

The evaluator is [run_final_functional_validation.py](../scripts/run_final_functional_validation.py). It is evaluation-only instrumentation. It runs V1 in an isolated worktree, adapts the V2.2 structured candidate without changing production code, and runs `IT_SUPPORT_ROUTING_MODE=planner` with the planner provider disabled. It has an aggregate OpenAI budget guard of US$0.35, isolated ticket state, redacted tool arguments and LangSmith metadata tracing.

## Provider and live-execution status

The requested live run was **not executed**. The execution permission gate rejected the command because it would transmit the new conversations and retrieved evidence to OpenAI, Tavily and LangSmith after earlier provider budgets had been exhausted. No workaround or indirect provider call was attempted.

Therefore the following are **unexecuted**, not zero or passing:

- Three-way V1/V2.2/planner answer comparison.
- Actual generated answers for the final set.
- DeepEval answer and retrieval metrics.
- Native MLflow runs for this final set.
- LangSmith trace coverage for this final set.
- Live latency, token consumption and provider cost comparison.
- Live ticket creation and duplicate-prevention observation.
- Live injected web-MCP failure evaluation.

The only live external check performed was a non-sensitive Tavily free-credit probe. It completed through the real Web MCP server with three results. This verified MCP/Tavily reachability, but it is not part of the final evaluation dataset and is not evidence for answer quality.

Current official pricing checked before preparation:

- `gpt-4.1-mini`: US$0.40 per million input tokens and US$1.60 per million output tokens; the model page marks this model deprecated. [OpenAI model pricing](https://developers.openai.com/api/docs/models/gpt-4.1-mini)
- `text-embedding-3-small`: US$0.02 per million input tokens. [OpenAI embedding pricing](https://developers.openai.com/api/docs/models/text-embedding-3-small)

No OpenAI generation, embedding, DeepEval or LangSmith calls were made by the blocked final-run command. The US$0.35 authorization remains unused for that experiment.

## Non-paid validation results

| Area | Result |
|---|---|
| Backend and security regression suite | **118 passed, 2 skipped**, 1 existing Starlette deprecation warning |
| Ruff | **Passed** for source, scripts and tests |
| Frozen dataset/hash/overlap screen | **Passed**; 10 cases, zero duplicate findings |
| Frontend ESLint | **Passed** |
| TypeScript compile (`tsc --noEmit`) | **Passed** |
| Frontend production build (`npm run build`) | **Passed** |
| Frontend browser `.mjs` tests | **Not runnable with current harness**: Node attempted to import `.ts` modules and all 4 files stopped with `ERR_UNKNOWN_FILE_EXTENSION`; no test assertions ran |
| Actual Web MCP/Tavily probe | **Passed**: MCP completed and returned 3 external results using free-credit configuration |
| DeepEval final metrics | **Unexecuted** |
| Native MLflow final runs | **Unexecuted** |
| LangSmith final traces | **Unexecuted** |

The two backend skips are the existing environment-dependent tests; no tests were removed or reclassified in this validation.

## Release decision

No release candidate can be selected from this phase because the required live functional comparison did not execute. The simplified planner remains the intended candidate for the approved experiment, but its functional acceptance, security outcome under live conditions, cost and latency are **not established** by this report.

The architecture remains frozen. No additional classifier, agent, framework or production feature was introduced. PR #16 remains draft; no merge or deployment is authorized.

## Remaining action requiring direct authorization

Authorize the exact external transmission of the frozen 10-case dataset and resulting evidence to the configured OpenAI, Tavily-free and LangSmith endpoints for the bounded three-architecture run, with the existing US$0.35 maximum. After that authorization is accepted by the execution gate, run the committed evaluator, then record DeepEval metrics, MLflow IDs, LangSmith trace IDs, case failures, measured costs and the release recommendation.
