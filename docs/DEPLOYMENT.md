# Secure demo deployment

This portfolio deployment issues lightweight signed, expiring anonymous sessions.
The signing secret is used only by the FastAPI backend and is never embedded in
the Vercel bundle.

## Environment variables

Configure these in Render, never in committed files:

- `OPENAI_API_KEY` — required for chat and embeddings.
- `TAVILY_API_KEY` — optional public research provider.
- `LANGSMITH_API_KEY`, `LANGSMITH_TRACING`, `LANGSMITH_PROJECT` — optional metadata-only tracing.
- `IT_SUPPORT_ROUTING_MODE=planner` — selects the deterministic lightweight retrieval planner.
- `IT_SUPPORT_PLANNER_PROVIDER=0` — keeps the experimental provider-based planner disabled.
- `DEMO_SESSION_SECRET` — long random secret used to sign session tokens.
- `DEMO_ALLOWED_ORIGINS` — comma-separated frontend origins; production should contain only the Vercel URL.
- `DEMO_ALLOWED_ORIGIN_REGEX` — narrowly scoped Vercel preview-origin pattern; keep it restricted to this project slug.
- `DEMO_SESSION_ISSUES_PER_MINUTE` — anonymous session issuance limit per client.

The remaining `DEMO_*` variables in `.env.example` configure conservative
request, token, concurrency, tool, and Tavily limits. Application estimates
are protective controls, not guaranteed provider billing caps.

Defaults and production environment overrides:
- `DEMO_MAX_INPUT_TOKENS=8000` (estimated prompt including system instructions, tools, conversation and evidence)
- `DEMO_MAX_OUTPUT_TOKENS=2000` (per model completion)
- `DEMO_MAX_CUMULATIVE_TOKENS=250000` (generation tokens per anonymous session)
- Provider-reported generation usage reconciles each round; interrupted/unreported calls conservatively retain their estimated reservation. Embedding/token usage from MCP subprocesses and Tavily billing are outside this chat-generation ledger.
- Older conversational turns and retrieved payloads are pruned without changing the visible chat. Conversation reset does not reset usage.
- Existing manually created Render services may retain old dashboard values. When `DEMO_TOKEN_LIMITS_CONFIG_VERSION` is unset, the historical defaults (1,200 / 800 / 20,000) automatically migrate to the new values above; other custom overrides remain respected. Set `DEMO_TOKEN_LIMITS_CONFIG_VERSION=2` for explicitly configured limits, including when intentionally restoring a historical value. The public health response at `/` exposes effective non-secret token limits for rollout verification.

Configure `VITE_API_URL` in Vercel as the Render API origin, for example
`https://it-support-assistant-kmkm.onrender.com`. Do not configure provider
keys or session secrets in Vercel.

## Deployment steps

1. Create or select the Render web service from `render.yaml`.
2. Add the required secret environment variables in Render and generate a
   unique `DEMO_SESSION_SECRET`.
3. Set `DEMO_ALLOWED_ORIGINS` to the exact Vercel production URL.
4. Verify the Render environment reports `routing_mode=planner` and
   `planner_provider_configured=false` at `/`; this endpoint exposes booleans,
   never secret values.
5. Verify Render health at `/`; this endpoint is intentionally public.
6. Configure Vercel's `VITE_API_URL`, build with `npm run build`, and preserve
   the existing project/domain.
7. Open the Vercel site; it creates an anonymous session automatically, then run the smoke test.

## Smoke test

- The chat interface appears without an access-code screen.
- The frontend requests a signed anonymous session; chat requests include its bearer token.
- Health works without a token, while `/chat` and `/chat/stream` return `401` without one.
- Ask a policy question and verify text appears incrementally, followed by the finalized policy source.
- Check the browser network panel: `POST /chat/stream` should have content type `application/x-ndjson` and successive delta frames. Confirm the stream is not buffered by the hosting proxy.
- Ask `What is the latest official Dell WD19 firmware guidance?`; verify the
  backend searches local evidence, automatically performs safe public fallback
  when local evidence is insufficient, and returns clickable external sources
  without asking for permission.
- While an answer is streaming, use `+ New conversation`; verify no stale text or sources appear and the anonymous session ID stays the same,
  the backend history is cleared, and usage counters are unchanged.
- Create a synthetic ticket only after explicit confirmation, then look it up
  in the same session.
- Open a separate browser session and verify the first session's created ticket is not
  accessible.
- Confirm rate-limit and provider-unavailable messages are understandable.
- If LangSmith tracing is enabled, verify traces contain metadata-only request
  roots and child spans for retrieval, grading, routing, and tool execution;
  prompts, answers, credentials, and private identifiers must not appear.

## Rollback and hosting limits

Rollback the Render service and Vercel project independently to the previous
successful deployment for the last known-good commit. If a Git rollback is
needed, revert the release merge through a reviewed commit; do not force-push
or edit production secrets during rollback. After rollback, verify `/`, the
frontend, and the routing booleans before reopening traffic.

The free Render tier can cold-start, sleep, and have limited memory. ChromaDB,
SQLite, session state, rate counters, and demo tickets are local/ephemeral;
they can disappear after restart or redeploy. Limits are process-local and do
not coordinate across multiple instances. They protect the demo from ordinary
abuse but do not guarantee an OpenAI billing cap. A durable database, shared
limiter, production identity provider, and edge protection would be required
beyond this portfolio demo.
