# V2.1 release-readiness record

## Decision

Blocked. Do not merge PR #16 or deploy.

## Evidence

- Automated regression: 112 passed, 2 skipped. The earlier 107 count predated the MCP fail-closed test and the four isolated candidate/schema tests.
- Frozen-suite hashes: all 220 historical frozen cases verified.
- Security boundary repairs: deterministic private-disclosure and ticket authorization tests pass, including conditional confirmation, payload mutation, replay, cross-session binding and direct MCP invocation without trusted context.
- New held-out routing set: 12 cases, 5/12 primary intent and 8/12 public-routing accuracy. This result is independent and was not tuned.
- Corrected independent classification acceptance: 25 cases, 10/25 primary intent accuracy and 2/10 required-public recall. The earlier 25-case proposal was rejected for overlap and is not treated as acceptance.
- Historical V2 live metrics remain preserved at 2/15 unnecessary public routing and 9/11 required-public completion; no new live comparison was run.
- New paid provider calls: 0. Tavily paid usage: disabled.

## Release blockers

1. Held-out intent/routing accuracy is below the requested 95% target.
2. REF-UNSEEN-003 and CH-RETR-001 need live evidence-backed retests.
3. Contextual precision/relevancy remain diagnostic concerns; the applicability audit must be used rather than treating no-retrieval refusals as retrieval failures.
4. Muse browser acceptance is prepared but not run in this offline task.

## Prepared next step

[v2.1_browser_acceptance_manifest.json](../data/evaluations/v2/v2.1_browser_acceptance_manifest.json) contains six representative Muse cases. The cost estimate is [v2.1_cost_estimate.json](../data/evaluations/v2/v2.1_cost_estimate.json): US$0.13 for the proposed 12-case live retest, pending fresh approval. The manifest captures redacted outbound arguments, MCP invocations, traces, validator decisions, latency, token usage and provider cost.
