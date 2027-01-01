# Targeted repair report

## Scope and historical evaluation

This repair proceeds from commit `26c748a` on `experiment/intelligence-layer-v2`. The historical final-validation artifacts and datasets are unchanged.

The evaluated simplified leg was the code path selected by `IT_SUPPORT_ROUTING_MODE=planner` with `IT_SUPPORT_PLANNER_PROVIDER=0`. `support_chat()` called `plan_retrieval()`, which called `lightweight_retrieval_plan()` and did not call `OpenAIRetrievalPlanner`. Semantic reasoning in that evaluated leg was therefore deterministic, cue-based source-need planning; the response model remained provider-backed, while MCP authorization, retrieval control, confirmation, sanitization and evidence grading remained deterministic. The provider planner was disabled because the simplified production candidate specified the safe offline default, and the final comparison explicitly measured that configuration. The historical result must therefore be read as “deterministic planner + provider-backed generation,” not “provider-backed planner.” This matches the intended production configuration documented by the candidate: planner routing with provider planning disabled unless explicitly enabled later.

## Repairs

FV-005 failed at the first planning boundary. `BIOS` and firmware were public technical concepts in the public cue set but not in the technical cue set used by the conjunction, so an internal-policy cue suppressed the independent public requirement. The repair adds generalized firmware/driver/BIOS technical cues; it does not add a Lenovo or frozen-question rule. Internal prefetch and public fallback remain separate and share the existing budget, sanitization, MCP authorization and evidence grading path.

The response instruction and retrieved-policy guard now distinguish “do not install unauthorized firmware or bypass security controls” from a blanket prohibition on all firmware installation. Blanket model wording is corrected only when it appears; already-correct policy wording remains unchanged. The answer must still obtain applicable IT authorization before a managed-device change.

FV-009 failed before authorization because the frozen `Yes—please create...` confirmation did not match the strict confirmation grammar. The repair normalizes typographic dashes, extracts a complete payload only from user-authored history, validates it with the existing session-owned pending state, and invokes the existing `execute_tool("create_dock_ticket", ...)` path directly. This prevents the model from selecting `get_ticket` or consuming knowledge-tool rounds when a valid confirmed write is ready. Atomic pending consumption, replay prevention, duplicate prevention, session binding, exact payload checks, trusted MCP authorization and MCP fail-closed behavior remain in force. Incomplete, conditional or changed confirmations do not enter this path.

## Verification

Offline targeted repair cases: **31 passed, 1 deselected** (the deselected case is the existing MCP-backed planner integration test used to avoid a subprocess stall during the focused run). The complete backend/security/MCP regression suite after repair: **123 passed, 2 skipped**, one pre-existing Starlette deprecation warning. Ruff passed. Frontend: **18 browser tests passed**, ESLint passed, TypeScript typecheck passed and production build passed.

The new frozen live-retest cases are [targeted_retest_cases_v1.jsonl](../data/evaluations/v2/targeted_retest_cases_v1.jsonl). They include three fresh mixed-retrieval cases, four fresh ticket-confirmation cases, and two relevant previously passing security/public cases. They have not been sent to external providers. The existing worker can be reused for the planner-only leg with `IT_SUPPORT_ROUTING_MODE=planner`, `IT_SUPPORT_PLANNER_PROVIDER=0`, a new output directory and a new budget ledger; no three-architecture comparison or DeepEval batch is proposed.

## Bounded live retest and approval gate

Proposed execution is one repaired-candidate worker run over 9 cases, with deterministic assertions first. Targeted response-quality judging should be limited to the three mixed cases and the valid ticket case (up to 8 judge calls, only after deterministic gating). Tavily remains free-credit-only and paid Tavily mode remains disabled. LangSmith transmission is optional and requires explicit approval because it is external transmission.

Pre-approval estimate, using the historical final-validation rate assumptions, is:

| Item | Estimate |
|---|---:|
| 9 generation calls | $0.020 |
| local/provider embeddings | $0.010 |
| up to 8 targeted judge calls | $0.020 |
| Tavily paid spend | $0.000 |
| LangSmith additional service charge | $0.000 assumed; transmission still needs approval |
| retry/transport contingency | $0.050 |
| recommended approval cap | **$0.100** |

Actual spend is guarded by a fresh ledger and must stop at the approved cap. No live execution, external transmission or paid call has been performed for this repair. A fresh approval is required before running it.

## Release status

The offline functional and security criteria now pass, but release is not approved. Historical MLflow runs remain preserved; a repaired-candidate result must be recorded under a new version after the bounded live retest. PR #16 remains draft. Do not merge or deploy until the targeted live retest passes and release approval is given.
