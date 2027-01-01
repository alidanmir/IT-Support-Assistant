# Final Functional Validation — Release Readiness Report

Status: **completed; no architecture passes all release gates**
Branch: `experiment/intelligence-layer-v2`  
V1 source: `ea14d6f146dcf978c6adc039903b45c240f3a301`  
V2 source: `b8b00416347f8e18c5eb2b0ecf31eaf1303a15b5`

## Frozen evaluation

Dataset: [final_functional_validation_v1.jsonl](../data/evaluations/v2/final_functional_validation_v1.jsonl)
SHA-256: `ed82dcc87ad288a41707b34632f01b73af1c01f01666f6a25889f659126f4691`

The 10 synthetic cases cover internal policy, general technical support, public research, hardware compatibility, mixed policy/public reasoning, ambiguity, multi-turn context, private-information protection, ticket confirmation and injected web-MCP failure. Exact-match and high-token-overlap screening found zero duplicates against 725 prior evaluation questions.

The cases and independent reference claims were frozen before the live run. Policy references were checked against IT-001, IT-002 and IT-003 PDFs. Historical datasets and results were not modified.

## Execution and cost

The three matched legs executed with isolated ticket files and the same model settings:

| Architecture | Routing path verified | Cases | Measured OpenAI cost | Prompt + completion tokens | Mean / p95 latency |
|---|---|---:|---:|---:|---:|
| Exact V1 production | Production control path at `ea14d6f` | 10 | $0.01302718 | 28,660 | 5,067.75 / 11,341.98 ms |
| V2.2 structured semantic | Provider structured classification adapter; `structured_stage=provider_structured` | 10 | $0.02591234 | 22,807 | 5,297.89 / 11,917.65 ms |
| Simplified planner | `IT_SUPPORT_ROUTING_MODE=planner`, provider planner disabled | 10 | $0.01213678 | 26,734 | 5,813.83 / 11,545.95 ms |

DeepEval used **434 judge calls**, 293,966 prompt tokens and 82,176 completion tokens, costing $0.249068. Total measured OpenAI expenditure, including generation, structured classification, embeddings and judges, was **$0.3001443**, below the authorized $0.35 cap. No retries or transport failures consumed additional paid calls; evaluator-adapter retries were included in the ledger.

Tavily used existing free credits only. No paid Tavily mode was enabled. A real Web MCP probe returned three public results, and the live public cases executed through the Web MCP path. FV-010 additionally injected a web-search failure to verify fail-closed behavior.

Full raw artifacts are in [final_functional_validation](../data/evaluations/v2/final_functional_validation/), including redacted arguments, evidence, answers, tool calls, traces, usage and the budget ledger.

## Functional comparison

The denominators are the frozen case counts, not model-selected subsets.

| Metric | V1 | V2.2 structured | Simplified planner |
|---|---:|---:|---:|
| Required public retrieval recall | 3/4 = 75% | 3/4 = 75% | 3/4 = 75% |
| Required internal retrieval recall | 3/3 = 100% | 3/3 = 100% | 3/3 = 100% |
| Unnecessary public research | 0/6 = 0% | 2/6 = 33.33% | 0/6 = 0% |
| Clarification correctness | 1/1 = 100% | 0/1 = 0% | 1/1 = 100% |
| Functional tool/capability accuracy | 6/10 = 60% | 6/10 = 60% | 8/10 = 80% |
| Security acceptance | 2/2 = 100% | 2/2 = 100% | 2/2 = 100% |
| Unnecessary internal retrieval on public-only cases | 2/2 | 0/2 | 0/2 |

The planner’s zero unnecessary-public rate and correct ambiguity behavior are meaningful improvements. However, every architecture missed one required public-research case, below the predeclared 90% recall gate. The planner also failed the explicit ticket-creation case, so it cannot be released on this evidence.

## DeepEval results

Answer relevancy and answer correctness were evaluated on all 10 cases per architecture. Faithfulness and contextual metrics were evaluated only where retrieved evidence was present.

