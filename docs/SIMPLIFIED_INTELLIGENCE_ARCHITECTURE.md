# Simplified intelligence architecture

## Status

The repaired candidate was verified with `IT_SUPPORT_ROUTING_MODE=planner` and
`IT_SUPPORT_PLANNER_PROVIDER=0`. The final release commit and deployment record
are documented separately in the release-readiness report.

The project returns to its product goal: a secure enterprise IT support assistant using agentic RAG, corrective retrieval and the existing MCP integrations. The former mandatory intent-classification experiment remains preserved for historical comparison but is not required by the simplified path.

## Reversible routing modes

The legacy path remains available as a reversible fallback:

```text
IT_SUPPORT_ROUTING_MODE=legacy
```

The simplified path is enabled explicitly with:

```text
IT_SUPPORT_ROUTING_MODE=planner
IT_SUPPORT_PLANNER_PROVIDER=0   # deterministic planner, safe offline default
```

`IT_SUPPORT_PLANNER_PROVIDER=1` enables one optional OpenAI structured planning call per user turn. The planner emits only:

- `internal_required`
- `public_required`
- `clarification_required`
- `missing_information`
- `internal_query`
- `public_query`

It does not emit primary/secondary intent labels, tool names, authorization decisions or ticket actions. A deterministic local planner is the fallback when the provider is unavailable or malformed.

Production does not enable the optional provider planner. The lightweight
planner is deterministic cue-based source-need planning, not an LLM-based
semantic classifier. GPT-4.1 mini remains the provider-backed response
generation model.

The agent uses the plan only to decide which evidence channel may be considered and whether clarification is needed. Evidence ranking, corrective retrieval and context construction remain in the existing retrieval path. The model still cannot execute tools directly: MCP execution remains behind deterministic authorization, sanitization, session binding, confirmation and fail-closed controls.

## Security boundary

Security is evaluated before provider planning and before retrieval. The planner cannot override:

- private-information and credential disclosure blocking;
- outbound query sanitization and public URL validation;
- session-bound, exact-payload ticket confirmation;
- atomic confirmation consumption, replay prevention and cross-session isolation;
- duplicate prevention and trusted MCP authorization;
- tool budgets, provider limits and fail-closed behavior.

The existing three MCP servers and six tools are unchanged: `search_docs`, `read_document`, `web_search`, `fetch_page`, `create_dock_ticket` and `get_ticket`.

## Retrieval configuration evidence

The existing retrieval benchmark does not justify adding another retrieval framework or assuming hybrid superiority:

| Method | Recall@5 | MRR@5 | nDCG@5 | Mean latency |
|---|---:|---:|---:|---:|
| BM25 document | 1.00 | 1.00 | 0.9797 | 0.4265 ms |
| Fixed 256/10 | 1.00 | 1.00 | 0.9839 | 0.4436 ms |
| Dense hash | 0.95 | 0.95 | 0.8623 | 1.5030 ms |
| RRF BM25+dense hash | 1.00 | 1.00 | 0.9487 | 1.9429 ms |
| Current index | 0.90 | 1.00 | 0.9146 | 46.5194 ms |

The practical choice is to retain the current lexical/semantic retrieval infrastructure and existing context ranking, with no new framework. The simplified planner controls source necessity; corrective RAG grades evidence sufficiency and may perform bounded public fallback only when required and authorized.

## Evidence and response path

The path remains:

1. Independent security boundary.
2. One lightweight retrieval plan.
3. Internal retrieval when policy or internal process is materially required.
4. Public research only when current/external evidence is required and the sanitized query is safe.
5. Existing evidence grading, ranking, deduplication, context construction and policy precedence.
6. One grounded response-generation path with existing response validation.

No separate classification, query-transformation, evidence-grading or compression model call is mandatory in this design.
