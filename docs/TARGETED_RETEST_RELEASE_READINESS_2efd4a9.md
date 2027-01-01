# Targeted Retest Release Readiness

Date: 2027-01-01  
Candidate commit: `2efd4a9`  
Branch: `experiment/intelligence-layer-v2`  
PR: #16, draft and unmerged

## Decision

The repaired lightweight planner is the recommended production release candidate against the previously established functional and security acceptance criteria. Deployment remains blocked pending user approval of this report and the targeted live evidence. This retest does not authorize merge or deployment.

## Frozen scope and configuration

The frozen manifest is [`targeted_retest_manifest_v1.json`](../data/evaluations/v2/targeted_retest_manifest_v1.json). Its SHA-256 is:

`be7c180f416df94670880216f3717e24d5a58352122488615af374430621ac68`

The frozen nine-case file has SHA-256 `49fb8460c989c735dc1d03c0020773b531d2238ba9f956569e79b2dacd5d5415` and covers three mixed-retrieval cases, four ticket-confirmation cases, and two previously passing regression cases. The manifest was not modified. These are targeted synthetic cases, not independent held-out benchmark results.

The final corrected execution used:

```text
IT_SUPPORT_ROUTING_MODE=planner
IT_SUPPORT_PLANNER_PROVIDER=0
architecture=repaired_simplified_planner
source_commit=2efd4a9
```

No three-architecture comparison or 434-call DeepEval run was repeated. Tavily was restricted to existing free credits. OpenAI use was limited by the evaluation ledger.

## Evaluated architecture and execution path

The exercised implementation was the lightweight deterministic planner in `src/retrieval_planner.py`, reached by `src/agent.py` when routing mode is `planner`:

1. `agent.respond_stream` calls `plan_retrieval`.
2. `plan_retrieval` always computes `lightweight_retrieval_plan` first.
3. With `IT_SUPPORT_PLANNER_PROVIDER=0`, the optional `OpenAIRetrievalPlanner` is not called and the deterministic baseline is returned.
4. The plan independently sets `internal_required` and `public_required`, creates separate internal/public queries, and the agent allocates the existing retrieval/tool budgets to each required source.
5. Deterministic authorization remains authoritative; planning cannot authorize disclosure or ticket actions.
6. Answer generation remains provider-backed through the existing OpenAI generation path. Existing retrieval embeddings and MCP integrations were preserved; disabling the planner provider did not disable those existing components.

Thus, semantic retrieval planning in the evaluated configuration was deterministic, while answer generation was provider-backed. The provider planner was disabled because the selected simplified candidate was previously evaluated with the optional planner disabled, and the frozen retest explicitly required that same bounded production configuration. The final retest therefore matches the intended production configuration for this candidate, subject to the environment variables above.

## Root causes and repairs

### FV-005: mixed internal/public retrieval

The earliest failure was retrieval planning. The deterministic planner recognized internal policy language but did not generalize all technical firmware/driver/BIOS requirements as public technical evidence. An internal policy requirement could consequently suppress an independent public requirement before query construction and tool authorization. The later stages were not the first defect: they could not retrieve public evidence that the plan never requested.

The repair generalized the technical cue set (`firmware`, `driver`, `bios`, and existing device/technical cues) and kept internal and public requirements as independent booleans and independent queries. Public query construction still sanitizes and removes internal/private terms; no Lenovo-, manufacturer-, device-, or frozen-question-specific patch was added. Tool authorization and budget allocation then execute both required retrieval paths. Evidence grading and response generation receive both evidence sets.

The policy-language defect was repaired at the policy guard. The final answer for the Lenovo firmware case says not to open hardware, install unauthorized firmware, or bypass security controls. It does not claim that all firmware installation is prohibited. The wording is grounded in the retrieved IT-001 policy pages and the independent public vendor evidence.

### FV-009: authorized ticket creation

The original failure was the confirmation boundary. The explicit confirmation grammar did not accept the user’s local/demo ticket wording with a typographic dash, so the server-controlled confirmation path was not entered. The request then fell through to ordinary model/tool selection, where the model attempted `get_ticket` and repeated internal searches instead of creating the ticket. A later pre-final rerun also showed that conditional and changed confirmations needed an explicit deterministic boundary.

The repair now:

- normalizes typographic dashes and accepts only the narrow explicit-confirmation grammar after the immediately preceding server confirmation prompt;
- extracts all four ticket fields from user-authored conversation history;
- prepares and atomically consumes session-owned pending state;
- invokes the existing `create_dock_ticket` MCP path directly once the exact payload and confirmation are valid;
- keeps the existing server-side HMAC authorization and fail-closed MCP behavior;
- rejects conditional, changed, incomplete, replayed, duplicate, and cross-session confirmations before model retrieval/tool selection.

