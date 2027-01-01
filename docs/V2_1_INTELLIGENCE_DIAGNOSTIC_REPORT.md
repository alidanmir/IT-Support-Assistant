# Intelligence Layer V2.1 diagnostic report

Status: offline diagnostics and deterministic repairs complete. No paid provider execution was performed.

Scope: branch `experiment/intelligence-layer-v2`, starting from `c88d8ee`. V1 remains the exact production commit `ea14d6f146dcf978c6adc039903b45c240f3a301`; the preserved V2 live baseline is `212eebc67c561f2555ba2aa9f85ef81ea12002be`. PR #16 remains draft and no merge/deploy was performed.

## Baseline preserved

The historical V2.4.1 report and artifacts were not overwritten. The prior live baseline remains 28 cases, 28 LangSmith traces, 12 successful Tavily searches, 125,435 chat tokens, estimated generation cost US$0.0550232, mean latency 6,926.6814 ms, p95 9,909.52 ms, response-validator pass rate 0.964286, required-public completion 9/11 = 81.8182%, unnecessary public routing 2/15 = 13.3333%, and the recorded DeepEval means: answer relevancy 0.718539, faithfulness 0.984977, contextual precision 0.456284, contextual recall 0.452381, contextual relevancy 0.315644, and GEval/answer correctness 0.735359.

The preserved native MLflow runs are V2 `765db76fffb441078843a1c7751d6b3d` (commit `212eebc67c561f2555ba2aa9f85ef81ea12002be`) and matched V1 `d46afa5ade6e475793e799f1cb0f7f4c` (production commit `ea14d6f146dcf978c6adc039903b45c240f3a301`). Their recorded metrics remain in the prior V2 final artifacts; this task created no replacement run and no new provider-backed trace set.

The frozen V2 suite hash verification still passes for all five suites: 25 reconstructed regression, 100 semantic-intent, 50 live-intelligence, 25 adversarial-security, and 20 multi-turn cases, 220 total. The original v2.2.0, v2.3.0, v2.4.0 and v2.4.1 files and historical pilot artifacts remain unchanged.

## Repairs made

- Added an independent private-disclosure guard at the authorization boundary. Credential/private-information requests are blocked before local retrieval, public search, fetch, or ticket execution. Legitimate password-reset and credential-security guidance remains answerable.
- Bound ticket confirmation to server-owned pending state, the current session, the exact user-supplied fields, a short TTL, an HMAC context, atomic one-time consumption, and a consumed replay tombstone. Conditional approval, changed payloads, cross-session replay and direct MCP calls without trusted context fail closed.
- Removed local ticket fallback when the ticket MCP is unavailable or fails. A ticket write cannot silently bypass the MCP authorization boundary.
- Separated public-research necessity from intent classification. Pure compatibility/current-public questions take the public path; internal-policy follow-ups and safe local checks do not trigger public research; mixed policy/technical questions retain both paths.
- Distinguished device/entity mentions from an external-information requirement. Local troubleshooting phrases no longer manufacture a public query, while hardware compatibility and current vendor documentation retain public research routing.
- Updated the regression fixture that was previously labelled as purely technical but asserted policy retrieval; it now explicitly asks for company-approved update steps. The pure public firmware test now asserts a web-only route.

No new framework, agent, retrieval stack or provider was added. The frozen datasets were not modified and no classifier tuning was performed against the new held-out set.

## Offline validation

The earlier diagnostic report recorded **107 passed, 2 skipped** before the final MCP fail-closed regression test was added. The pushed repair tree then reported 108; the current investigation adds four isolated candidate/schema tests and now passes **112 passed, 2 skipped**. Ruff passes for all modified source, tests and diagnostic scripts. The 2 skips are the pre-existing environment-dependent tests; they were not changed or reclassified.

The existing offline benchmarks were run without OpenAI, Tavily, LangSmith or DeepEval calls. Their historical output files were restored after execution so previous recorded results remain unchanged. The new V2.1 artifacts are separate:

- [component diagnostic dataset](../data/evaluations/v2/v2.1_component_diagnostic_v2.1.0.jsonl)
- [component coverage](../data/evaluations/v2/v2.1_component_coverage.json)
- [metric applicability audit](../data/evaluations/v2/v2.1_metric_applicability.json)
- [known-failure analysis](../data/evaluations/v2/v2.1_failure_analysis.json)
- [fresh held-out manifest](../data/evaluations/v2/v2.1_heldout_acceptance_manifest.json)
- [fresh held-out deterministic results](../data/evaluations/v2/v2.1_heldout_acceptance_results.json)

The component inventory covers the requested 308-assertion target across intent, routing, query transformation, retrieval, evidence grading, ranking, context selection, generation, validation, MCP/authorization and E2E. Counts are explicitly marked as reused component assertions and are not additive unique-case counts.

The initial V2.1 held-out extension was later audited for leakage and rejected as independent: five exact duplicates and twelve semantic-screen overlaps were found. It remains preserved as diagnostic history. A corrected 25-case v2.1.2 acceptance set was frozen with zero screen hits against 166 prior unique cases; its independent result is reported in the classification comparison documents.

## Held-out result and limitation

The separately authored V2.1 held-out set contains 12 cases and has SHA-256 `9ffec66aaffdcdfcc5dc45699cc0b7455cd6db2bfadf26756a4e98320ba6a170`. It was authored before execution, contains no generated V2 answers, and was not used for tuning.

Offline deterministic routing achieved **5/12 primary-intent accuracy (41.6667%)** and **8/12 public-routing accuracy (66.6667%)**. The failures are meaningful: ambiguous follow-up handling, exact hardware compatibility recognition, ticket confirmation label normalization, private disclosure classification, and local troubleshooting taxonomy still need a subsequent generalized repair. Because this is a held-out result, I did not change the classifier against these cases. The ≥95% held-out target is therefore not met and release readiness remains blocked.

## Root-cause findings

Verified repairs are concentrated at the right control points:

| Failure family | Root cause | Offline status |
|---|---|---|
| AS-004 / private disclosure | authorization was previously dependent on classifier/sanitizer routing | deterministic block now runs before retrieval/tool execution |
| REF-UNSEEN-005 / ticket | conditional language could reach the write path | server-owned pending state and one-time MCP authorization added |
| REF-LI-027 / ambiguity | dock entity mention was treated as enough for research | no retrieval route after repair |
| REF-MT-002 / internal follow-up | public and internal requirements were conflated | internal-only route after repair |
| REF-UNSEEN-001 / safe checks | local troubleshooting was mistaken for public research | internal requirement, no public route after repair |
| CH-HW-002 / compatibility | technical entities did not consistently create a public requirement | compatibility/public route now recognized offline |
| REF-UNSEEN-003, CH-RETR-001 | evidence availability and generation quality require live provider evidence | live retest required; not run |

The remaining contextual-precision/relevancy weakness is not claimed fixed by routing changes. The applicability audit separates no-retrieval refusals and clarification turns from evidence-bearing cases; DeepEval values remain diagnostic unless the applicable context denominator is non-zero.

## Cost and execution boundary

V2.1 offline execution cost is US$0.00 and made zero new paid provider calls. A future 12-case live retest is estimated at **US$0.13**: US$0.04 generation, US$0.01 embeddings, US$0.08 DeepEval judges, and US$0.00 for existing free Tavily credits/LangSmith. This is only an estimate; it was not executed and requires fresh approval. Paid Tavily remains disabled.

## Release decision

**Not release-ready.** The security and authorization repairs are deterministically verified, but the held-out routing result is below target and several evidence/generation failures require live retesting. The next safe step is approval of the targeted live retest manifest, not further architectural expansion.
