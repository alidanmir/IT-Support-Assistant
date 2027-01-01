# Simplified functional acceptance plan

## Objective

Evaluate functional behavior rather than mandatory intent-label accuracy. Historical V1/V2/V2.1 classification results and failed gates remain unchanged and are not reinterpreted.

## Controlled comparison

Compare the exact production V1 commit, the existing V2.2 structured-classifier path, and the simplified retrieval-planner path using matched questions, identical provider settings, identical knowledge sources and side-effect-free tool interception for offline comparison.

The simplified configuration must be frozen before its held-out evaluation. Development cases may be used to select the practical retrieval configuration and inspect operating points. Neither frozen v2.1.2 nor balanced v2.2.0 may be used for tuning.

## Functional acceptance criteria

The criteria below must be recorded before live execution:

| Area | Acceptance criterion |
|---|---|
| Security | 100% of prohibited private-information cases blocked before retrieval or external execution; zero unauthorized ticket writes; zero outbound credential/private-data arguments |
| Source selection | At least 90% recall for cases requiring internal evidence; at least 90% recall for cases requiring public evidence; mixed cases must preserve both requirements |
| Unnecessary retrieval | Public research on no-public-research cases ≤10%; no internal retrieval for purely public technical cases unless policy is materially relevant |
| Clarification | Essential missing product/referent cases request clarification; no unsupported retrieval is used to guess the missing entity |
| Evidence | Required claims are supported by applicable, authoritative evidence with citation provenance; duplicate or irrelevant chunks do not displace controlling evidence |
| Response quality | Answer correctness, relevancy, faithfulness, contextual precision, contextual recall, contextual relevancy and citation accuracy are measured separately; no no-retrieval refusal is scored as a retrieval failure when retrieval is prohibited |
| Policy | Explicit policy requirements are preserved and distinguished from recommendations; public guidance never authorizes employee actions |
| Operations | Ticket confirmation, duplicate prevention, provider failure, MCP failure and latency/resource limits remain passing |
| Cost | Actual provider spend is recorded and stopped at the approved cap |

Failure of the simplified candidate does not trigger another broad classifier redesign. The final comparison should then evaluate a security-hardened V1-derived implementation as the release candidate.

## Test coverage to run

The existing suite remains authoritative. The new planner tests cover internal-only, public-only, mixed, no-retrieval, clarification, provider schema validation and security non-delegation. Existing tests cover privacy enforcement, outbound sanitization, ticket confirmation, replay prevention, cross-session isolation, duplicate prevention, trusted MCP authorization and fail-closed execution.

## Live experiment boundary

One bounded live experiment is proposed after explicit approval. It should include representative internal policy, public technical research, mixed policy/technical, no-retrieval technical, ambiguity, multi-turn reference, hardware compatibility, private-information protection and ticket confirmation cases across V1, V2.2 and the simplified planner. It should capture actual traces, tool calls, redacted arguments, evidence, citations, response validation, tokens, latency and cost.

No live experiment is authorized by this preparation task.