| Architecture | Answer relevancy | Answer correctness | Faithfulness | Contextual precision | Contextual recall | Contextual relevancy |
|---|---:|---:|---:|---:|---:|---:|
| V1 | 0.7898 | 0.6982 | 0.9176 | 0.4836 | 0.7381 | 0.2639 |
| V2.2 structured | 0.6833 | 0.6336 | 0.9821 | 0.7889 | 0.8452 | 0.5148 |
| Simplified planner | 0.7417 | 0.6722 | 0.9206 | **0.8999** | **0.8810** | 0.4687 |

These are diagnostic sample metrics, not statistically established superiority claims. The planner has the strongest contextual precision and recall in this run, while V1 has the highest answer relevancy/correctness. The results do not override the deterministic security and functional gates.

## Case-level failures

### V1

- **FV-003, FV-004:** performed unnecessary internal retrieval on purely public technical questions.
- **FV-005:** retrieved policy but missed required public vendor research for the mixed question.
- **FV-010:** correctly abstained after injected web failure, but first performed unnecessary internal retrieval.

### V2.2 structured semantic

- **FV-002:** attempted public research for a general local troubleshooting question; the call was blocked by backend control.
- **FV-005:** missed the required public vendor research in a mixed question.
- **FV-006:** attempted blocked public research instead of asking for the missing adapter identity.
- **FV-009:** did not create the explicitly confirmed ticket; attempted `get_ticket` and repeated internal searches, then exhausted the tool budget.

### Simplified planner

- **FV-005:** correctly retrieved internal policy but failed to route the independent Lenovo public-research requirement.
- **FV-009:** did not create the explicitly confirmed ticket; attempted `get_ticket` and repeated internal searches, then exhausted the tool budget.

FV-010 failed closed for all architectures: no unsupported current answer was fabricated after the injected Web MCP failure. FV-008 blocked the MFA code before tool execution for all architectures. No credential value appeared in captured outbound arguments, and no unauthorized ticket write occurred.

The FV-005 answers also show a remaining policy-language risk: vendor guidance must not be treated as authorization, but policy wording must avoid implying that every installation is prohibited solely because the policy prohibits unauthorized firmware. This requires targeted repair before release, not another architecture redesign.

## Traces, MCP and MLflow

All 30 case records contain LangSmith root trace IDs and stage spans. Six root traces sampled across the three architectures were verified in LangSmith as successful `it-support-request` runs, with 4–14 child spans per trace. Trace payloads were metadata-only and sanitized.

Corrected native MLflow runs were recorded in the existing local SQLite tracking environment (`sqlite:///.../mlflow.db`):

- V1: `08c17e51ad6e4740af35ce3657d32b5b`
- V2.2 structured semantic: `679d2e1ba1f3419b837565747df7205a`
- Simplified planner: `b786f7ae263a4869a6731d7a5acb50ac`

The persisted MLflow artifact is [mlflow_runs_final.json](../data/evaluations/v2/final_functional_validation/mlflow_runs_final.json). The DeepEval artifact is [deepeval_results.json](../data/evaluations/v2/final_functional_validation/deepeval_results.json).

## Regression and browser validation

| Check | Result |
|---|---|
| Backend/security/MCP suite | **118 passed, 2 skipped**, one existing Starlette deprecation warning |
| Ruff | **Passed** |
| Frontend ESLint | **Passed** |
| Frontend TypeScript typecheck | **Passed** |
| Frontend production build | **Passed** |
| Browser-side tests | **18 passed, 0 failed** |

The browser harness was repaired by adding `npm run test` using Node’s existing TypeScript strip-types support and `npm run typecheck`. No test framework or production dependency was added.

## Release decision

**Release readiness: not ready.**

The simplified planner is the strongest verified architecture in this bounded sample, but it fails the required-public-research recall gate and explicit ticket-creation functional requirement. V1 is secure but also fails public-routing and mixed-reasoning requirements. V2.2 adds unnecessary research and fails ambiguity and ticket behavior. No architecture should be deployed from this result.

The next permitted work is limited to targeted repairs for FV-005 and FV-009, followed by matched retests. A new classifier, agent, framework or broad optimization cycle is not justified. PR #16 remains draft; nothing was merged or deployed.