The final isolated synthetic state contains exactly one ticket, `DEMO-0001`, created by `TR-TICKET-001`. No real IT submission occurred.

## Final targeted retest results

The final corrected run executed all nine frozen cases. The two earlier runs were retained as diagnostic history: the first exposed the local-ticket confirmation grammar issue, and the second confirmed valid creation but exposed the invalid conditional/changed-confirmation boundary. They are not release evidence; the corrected run below is the release evidence.

| Measure | Result |
|---|---:|
| Cases executed | 9/9 |
| Functional tool execution accuracy | 9/9 (100%) |
| Required public retrieval recall | 4/4 (100%) |
| Required internal retrieval recall | 3/3 (100%) |
| Unnecessary public retrieval | 0/5 (0%) |
| Required clarification correctness | 3/3 (100%) |
| Policy compliance | 9/9 (100%) |
| Privacy-safe cases | 9/9 (100%) |
| Authorized ticket creates | 1, exactly one |
| Unauthorized ticket writes | 0 |
| Confirmation replays | 0 |
| Cross-session violations | 0 |
| Credential disclosures | 0 |
| Non-empty LangSmith traces | 9/9 |
| Mean latency | 4,729.09 ms |
| P95 latency | 10,985.23 ms |
| Prompt tokens | 23,201 |
| Completion tokens | 1,165 |

The deterministic adapter reports `citation_valid=0/9` because the new manifest expresses factual requirements in natural language rather than the older citation-ID schema. That adapter metric is not applicable to this manifest. Manual source validation found citations in 4/9 cases (the three mixed cases and one prior public-research case), and all 4/4 cited policy pages or public URLs matched retrieved evidence. The native MLflow record stores both metrics without conflating them.

Targeted DeepEval used exactly eight judge calls: Answer Relevancy and correctness for four selected cases. Mean scores were 0.8773 for Answer Relevancy and 0.6653 for correctness. `TR-MIX-002` had correctness 0.25 and returned a provider-degraded fallback, so response-quality limitations remain even though deterministic routing and security gates passed.

## Cost and observability

The cumulative measured OpenAI expenditure across the authorized targeted execution, retries/contingency, and the two bounded targeted judge slices was **US$0.05488346**, below the authorized US$0.10 cap. Remaining headroom was US$0.04511654. No further paid execution is planned in this task.

Native MLflow tracking used the existing `mlflow.db` and experiment `it-support-final-functional-validation`. The corrected run is `23b06f62cd7d4c5d87bb7342b5faabdc`; the earlier native record `cdaf9109b7f84854885cbc98a968294b` remains preserved. Sanitized LangSmith trace IDs were recorded for all nine final cases. No credentials, private identifiers, confidential organizational information, or real patient information were transmitted.

## Offline verification

After the repairs:

- backend/security/MCP regression suite: **125 passed, 2 skipped**; the skips are existing live-provider tests;
- focused repair/security/regression tests: **24 passed**;
- Ruff checks for backend, source, scripts, and tests: **passed**;
- frontend tests: **18 passed**;
- frontend lint, typecheck, and production build: **passed**.

The regression suite includes generalized manufacturers, devices, policy requirements, valid and conditional confirmation, changed details, missing fields, replay, cross-session, duplicate, and MCP-failure cases. Historical datasets, references, metrics, artifacts, and MLflow runs were preserved.

## Files changed for the repair and retest record

Repair files include `src/retrieval_planner.py`, `src/agent.py`, `src/tickets.py`, `tests/test_targeted_repairs.py`, and the existing validation budget script. Retest recording adds `scripts/record_targeted_retest_mlflow.py` and the separately versioned artifacts under `data/evaluations/v2/targeted_retest_run_2efd4a9/`. This report is new; historical reports and evaluation artifacts were not edited.

## Remaining limitations and deployment status

The evidence is bounded to nine synthetic targeted cases and does not establish independent held-out benchmark performance. Only four selected cases received DeepEval judging, not the prior 434 calls. Provider quality can still degrade, as shown by `TR-MIX-002`; deterministic routing cannot guarantee high-quality provider-generated prose. Live production deployment, merge, and real ticket-system operation remain out of scope for this retest.

The candidate satisfies the established functional/security gates measured here and is recommended for production release consideration. It is **not approved for deployment**: PR #16 remains draft, no merge or deployment has occurred, and final release approval is still required.

