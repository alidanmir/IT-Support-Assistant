# IT Support Assistant

This repository is an enterprise-style portfolio implementation of an agentic
IT support copilot. It remains a demo: tickets are stored locally and are not
submitted to a real IT department.

AI-powered IT help desk that answers company policy questions, retrieves support tickets, and creates new tickets through a conversational interface.

Built with **React + TypeScript**, **FastAPI**, **OpenAI tool calling**, semantic retrieval with embeddings, and automated testing.

[Live Demo](https://it-support-assistant-theta.vercel.app) •
[Backend API](https://it-support-assistant-kmkm.onrender.com) •
[API Docs](https://it-support-assistant-kmkm.onrender.com/docs)

![React](https://img.shields.io/badge/React-TypeScript-61DAFB?logo=react&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi&logoColor=white)
![OpenAI](https://img.shields.io/badge/OpenAI-Tool%20Calling-412991)
![Pytest](https://img.shields.io/badge/tests-9%20passing-brightgreen)
![Vercel](https://img.shields.io/badge/frontend-Vercel-black?logo=vercel)
![Render](https://img.shields.io/badge/backend-Render-46E3B7)

---

## Live Application

![IT Support Assistant](docs/images/home.png)

The application supports three main workflows:

- Ask questions about company IT policies
- Look up existing support tickets
- Create new support tickets through a multi-turn conversation

---

## Demo

### Policy Search

Users can ask questions such as:

> Can I buy my own replacement docking station?

The assistant retrieves the most relevant IT policy using embeddings and cosine similarity.

The policy source is returned separately from the generated response and rendered as a structured badge.

![Policy Search](docs/images/policy-search.png)

---

### Ticket Lookup

Users can retrieve an existing support ticket by ID:

> What is the status of ticket DEMO-0010?

The backend retrieves the stored ticket and returns structured ticket data to the React frontend.

![Ticket Lookup](docs/images/ticket-lookup.png)

---

### Ticket Creation

Users can create a support ticket conversationally:

> Create a support ticket. My external monitor keeps disconnecting.

If information is missing, the assistant asks for the remaining details before creating the ticket.

Required information includes:

- Laptop model
- Docking station model
- Issue description
- Troubleshooting already attempted

Once complete, a new ticket is created and displayed as a structured card.

![Ticket Creation](docs/images/ticket-creation.png)

---

## Features

| Feature | Description |
|---|---|
| AI Support Chat | Conversational interface for IT support requests |
| Policy Retrieval | Semantic search using OpenAI embeddings |
| Tool Calling | LLM selects backend functions based on user intent |
| Ticket Lookup | Retrieves stored support tickets by ticket ID |
| Ticket Creation | Collects missing information before creating a ticket |
| Multi-turn Context | Maintains conversation history using session IDs |
| Structured Responses | Backend returns policy IDs and ticket objects separately from generated text |
| React UI | Displays policy badges and structured ticket cards |
| FastAPI Backend | Provides REST API communication between frontend and AI system |
| Persistent Local Storage | Demo tickets are written to JSON |
| Automated Testing | 9 pytest tests covering retrieval, tickets, and agent routing |
| Deployment | React on Vercel and FastAPI on Render |
| Corrective RAG | Multi-document evidence grading with conditional public research |
| MCP surfaces | Knowledge, Web and Ticket tools with explicit budgets |

---

## Tech Stack

### Frontend

- React
- TypeScript
- Vite
- CSS
- Fetch API

### Backend

- Python
- FastAPI
- Pydantic
- Uvicorn

### AI

- OpenAI API
- `gpt-4.1-mini`
- `text-embedding-3-small`
- Tool calling
- Embeddings
- Cosine similarity

### Data

- JSON
- NumPy

### Testing

- pytest

### Deployment

- Vercel — frontend
- Render — backend

---

## Architecture

```mermaid
flowchart LR
    A[User] --> B[React Frontend]
    B -->|HTTP / JSON| C[FastAPI Backend]

    C --> D[AI Agent]

    D --> E[Policy Search Tool]
    D --> F[Ticket Lookup Tool]
    D --> G[Ticket Creation Tool]

    E --> H[Embedding Retrieval]
    H --> I[policies.json]

    F --> J[demo_tickets.json]
    G --> J

    D --> K[OpenAI Model]

    C -->|Structured Response| B
```

The application exposes six actual MCP tools over stdio: `search_docs`,
`read_document`, `web_search`, `fetch_page`, `create_dock_ticket`, and
`get_ticket`. The FastAPI agent uses an MCP client session to initialize each
server, discover tools with `list_tools`, invoke them with `call_tool`, decode
structured responses, and close the subprocess/session after the request.
Corrective RAG provides evidence grading and source precedence; the single
agent performs conversation and intent orchestration.

For freshness-sensitive public technical questions, the backend performs the
corrective route itself: it searches internal evidence first, grades relevance,
completeness, and freshness, sanitizes a public query, and invokes the Web MCP
server only when the internal evidence is insufficient. This is enforced in
Python rather than delegated to the model prompt. If public research is
blocked or unavailable, the assistant abstains instead of asking the user to
authorize a search or guessing. Web citations are returned only from validated
retrieved URLs; internal policy sources remain separate from external sources.

The authenticated `POST /conversation/reset` endpoint clears only the current
conversation history. It preserves the signed session identity, ticket
ownership, and cumulative usage budgets. In-flight requests are discarded if
they finish after a reset, and stored tool results are compacted while keeping
complete assistant/tool message sequences.

## Local development

```bash
uv pip install -r requirements.txt
python scripts/ingest.py
uvicorn backend.main:app --reload
cd front && npm install && npm run dev
```

Set `OPENAI_API_KEY` for model and embedding calls. Set `TAVILY_API_KEY` only
when public research is needed. `data/policies.json` is migrated without
changing policy IDs or wording. Add Markdown, text, or PDF files under
`data/knowledge/` and rerun `python scripts/ingest.py`; missing authoritative
dates remain `unknown`.

Run `pytest`, `ruff check backend src scripts tests`, `cd front && npm run lint && npm run build`, and
`python scripts/benchmark.py --limit 10 --dry-run` for local validation. The benchmark
input is kept outside the searchable corpus and defaults to offline retrieval;
live paid runs require explicit approval.

### Portfolio verification

Use the isolated Python 3.11 environment `it-support-mcp` for backend commands:

```bash
conda run -n it-support-mcp python -m pytest -q
conda run -n it-support-mcp python -m ruff check backend src scripts tests
conda run -n it-support-mcp python scripts/benchmark.py --limit 10 --dry-run
conda run -n it-support-mcp python scripts/evaluate.py
cd front && npm ci && npm run lint && npx tsc -b --pretty false && npm run build
```

Start the backend with `conda run -n it-support-mcp uvicorn backend.main:app --reload`
and the frontend with `cd front && npm run dev`. Tickets are local demo records;
use synthetic data for demonstrations and never enter real credentials or
private identifiers in web-research prompts.

Deployment configuration is prepared in `render.yaml`, `front/vercel.json`, and
`.github/workflows/ci.yml`; no public deployment is performed by local CI.
Observability and evaluation details are in `docs/OBSERVABILITY.md` and
`docs/EVALUATION.md`.

### Final live-verification status

The corrected live pilot produced 15 provider-generated responses across the
same five questions and three approaches, with Tavily available for the
limited free-allowance run. It used 6,657 provider-reported tokens and an
application estimate of US$0.004007; web retrieval succeeded for 6 of 8
attempts. The pilot is descriptive and is not evidence of a statistically
significant improvement.

The larger eligible knowledge benchmark completed 31 scenarios x 3 approaches
(93 generated responses), excluding transactional, security, authorization,
injection, and multi-turn scenarios from paid comparative scoring. It used
44,216 provider-reported tokens, estimated generation cost US$0.029672, and
48 successful web searches from 57 attempts. Descriptive correctness was
0.790 for local-only RAG, 0.823 for always-web RAG, and 0.758 for agentic
corrective RAG. These scores depend on the repository's deterministic metric
definitions and must not be presented as statistically significant results.

LangSmith live verification received request roots and parent-linked child
runs in project `it-support-assistant`; root metadata included request IDs,
latency, provider token totals and estimated cost, while trace inputs remained
metadata-only. The verified application traces covered policy retrieval,
external research routing, evidence grading, response generation, and
isolated ticket operations. DeepEval 2.9.7 executed in the dedicated
`it-support-eval` environment using `sentry-sdk<3`. On one representative
sample per approach, deterministic context metrics were valid; model-judged
GEval correctness ranged from 0.474 to 0.908. These samples are diagnostic,
not benchmark estimates.

The application environment contains production dependencies plus LangSmith;
DeepEval remains evaluation-only. See
`data/evaluations/live_pilot_summary.md` and
`data/evaluations/live_pilot_quality_report.md` for sanitized results and the
root-cause analysis. The API also enforces bounded request bodies and inputs,
per-process request limiting, signed demo sessions, session/history caps, and
upstream tool timeouts. These safeguards are suitable for a portfolio demo but
do not replace a production identity provider, shared edge rate limiter, or
durable authorization store.

Approval-gated full benchmark command:

```bash
conda run -n it-support-mcp python scripts/benchmark.py \
  --limit 50 --live-pilot --output data/evaluations/full-live.jsonl
```

For planning, reserve at least US$5 for OpenAI evaluation calls plus any Tavily
plan charge. Using this repository's configured `gpt-4.1-mini` accounting
rates, 150 generated answers at a conservative 3,000 input and 500 output
tokens each are approximately US$0.30; the remaining allowance covers
embeddings, retries, evaluator calls, and provider-specific web charges.
Confirm the actual provider budget before running the command. The command is
not an approval to execute paid workloads.

### Resume bullet suggestions

- Built an MCP-enabled IT support copilot with policy retrieval, privacy-safe web fallback, ticket authorization, duplicate prevention, and React/FastAPI delivery.
- Added metadata-only request tracing with MCP spans, token/cost accounting, request correlation, and graceful optional LangSmith integration.
- Created a reproducible 50-scenario evaluation and three-way RAG benchmark covering correctness, faithfulness, citation validity, abstention, latency, tokens, and estimated cost.

### Security and limitations

Public queries are deterministically screened for credentials, identifiers,
private hosts, internal URLs and ticket data. Web pages are untrusted evidence,
not instructions. Internal policy takes precedence over public guidance. The
demo uses lightweight access-code authentication and per-session ticket
authorization, but it has no enterprise identity provider or durable hosted
database. Local SQLite/JSON storage may be ephemeral on Render unless a
persistent disk is configured. Pricing and API cost are not claimed unless a
run records them.

The deployed architecture is:

```text
User Browser
     |
     v
Vercel
React + TypeScript
     |
     | HTTPS / JSON
     v
Render
FastAPI + Python
     |
     v
AI Agent
   /     \
  v       v
Policy   Ticket
Search    Tools
```

---

## How It Works

### 1. React Frontend

The frontend handles:

- chat messages
- loading state
- conversation display
- source badges
- ticket cards
- session IDs
- communication with the FastAPI backend

The frontend sends requests to:

```text
POST /chat
```

Example request:

```json
{
  "question": "What is the status of ticket DEMO-0010?",
  "session_id": "example-session-id"
}
```

---

### 2. FastAPI Backend

FastAPI acts as the bridge between the React interface and the AI system.

The backend:

1. Receives the user message
2. Finds or creates the conversation session
3. Passes the message to the AI agent
4. Executes any requested tools
5. Extracts structured tool results
6. Sends the final response back to React

Example response:

```json
{
  "response": "Ticket DEMO-0010 is currently open.",
  "session_id": "example-session-id",
  "source_id": null,
  "ticket": {
    "ticket_id": "DEMO-0010",
    "status": "open",
    "laptop_model": "Dell Latitude 5420",
    "docking_station_model": "Dell WD19",
    "issue_description": "External monitor keeps disconnecting.",
    "troubleshooting_steps": "Reseated the HDMI cable and restarted the dock."
  }
}
```

Returning structured data allows React to create dedicated UI components instead of trying to extract information from generated text.

---

## AI Agent

The main agent logic lives in:

```text
src/agent.py
```

The agent receives:

- the user message
- previous conversation history
- available tools
- indexed policy data

The LLM does not directly execute Python functions.

Instead:

```text
User Request
     |
     v
LLM
     |
     | requests a tool
     v
agent.py
     |
     v
Python Function
     |
     | returns result
     v
LLM
     |
     v
Final Response
```

---

## Tool Calling

The model has access to three tools:

### `search_it_policy`

Used for company IT policy questions.

Examples:

- Can I buy my own replacement dock?
- How do I reset my password?
- What should I do if my VPN fails?

---

### `get_ticket`

Used when a user asks for the status or details of an existing ticket.

Example:

```text
What is the status of DEMO-0010?
```

---

### `create_dock_ticket`

Used when the user wants to create a docking-station support ticket.

The tool requires:

```text
laptop_model
docking_station_model
issue_description
troubleshooting_steps
```

The assistant asks for any missing information before calling the tool.

---

## Semantic Policy Retrieval

Company IT policies are stored in:

```text
data/policies.json
```

When the backend starts:

1. Policy text is loaded
2. Each policy is converted into an embedding
3. The embeddings are stored in memory

When a user asks a policy question:

1. The user's question is converted into an embedding
2. The query vector is compared against every policy vector
3. Cosine similarity calculates the semantic similarity
4. The highest-scoring policy is returned

Conceptually:

```text
User Question
     |
     v
Embedding
     |
     v
Compare with policy embeddings
     |
     v
Cosine Similarity
     |
     v
Best Matching Policy
```

Example:

```text
"Can I buy my own replacement docking station?"
                     |
                     v
                   IT-001
```

The retrieval similarity score is used for ranking and is not treated as model confidence.

---

## Ticket System

Demo support tickets are stored in:

```text
data/demo_tickets.json
```

Example ticket:

```json
{
  "ticket_id": "DEMO-0011",
  "status": "open",
  "laptop_model": "Lenovo ThinkPad T14",
  "docking_station_model": "Lenovo USB-C Dock Gen 2",
  "issue_description": "External monitor keeps disconnecting.",
  "troubleshooting_steps": "Reseated the monitor cable and restarted the dock."
}
```

When a new ticket is created:

```text
Load existing tickets
       |
       v
Find largest ticket number
       |
       v
Generate next ID
       |
       v
Create ticket dictionary
       |
       v
Append ticket
       |
       v
Write updated JSON file
```

---

## Conversation Sessions

HTTP requests are independent from each other.

To maintain conversation context, the backend assigns each conversation a:

```text
session_id
```

The React frontend stores this ID and sends it with future messages.

Example:

```text
Message 1
"Create a support ticket. My monitor disconnects."
        |
        v
Backend creates session
        |
        v
Assistant asks for missing details
        |
        v
React stores session_id
        |
        v
Message 2 + same session_id
"My laptop is a ThinkPad T14..."
        |
        v
Backend retrieves previous history
```

This allows multi-turn ticket creation to work across separate HTTP requests.

---

## Project Structure

```text
IT-Support-Assistant/
│
├── backend/
│   └── main.py
│
├── data/
│   ├── demo_tickets.json
│   └── policies.json
│
├── front/
│   ├── public/
│   ├── src/
│   │   ├── App.tsx
│   │   ├── App.css
│   │   ├── index.css
│   │   └── main.tsx
│   ├── package.json
│   ├── package-lock.json
│   ├── index.html
│   └── vite.config.ts
│
├── src/
│   ├── __init__.py
│   ├── agent.py
│   ├── retrieval.py
│   ├── tickets.py
│   └── tools.py
│
├── tests/
│   ├── test_agent.py
│   ├── test_retrieval.py
│   └── test_tickets.py
│
├── .env.example
├── .gitignore
├── .python-version
├── README.md
└── requirements.txt
```

---

## Running Locally

### 1. Clone the Repository

```bash
git clone https://github.com/alidanmir/IT-Support-Assistant.git
cd IT-Support-Assistant
```

---

### 2. Install Backend Dependencies

```bash
python -m pip install -r requirements.txt
```

---

### 3. Configure the API Key

Create:

```text
.env
```

in the project root.

Add:

```text
OPENAI_API_KEY=your_api_key_here
```

Do not commit this file.

The repository includes:

```text
.env.example
```

as a configuration example.

---

### 4. Start the FastAPI Backend

```bash
python -m uvicorn backend.main:app --reload
```

Backend:

```text
http://127.0.0.1:8000
```

API documentation:

```text
http://127.0.0.1:8000/docs
```

---

### 5. Install Frontend Dependencies

Open another terminal:

```bash
cd front
npm install
```

---

### 6. Start the React Frontend

```bash
npm run dev
```

The application will normally run at:

```text
http://localhost:5173
```

---

## Testing

The project currently contains nine automated tests.

Run:

```bash
python -m pytest -v
```

Current result:

```text
9 passed
```

### Ticket Tests

- ticket data loads as a list
- existing tickets can be retrieved
- missing tickets return an error

### Retrieval Tests

- docking-station questions return `IT-001`
- password questions return `IT-002`
- VPN questions return `IT-003`

### Agent Tests

- policy questions trigger `search_it_policy`
- ticket status questions trigger `get_ticket`
- missing ticket IDs cause the assistant to ask for the ID instead of inventing one

---

## Deployment

### Frontend

Hosted on **Vercel**:

https://it-support-assistant-theta.vercel.app

Vercel serves the compiled React frontend to the user's browser.

---

### Backend

Hosted on **Render**:

https://it-support-assistant-kmkm.onrender.com

API documentation:

https://it-support-assistant-kmkm.onrender.com/docs

Render runs the FastAPI Python server.

---

## Deployment Architecture

```text
GitHub
   |
   +--------------------------+
   |                          |
   v                          v
Vercel                     Render
Frontend                   Backend
React                      FastAPI
   |                          |
   +---------- HTTPS ---------+
                              |
                              v
                         OpenAI API
```

Both Vercel and Render are connected to GitHub and automatically redeploy when changes are pushed to the repository.

---

## Security

The OpenAI API key is never stored in the repository.

The local `.env` file is excluded through:

```text
.gitignore
```

Production uses the `OPENAI_API_KEY` environment variable configured directly in Render.

CORS restricts API requests to approved frontend origins. The public demo uses
a backend-only `DEMO_ACCESS_CODE` to issue an expiring signed session token;
the code and signing secret are never sent to the frontend bundle. `/` remains
available for health checks, while `/chat` requires the bearer token.

The backend applies conservative process-local limits for session/client/
application requests, estimated input and cumulative tokens, output tokens,
concurrency, tool rounds, Tavily searches, request size, and conversation
history. Failed access-code attempts are rate-limited. These limits protect a
demo but are not guaranteed provider billing caps and reset on restart.

Created demo tickets are associated with the authenticated session. A ticket
created by one demo session cannot be looked up by another session; the seeded
synthetic records are demonstration fixtures. Ticket storage remains local and
ephemeral.

---

## Important Demo Limitation

The ticket system currently uses:

```text
data/demo_tickets.json
```

for storage.

This works locally, but the deployed Render filesystem is not intended to act as permanent application storage.

Tickets created in the public demo may disappear after a server restart or redeployment.

A production version would replace JSON storage with a persistent database such as PostgreSQL.

See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for environment variables,
deployment steps, smoke tests, and rollback instructions.

---

## What I Learned

This project gave me practical experience with:

- building AI agents
- OpenAI tool calling
- embeddings
- semantic retrieval
- cosine similarity
- multi-turn conversation state
- session IDs
- connecting LLMs to Python functions
- structured AI responses
- FastAPI REST APIs
- React
- TypeScript
- frontend/backend communication
- asynchronous API requests
- persistent application data
- pytest testing
- Git and GitHub
- CORS
- environment variables
- Vercel deployment
- Render deployment

---

## Future Improvements

Potential improvements include:

- PostgreSQL ticket storage
- durable authentication and user accounts
- individual user accounts
- technician assignment
- ticket priority
- ticket severity
- timestamps
- ticket resolution history
- additional IT policies
- support for more issue categories
- searchable ticket dashboard
- conversation persistence in a database
- real ServiceNow integration
- Jira Service Management integration
- admin dashboard
- production logging and monitoring

---

## Disclaimer

This project is a portfolio and development demonstration.

Support tickets created by the assistant are local demo tickets and are not submitted to a real IT department.
