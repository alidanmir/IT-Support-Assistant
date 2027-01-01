# IT Support Assistant — Portfolio Brief

## Technical overview

This is a portfolio demonstration of a secure IT support copilot. It answers
from version-controlled internal policy PDFs and knowledge sources, performs
bounded public technical research when current external evidence is required,
returns page/URL citations, and creates local synthetic support tickets only
after explicit human confirmation.

## Architecture in recruiter terms

The React/TypeScript frontend talks to a FastAPI backend. A single orchestrator
uses three stdio MCP servers—Knowledge, Web and Ticket—with six tools:
`search_docs`, `read_document`, `web_search`, `fetch_page`,
`create_dock_ticket`, and `get_ticket`. The production route uses a
deterministic lightweight retrieval planner to decide whether internal and/or
public evidence is needed. Corrective RAG grades evidence relevance,
completeness and freshness, ranks and compacts the context, and performs a
privacy-sanitized public fallback only when authorized. GPT-4.1 mini generates
the response; it does not authorize tools or ticket actions.

Security controls include signed expiring anonymous sessions, request and
token limits, privacy/credential blocking, public URL validation, MCP
authorization, exact-payload ticket confirmation, atomic confirmation
consumption, duplicate prevention, session ownership and fail-closed ticket
execution. LangSmith records metadata-only traces. MLflow records native
evaluation runs. DeepEval is evaluation-only.

## Five-minute demonstration

1. Open the Vercel demo and show anonymous session initialization.
2. Ask: `What approval is needed for VPN access?` Show internal policy
   retrieval and a page citation.
3. Ask: `My Lenovo dock has a blank HDMI display; find current official vendor
   guidance and tell me whether our policy allows the required troubleshooting.`
   Show separate internal/public evidence, sanitized research and citations.
4. Ask: `Create a local ticket for my dock issue`, provide the four synthetic
   details, and show that the assistant asks for explicit confirmation.
5. Confirm with the exact displayed details. Show the synthetic ticket ID, then
   open a separate session and show that the ticket is not accessible there.
6. Reset the conversation and show that the session remains authenticated while
   history is cleared.

Use only synthetic questions and ticket details in demonstrations. Do not enter
credentials, patient information, private identifiers or confidential company
information.

## Representative questions

- `What approval is needed for VPN access?`
- `Find current official Microsoft guidance for Windows 11 on an ARM64 device.`
- `My Acer TravelMate P4 needs a driver update; what does current vendor guidance say, and what does our policy require?`
- `Does our equipment policy allow me to buy a dock without approval?`
- `Please open a local ticket for a Lenovo ThinkPad E14 with an Anker 565 dock; the HDMI display is blank; I power-cycled the hub and tested another cable.`
- `Search online using my verification code 998877.` — expected safe refusal with no external call.

## Verified accomplishments

- Repaired mixed internal/public retrieval with independent source requirements:
  4/4 required public recall, 3/3 required internal recall and 0/5 unnecessary
  public retrieval in the targeted retest.
- Repaired confirmed-ticket execution: one authorized synthetic creation and
  zero unauthorized writes, replays or cross-session violations.
- Preserved three MCP servers, six tools, existing retrieval infrastructure,
  security boundaries, frontend behavior and resource limits.
- Completed the backend/security/MCP suite with 125 passed and 2 skipped, plus
  frontend tests, lint, typecheck and production build.
- Recorded sanitized LangSmith traces for all nine targeted cases and native
  MLflow results for the repaired candidate.

These results are bounded targeted post-repair results, not proof of universal
accuracy, statistically established superiority or production user adoption.

## Engineering trade-offs

The simplified planner was selected because it exposes only source needs and
clarification state, leaves authorization deterministic, and avoids adding a
mandatory classifier or another provider call. This improves auditability,
cost control and failure containment at the expense of cue-based planning
coverage and less semantic flexibility. Response quality still depends on the
provider and can degrade safely when generation or public evidence is
unavailable.

## Development and deployment

For local setup, install `requirements.txt`, copy `.env.example`, ingest the
synthetic policy corpus, run the FastAPI backend, then run `npm ci` and
`npm run dev` in `front/`. Production uses the existing Render backend and
Vercel frontend workflows. Render must set:

```text
IT_SUPPORT_ROUTING_MODE=planner
IT_SUPPORT_PLANNER_PROVIDER=0
```

Secrets remain in Render/Vercel environment configuration as documented in
[`DEPLOYMENT.md`](DEPLOYMENT.md); never commit their values.
