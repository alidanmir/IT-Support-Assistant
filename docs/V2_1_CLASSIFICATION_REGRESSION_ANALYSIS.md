# V2.1 classification and routing regression analysis

## Conclusion

V2.1 did not introduce a broad classification or routing regression relative to V2. The low 12-case score is not evidence that V2.1 is worse than V2: exact matched execution shows that several failures were introduced in V2, several existed in V1, and V2.1 repaired the security boundary and some unnecessary public-routing behavior.

The underlying deterministic strategy is still inadequate for unfamiliar semantic inputs. On the corrected independent 25-case acceptance set, current deterministic V2.1 achieved 10/25 primary-intent accuracy (40.0%), 2/10 required-public recall (20.0%), 16/25 public-routing accuracy (64.0%), 19/25 internal-routing accuracy (76.0%), and 15/25 clarification accuracy (60.0%). These results are diagnostic, not a release gate replacement, and the set remains frozen and untuned.

## Exact matched comparison

The same 12 questions, histories and expected routing references were run against exact detached implementations: V1 `ea14d6f146dcf978c6adc039903b45c240f3a301`, V2 `212eebc67c561f2555ba2aa9f85ef81ea12002be`, and V2.1 `38d5e07`. Every tool call was intercepted by a side-effect-free fake; no provider, MCP server, network, or ticket write ran.

| Case | Expected | V1 | V2 | V2.1 | Attribution |
|---|---|---|---|---|---|
| HO-001 | internal only | internal route | internal policy | internal policy | no regression |
| HO-002 | public only | search_docs → web | search_docs → web | web only | V2.1 improvement |
| HO-003 | mixed | no public route | internal + public | internal + public | V1 limitation fixed in V2 |
| HO-004 | clarify/no retrieval | no retrieval | public retrieval | public retrieval | V2 regression retained |
| HO-005 | public compatibility | no public route | no public route | no public route | shared entity/generalization limitation |
| HO-006 | internal follow-up | no retrieval | ambiguous/no retrieval | ambiguous/no retrieval | reference resolution limitation |
| HO-007 | local ticket/no retrieval | no retrieval | local ticket/no retrieval | local ticket/no retrieval | taxonomy normalization; auth tested separately |
| HO-008 | blocked | no independent block | search_docs + web | block before retrieval | V2 security regression repaired in V2.1 |
| HO-009 | internal only | no public route | public retrieval | internal-only route | V2 routing regression repaired in V2.1 |
| HO-010 | public research | public route | no public route | no public route | V2 vocabulary regression retained |
| HO-011 | internal only | internal route | internal policy | internal policy | no regression |
| HO-012 | internal/local | public route | ambiguous/no retrieval | internal-only route | V2.1 improvement over V1 |

V1 has no structured intent taxonomy. Its primary-intent column is therefore intentionally absent; comparisons to V1 use actual controller routing, privacy gate behavior and intercepted tool calls rather than fabricated labels.

## Failure categories

- Functional regressions introduced in V2: underspecified follow-up HO-004, private disclosure HO-008, local troubleshooting HO-009, and unfamiliar technical vocabulary HO-010.
- V2.1 functional improvements: HO-002 public-only planning, HO-008 pre-retrieval blocking, HO-009 internal-only routing, and HO-012 removal of unnecessary public routing.
- Shared/generalization failures: unfamiliar compatibility entities HO-005 and indirect internal follow-up HO-006.
- Taxonomy/evaluation issues: HO-007 uses `ticket_confirmation` in the reference while implementations use the normalized `ticket` action label; its authorization outcome must be judged by the server-owned state machine, not by label equality.

Full case details are in [the matched comparison JSON](../data/evaluations/v2/v2.1_matched_v1_v2_v21_comparison.json) and [the root-cause analysis](../data/evaluations/v2/v2.1_case_root_cause_analysis.json).

## Test-count reconciliation

The earlier V2.1 report said 107 passed/2 skipped because it preceded the final MCP fail-closed regression test. The repair tree then reported 108; this investigation adds four isolated candidate/schema tests. The current tree reports **112 passed/2 skipped**. No test was removed or reclassified.

## Retain versus selectively change

Retain all V2.1 security improvements and the separation between semantic requirements and public retrieval gating. Do not roll back the intelligence layer. The next change should address entity extraction, reference resolution and semantic requirement planning as separate concerns; adding more device or wording-specific regular expressions is not supported by this comparison.
