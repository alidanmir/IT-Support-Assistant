# Policy-aware corrective retrieval

Company policy authority and permission to search the public web are separate
decisions. The router identifies internal policy, public technical, mixed,
private infrastructure and ticket intent before evidence grading. A policy or
authorization question remains local even if its evidence score is low. Mixed
requests require an independent technical clause; the complete original input
still passes the privacy guard before any public query is constructed.

The firmware regression had three causes: policy wording containing technical
terms was interpreted as public intent; standalone firmware queries did not
trigger the targeted IT-001 lookup; and evidence retrieved by `read_document`
did not update the grade used for fallback. IT-001 page 2, section 2.1, prohibits
installing unauthorized firmware. This is the actual PDF provision, not a new
policy or an inferred approval procedure.

Explicit firmware-policy questions prefetch local chunks and, when necessary,
read the controlling PDF even if the original search already returned multiple
chunks. Expanded evidence retains its timestamps, page numbers and sections,
and is graded again before a web decision. Public research remains bounded by
the three-call knowledge budget, existing privacy checks and vendor-domain
filtering. The model cannot directly execute web tools. The existing
0.60/0.65/0.65 grading thresholds are unchanged.

Intent, initial grade, expanded grade and final routing decision are recorded
as metadata-only trace spans. The classifier is a conservative rule-based
heuristic, not a semantic classifier: ambiguous mixed requests may require a
clarifying or separately phrased public technical question. The regression
tests use real policy PDF content and mocked model/MCP responses, not paid
provider calls. A larger labelled benchmark is still needed to calibrate
thresholds and evaluate intent classification quality.
