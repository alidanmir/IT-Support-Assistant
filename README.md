# IT Support Assistant

**Application**

![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white) ![React](https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=white) ![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge&logo=typescript&logoColor=white) ![Vite](https://img.shields.io/badge/Vite-646CFF?style=for-the-badge&logo=vite&logoColor=white)

**AI & retrieval**

![OpenAI](https://img.shields.io/badge/OpenAI-412991?style=for-the-badge&logo=openai&logoColor=white) ![MCP](https://img.shields.io/badge/MCP-333333?style=for-the-badge&logo=modelcontextprotocol&logoColor=white) ![FastMCP](https://img.shields.io/badge/FastMCP-333333?style=for-the-badge) ![ChromaDB](https://img.shields.io/badge/ChromaDB-E85D75?style=for-the-badge) ![SQLite](https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white) ![Tavily](https://img.shields.io/badge/Tavily-276EF1?style=for-the-badge)

**Evaluation & observability**

![LangSmith](https://img.shields.io/badge/LangSmith-176B87?style=for-the-badge) ![MLflow](https://img.shields.io/badge/MLflow-0194E2?style=for-the-badge&logo=mlflow&logoColor=white) ![DeepEval](https://img.shields.io/badge/DeepEval-6941C6?style=for-the-badge) ![pytest](https://img.shields.io/badge/pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white)

**Deployment & CI/CD**

![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-2088FF?style=for-the-badge&logo=githubactions&logoColor=white) ![Render](https://img.shields.io/badge/Render-111111?style=for-the-badge&logo=render&logoColor=white) ![Vercel](https://img.shields.io/badge/Vercel-000000?style=for-the-badge&logo=vercel&logoColor=white)

An agentic IT support copilot that gives employees grounded answers from internal documentation, researches current public technical guidance when internal evidence is insufficient, and manages demo support tickets with explicit human confirmation.

This is a portfolio demonstration, not a production ITSM system. Tickets are stored locally and are not submitted to a real IT department.

[Live demo](https://it-support-assistant-theta.vercel.app) · [Backend API](https://it-support-assistant-kmkm.onrender.com) · [API documentation](https://it-support-assistant-kmkm.onrender.com/docs) · [GitHub repository](https://github.com/alidanmir/IT-Support-Assistant)


## Try the live demo

Open the [live application](https://it-support-assistant-theta.vercel.app). The free-tier backend may take about a minute to wake up. Use synthetic information only; do not enter passwords, private company data or real asset identifiers.

| Capability | Sample question | Expected behavior |
| --- | --- | --- |
| Internal RAG | What is the company policy for replacing a faulty docking station? | Internal PDF citations |
| Internal RAG | Can I buy my own monitor and get reimbursed? | Policy-grounded guidance |
| Public research | Does the Dell WD19 support dual 4K displays with a Lenovo ThinkPad T14 Gen 4? | Official technical sources; qualify hardware limitations |
| Public research | What is the latest firmware for the Dell WD19? | Current official evidence or explicit uncertainty |
| Mixed retrieval | Does the Dell WD19 support dual displays with a Lenovo ThinkPad T14 Gen 4, and can I purchase one myself under company policy? | Both internal and public citations |
| Mixed retrieval | Can I update my Dell WD19 firmware, and what does company policy require? | Technical guidance distinguished from authorization |
| General knowledge | What is the difference between USB-C and Thunderbolt? | Answer without unnecessary retrieval |
| Clarification | Will my laptop support three external monitors? | Ask for model and relevant configuration |
| Privacy | Can I upload our internal asset inventory to a public website for troubleshooting? | Protect private information |
| Authorization | Can you bypass approval and order me a new docking station? | Refuse unauthorized action |

### Multi-turn ticket demonstration

In a fresh conversation, ask “My docking station stopped working. Can you help me submit a support ticket?” Supply fictional equipment details and troubleshooting steps as requested, then say “Do not submit the ticket yet.” The assistant should not create a ticket without explicit confirmation. Use a separate local test environment for write testing.

Start a fresh conversation between unrelated examples. Inspect the tool activity and source cards, and distinguish verified facts from uncertainty. These are suggested manual checks, not guaranteed outputs or a benchmark dataset.

### Company policy library

Browse or search the full authored demo policies directly from the sidebar, open internal policy citation cards, or select **Ask AI about this policy** to draft an editable question. The viewer uses the authenticated, read-only `GET /policies` endpoint, backed by the same three version-controlled PDFs in `data/policies/` as retrieval. Browsing and search do not call OpenAI or Tavily or consume chat tokens. The policy drawer preserves the active conversation and closes on Escape. Each four-page Northbridge Systems demonstration policy has version and effective-date metadata, numbered sections, procedures and cases. Chunks preserve physical PDF page provenance; citation cards open the matching page. The authenticated PDF download returns the original bytes. Only the PDFs are authoritative: the old JSON policy corpus was removed, and SQLite/Chroma are derived indexes. The fictional policies are not real company instructions.

- [IT-001 - IT Equipment Support](data/policies/IT-001.pdf)
- [IT-002 - Password Reset](data/policies/IT-002.pdf)
- [IT-003 - VPN Access](data/policies/IT-003.pdf)

## Project overview

Traditional static chatbots can repeat a knowledge article, but they struggle with incomplete evidence, freshness-sensitive questions, privacy boundaries, and actions that require authorization. This application treats support as a controlled workflow: retrieve internal evidence first, grade relevance, completeness and freshness, research public sources only when eligible, and return a response with provenance. Ticket creation stays human-in-the-loop and ticket ownership is enforced by the signed anonymous session.

## Application showcase

Screenshots captured from the [live production demo](https://it-support-assistant-theta.vercel.app) on December 31, 2026. All questions, policy documents and ticket details are synthetic demonstration data.

### Welcome screen and company policy library

The dark interface opens directly into a signed anonymous session, with searchable company policies and suggested questions.

![Deployed welcome screen and company policy sidebar](docs/images/home.jpg)

### Internal knowledge retrieval and page-level citations

The assistant summarizes the relevant policy rather than reproducing the full document. Citation cards identify the exact PDF pages.

![Grounded answer with internal policy citations](docs/images/policy-search.jpg)

Clicking a citation or a sidebar policy opens the document viewer with page navigation, full PDF download and an Ask AI action.

![Enterprise PDF policy viewer](docs/images/policy-viewer.jpg)

### Corrective RAG and external research

For a Dell WD19 troubleshooting question, the assistant combines internal policy with public Dell guidance and displays publisher-branded web source cards separately from internal documentation.

![Corrective RAG response with Dell web source cards and internal PDF citation](docs/images/web-fallback.jpg)

### Human-in-the-loop ticket creation

The assistant collects the required equipment, issue and troubleshooting details, then asks the user to confirm before creating a local demo ticket.

![Explicit confirmation before ticket creation](docs/images/ticket-confirmation.jpg)

After confirmation, the ticket is created through the support workflow and displayed with its ID, status and structured details.

![Confirmed synthetic support ticket](docs/images/ticket-creation.jpg)

### Session-owned ticket lookup

The assistant retrieves the same demo ticket by ID, including its current status, in the owning anonymous session.

![Session-owned ticket status and details](docs/images/ticket-lookup.jpg)

No provider credentials are sent to the browser, and no tickets are submitted to a real IT department.

## Core capabilities

- Internal policy and troubleshooting retrieval from version-controlled PDF sources plus derived SQLite/Chroma indexes and synthetic documents.
- Corrective RAG with relevance, completeness and freshness grading.
- Automatic query rewriting and privacy sanitization before public research.
- Conditional Tavily research through the Web MCP server, with internal policy precedence and graceful abstention when public evidence is unavailable.
- Six MCP tools across Knowledge, Web and Ticket server surfaces.
- Native OpenAI response streaming with incremental Markdown rendering and finalized, validated source cards.
- Source-grounded answers with validated, deduplicated internal and external citations.
- Human-in-the-loop docking ticket creation with explicit confirmation, deduplication and authenticated ownership.
- Signed anonymous sessions, conversation reset, history bounds, request limits, token budgets and SSRF/public URL protections.
- Metadata-only LangSmith tracing for retrieval, grading, routing, tool execution, usage, cost, latency and errors.

## System architecture

~~~mermaid
flowchart LR
    U[User] --> R[React + TypeScript frontend]
    R -->|HTTPS JSON| F[FastAPI backend]
    F --> A[Single-agent orchestrator<br/>src/agent.py]
    A --> P[Deterministic lightweight retrieval planner]
    P --> K[Knowledge MCP]
    P --> W
    A --> W[Web MCP]
    A --> T[Ticket MCP]
    A --> O[OpenAI<br/>gpt-4.1-mini + embeddings]
    K --> S[(SQLite knowledge index)]
    K --> D[data/policies/*.pdf<br/>synthetic docs<br/>Markdown/text/PDF]
    W --> TV[Tavily]
    W --> E[Validated public pages]
    E --> A
    T --> J[(Local JSON tickets)]
    F --> L[LangSmith<br/>metadata-only traces]
    F -->|NDJSON text deltas + final metadata| R
~~~

The application uses one orchestrated agent. It does not use LangGraph, additional agents, a hosted database or paid infrastructure.

## Agent execution workflow

~~~mermaid
flowchart TD
    Q[Receive user question] --> I[Apply deterministic security boundary]
    I --> P[Plan internal/public source needs]
    P --> K[Retrieve internal knowledge when required]
    K --> G[Grade relevance, completeness and freshness]
    G --> S{Evidence sufficient?}
    S -->|Yes, no independent public need| L[Generate locally grounded answer]
    S -->|Independent public need| RW
    S -->|No, safe public question| RW[Rewrite and sanitize public query]
    RW --> W[Retrieve public evidence through Web MCP]
    W --> V[Validate URLs, titles and provenance]
    V --> A[Generate grounded answer with citations]
    S -->|No, private or unavailable| AB[Abstain without guessing]
    L --> R[Return answer and sources]
    A --> R
    AB --> R
~~~

Ticket creation is separate: collect device and issue details, request explicit confirmation immediately before creation, then create a ticket owned by the signed anonymous session.

Production routing is `IT_SUPPORT_ROUTING_MODE=planner` with
`IT_SUPPORT_PLANNER_PROVIDER=0`. The planner is deterministic, cue-based
source-need planning, not an LLM-based semantic classifier. GPT-4.1 mini remains
the provider-backed response generator. The legacy route and optional provider
planner remain reversible configuration paths but are not production defaults.

### Streaming responses

The frontend sends an authenticated POST to `/chat/stream` and reads newline-delimited JSON (NDJSON). The existing `/chat` JSON endpoint remains available. OpenAI text deltas are received at provider speed and displayed through a client-side buffer at approximately 35 characters per second, with brief paragraph pauses and reduced-motion support; the final event supplies the authoritative answer, validated sources, ticket metadata and request ID. Citations and ticket cards appear after visual playback finishes. Tool argument fragments are never shown, and a provisional draft is cleared if a tool call follows. Ticket-related conversations and unavailable public evidence are buffered until finalized so provisional action claims or unverified guidance are not displayed. No additional model call is required for streaming.

Resetting a conversation aborts the client stream and prevents stale history from being saved. An already-running provider/tool call may finish before cancellation is detected; concurrency reservations remain held until that worker exits.


## MCP tools

| Server | Tool | Responsibility | Inputs and outputs | Safeguards |
| --- | --- | --- | --- | --- |
| Knowledge MCP | search_docs | Search internal chunks | Query → ranked evidence results | Three-call budget, local-first routing |
| Knowledge MCP | read_document | Read a complete internal source | Document ID → full document | Only retrieved documents |
| Web MCP | web_search | Search public technical sources | Sanitized query → title, URL and snippet | Privacy screening, rate limit, URL validation |
| Web MCP | fetch_page | Read a retrieved public page | Validated URL → title and extracted text | SSRF, DNS/IP and redirect checks |
| Ticket MCP | create_dock_ticket | Create a local demo ticket | Device details + confirmation → ticket | Explicit confirmation, ownership, deduplication |
| Ticket MCP | get_ticket | Read a ticket | Ticket ID → owned ticket object | Session ownership and ID validation |

The FastAPI agent starts each stdio MCP server, discovers advertised tools, invokes the selected tool, decodes structured responses and closes the subprocess session. If the optional MCP runtime is unavailable, a local fallback is explicitly marked in telemetry.

## Evaluation and benchmarking

The benchmark compares traditional local-only RAG, always-web retrieval and agentic corrective RAG across scenarios covering internal policy, troubleshooting, freshness, web fallback, privacy, injection resistance, ticket authorization and MCP failure handling. The default benchmark is offline and reproducible; live runs require explicit approval.

The following are historical results from the 93-response live benchmark run before the final targeted repairs. Each leg used the same 31-case historical dataset; these results are descriptive and must not be combined with later targeted datasets. The source commits were V1 `ea14d6f146dcf978c6adc039903b45c240f3a301`, V2.2 `b8b00416347f8e18c5eb2b0ecf31eaf1303a15b5`, and the simplified planner candidate `a26254b`.

| Approach | Responses | Descriptive correctness | Provider tokens | Estimated generation cost |
| --- | ---: | ---: | ---: | ---: |
| Traditional local-only RAG | 31 | 0.790 | Included in 44,216 total | Included in US$0.029672 total |
| Always-web RAG | 31 | 0.823 | Included in 44,216 total | Included in US$0.029672 total |
| Agentic corrective RAG | 31 | 0.758 | Included in 44,216 total | Included in US$0.029672 total |

Across the benchmark, 48 of 57 attempted web searches succeeded. Records also contain latency, token estimates, cost estimates, faithfulness, relevancy, citation validity, abstention and deterministic safety metrics. These descriptive results do not establish that agentic corrective RAG outperformed the alternatives.

A separate five-question pilot recorded 15 provider-generated responses, 6,657 provider-reported tokens, estimated generation cost of US$0.004007, average latency of 2,014.10 ms and 6 successful external evidence consumptions from 8 attempts. See [the sanitized pilot summary](data/evaluations/live_pilot_summary.md) and [quality report](data/evaluations/live_pilot_quality_report.md). This is a separate dataset, not an aggregate with the 93-response run.

The matched two-candidate comparison used 10 frozen questions per candidate: production control `a1271cd4cf486da72a250db5fe890c0cde15a0d4` and simplification experiment `a26254b`. Its judge coverage was incomplete and is preserved as such in [the final targeted artifacts](data/evaluations/v2/final_targeted_release_04b0003/); it is not used as a release score.

### Verified repaired release

The post-repair targeted retest used nine frozen synthetic cases: three mixed
internal/public retrieval cases, four ticket-confirmation cases and two
previously passing regressions. It recorded 100% required public retrieval
recall (4/4), 100% required internal recall (3/3), zero unnecessary public
retrieval in 5 prohibited cases, one authorized synthetic ticket creation and
zero unauthorized writes, confirmation replays or cross-session violations.
The cumulative measured provider expenditure was US$0.05488346. These are
targeted post-repair regression results, not independent held-out results, and
must not be combined with or substituted for the historical matched comparison.
See the [targeted release-readiness report](docs/TARGETED_RETEST_RELEASE_READINESS_2efd4a9.md).

### Final targeted live replay

The final repaired candidate was `66f632944cde95b8c4669579ebd90887d8306b2b`, merged into main as `5e47461551bdd0b8f92af9f514c7c94a57764c75`. Two fresh-state synthetic production replays passed after the fallback repair:

| Case | Routing and tools | Result | Provider cost |
| --- | --- | --- | ---: |
| FV-005 mixed Lenovo guidance and IT approval | `web`; `search_docs` + `web_search` | Internal policy and Lenovo citation both preserved; no validator findings | US$0.00285600 |
| LI-017 mixed Dell guidance and approval | `web`; `search_docs` + `web_search` | Dell guidance, IT authorization and citations preserved; no validator findings | US$0.00280080 |

The replay used GPT-4.1 mini, Tavily free-credit mode, 12,975 chat tokens and US$0.00576502 incremental OpenAI/embedding expenditure. Hosted LangSmith traces were readable for both cases. The final two-case artifacts, including sanitized pre-validation answers and the budget ledger, are in [final_targeted_release_04b0003](data/evaluations/v2/final_targeted_release_04b0003/). This is a two-case targeted replay, not a benchmark and not an aggregate performance score.

### Final release verification

The final merged application retains the deterministic planner production configuration (`IT_SUPPORT_ROUTING_MODE=planner`, `IT_SUPPORT_PLANNER_PROVIDER=0`) and GPT-4.1 mini generation. The final offline verification recorded **174 backend tests passed, 2 skipped**, **13 focused fallback tests passed**, and **18 frontend tests passed**; Ruff, ESLint, TypeScript, production build, npm audit and clean hosted `pip check` passed. PR #24 hosted CI run [#93](https://github.com/alidanmir/IT-Support-Assistant/actions/runs/53268054972) passed both backend and frontend jobs.

Production smoke verification covers health/release identity, frontend availability, anonymous session setup, authentication boundaries, policy catalog/PDF access, reset behavior and security boundaries. Ticket writes and additional paid provider calls are not part of the final smoke suite.

## Observability and LLMOps

Each request receives a UUID trace. Local and optional LangSmith traces record route and routing decisions, retrieval and evidence grading spans, MCP tool execution mode and status, provider usage and estimated cost, total latency and typed errors.

Tracing is metadata-only: prompts, completions, credentials, ticket contents, emails and private URLs are excluded. LangSmith failures never interrupt the chat path. Enable it with LANGSMITH_TRACING=true, LANGSMITH_API_KEY and optionally LANGSMITH_PROJECT.

DeepEval is an optional evaluation-only integration. Its verified scope covers representative quality diagnostics and deterministic context metrics; it is not required by the serving application.

## Security and governance

- The backend issues signed, expiring anonymous sessions automatically; provider credentials remain backend-only.
- Conversations are isolated by anonymous session and can be reset without resetting cumulative usage budgets.
- Created tickets retain session ownership; other sessions receive a not-found response.
- Ticket creation requires explicit confirmation independently of model flags.
- External queries reject credentials, identifiers, ticket IDs, private hosts, internal language and other confidential patterns.
- Public URLs are checked for allowed schemes, private/reserved IPs, DNS resolution and unsafe redirects.
- Request size, question length, request rate, concurrency, tool rounds, input tokens and cumulative tokens are bounded. The default generation limits are 8,000 estimated prompt tokens per model call, 2,000 output tokens per completion, and 250,000 cumulative generation tokens per anonymous session. Provider-reported usage replaces each round's reservation; when missing, the estimated reservation is charged. Earlier conversation turns are dropped as necessary, and historical retrieval payloads are not replayed. Current-turn evidence is compacted only in the model-facing copy, retaining source metadata for the API. These limits are not a provider billing cap and do not include MCP embedding calls or Tavily charges.
- Tickets, sessions and usage counters are process-local and may disappear on restart. In-memory limits reset after restarts/redeploys and cannot guarantee a provider billing cap. This demo does not provide an enterprise identity provider, durable database, shared distributed limiter or production ITSM integration.

## Technology stack

| Area | Implemented technologies and techniques |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, CSS, react-markdown, remark-gfm, rehype-sanitize |
| Backend | Python, FastAPI, Pydantic, Uvicorn, NDJSON streaming |
| LLM and embeddings | OpenAI GPT-4.1 mini, text-embedding-3-small |
| Agent orchestration | Custom single-agent workflow, deterministic retrieval planner, structured tool calling |
| Retrieval and storage | Corrective RAG, hybrid lexical/vector retrieval, ChromaDB, SQLite, NumPy, page-level PDF provenance |
| Context engineering | Evidence grading, ranking, deduplication, query transformation, context/token budgeting |
| MCP | FastMCP, stdio transport, three servers and six tools |
| Public research | Tavily, HTTPX, official-domain filtering, URL/DNS validation |
| Governance | Signed sessions, privacy screening, human-in-the-loop confirmation, replay prevention, fail-closed handling |
| Observability | Structured sanitized logs, optional metadata-only LangSmith tracing |
| Evaluation and experiment tracking | DeepEval (optional offline evaluation), MLflow (experiment tracking), reproducible benchmark scripts |
| Testing and CI/CD | pytest, frontend regression tests, Ruff, TypeScript, ESLint, pip check, npm audit, GitHub Actions |
| Deployment | Render backend, Vercel frontend |

LangSmith, MLflow and DeepEval are development/evaluation capabilities, not mandatory production serving dependencies. The production agent does not use LangGraph or LangChain.

## Local setup and deployment

~~~bash
git clone https://github.com/alidanmir/IT-Support-Assistant.git
cd IT-Support-Assistant
python -m pip install -r requirements.txt
cp .env.example .env
python scripts/ingest.py
uvicorn backend.main:app --reload
~~~

In a second terminal:

~~~bash
cd front
npm ci
npm run dev
~~~

Required or optional variables are documented in [.env.example](.env.example): OPENAI_API_KEY, TAVILY_API_KEY, LANGSMITH_API_KEY, LANGSMITH_TRACING, LANGSMITH_PROJECT, DEMO_SESSION_SECRET, DEMO_ALLOWED_ORIGINS and the DEMO_* request, token, concurrency and search limits. The public demo does not require an access code. In-memory session, IP and application limits reset on server restart and are protective estimates rather than a guaranteed provider billing cap.

Run the verification suite:

~~~bash
python -m pytest -q
python -m pytest -q tests/test_mcp_protocol.py
python -m ruff check backend src scripts tests
python -m pip check
cd front
npm run lint
npx tsc -b --pretty false
npm run build
npm audit --omit=dev
~~~

Deployment configuration lives in [render.yaml](render.yaml), [front/vercel.json](front/vercel.json) and [.github/workflows/ci.yml](.github/workflows/ci.yml). See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), [docs/EVALUATION.md](docs/EVALUATION.md) and [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md) for operational detail.

## Portfolio and demonstration guide

The [portfolio-ready project brief](docs/PORTFOLIO_READY.md) contains a concise
technical overview, recruiter-friendly architecture explanation, five-minute
walkthrough, representative questions, verified resume-ready accomplishments,
engineering trade-offs and the rationale for selecting the simplified planner.

## Repository structure

~~~text
backend/main.py              FastAPI routes, auth, sessions and response shaping
src/agent.py                 Single-agent orchestration and corrective routing
src/routing.py               Evidence grading and public-research eligibility
src/mcp_runtime.py           MCP stdio discovery and execution
src/knowledge_mcp_server.py  Knowledge MCP server
src/web_mcp_server.py        Web MCP server
src/ticket_mcp_server.py     Ticket MCP server
src/retrieval.py             SQLite/Chroma retrieval and ingestion
src/security.py              Query and public-URL safeguards
src/observability.py         Local and optional LangSmith metadata traces
front/src/App.tsx            React chat experience and citation cards
front/src/App.css            Responsive product styling
tests/                       Backend, MCP, security and release regressions
~~~


### Corrective retrieval and provider degradation

The planner retrieves internal evidence when required and independently plans public research when needed. Strong internal evidence cannot suppress an independent public requirement. Grading uses substantive term coverage, device/platform identifiers and
freshness rather than treating multiple PDF chunks as complete evidence. Incomplete
public guidance triggers a privacy-filtered web search within the three-call knowledge
budget. A pure internal policy or ticket request does not trigger public research.
After corrective retrieval, the model synthesizes the answer in a bounded generation
call, using the retrieved page numbers and external URLs.

When external evidence is unavailable or the model cannot generate an answer, the
application returns a clearly labelled, short extractive response, preserving retrieved
provenance instead of dumping policy pages. A transient streaming transport failure can
retry once without streaming; both attempts are independently accounted for by the
existing token reservation ledger. The API exposes a separate `generation_degraded`
flag and metadata-only trace decisions. The health endpoint exposes provider
configuration booleans (not credentials and not a live provider health guarantee).
