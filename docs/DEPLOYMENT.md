# Secure demo deployment

This portfolio deployment uses a lightweight access code and signed,
expiring demo sessions. The access code and signing secret are checked only by
the FastAPI backend; neither is embedded in the Vercel bundle.

## Environment variables

Configure these in Render, never in committed files:

- `OPENAI_API_KEY` — required for chat and embeddings.
- `TAVILY_API_KEY` — optional public research provider.
- `LANGSMITH_API_KEY`, `LANGSMITH_TRACING`, `LANGSMITH_PROJECT` — optional metadata-only tracing.
- `DEMO_ACCESS_CODE` — private code shown to approved demo viewers.
- `DEMO_SESSION_SECRET` — long random secret used to sign session tokens.
- `DEMO_ALLOWED_ORIGINS` — comma-separated frontend origins; production should contain only the Vercel URL.
- `DEMO_AUTH_ATTEMPTS_PER_MINUTE` — failed access-code attempt limit per client.

The remaining `DEMO_*` variables in `.env.example` configure conservative
request, token, concurrency, tool, and Tavily limits. Application estimates
are protective controls, not guaranteed provider billing caps.

Configure `VITE_API_URL` in Vercel as the Render API origin, for example
`https://it-support-assistant-kmkm.onrender.com`. Do not configure provider
keys or `DEMO_ACCESS_CODE` in Vercel.

## Deployment steps

1. Create or select the Render web service from `render.yaml`.
2. Add the required secret environment variables in Render and generate a
   unique `DEMO_SESSION_SECRET`.
3. Set `DEMO_ALLOWED_ORIGINS` to the exact Vercel production URL.
4. Verify Render health at `/`; this endpoint is intentionally public.
5. Configure Vercel's `VITE_API_URL`, build with `npm run build`, and preserve
   the existing project/domain.
6. Open the Vercel site, enter the demo access code, and run the smoke test.

## Smoke test

- The access screen appears before chat.
- A wrong code returns an error and repeated failures are rate-limited.
- A valid code starts a session; chat requests include a bearer token.
- Health works without a token, while `/chat` returns `401` without one.
- Ask a policy question and verify a policy source is shown.
- Ask `What is the latest official Dell WD19 firmware guidance?`; verify the
  backend searches local evidence, automatically performs safe public fallback
  when local evidence is insufficient, and returns clickable external sources
  without asking for permission.
- Use `+ New conversation`; verify the authenticated session ID stays the same,
  the backend history is cleared, and a new request does not inherit the prior
  conversation.
- Create a synthetic ticket only after explicit confirmation, then look it up
  in the same session.
- Start a second session and verify the first session's created ticket is not
  accessible.
- Confirm rate-limit and provider-unavailable messages are understandable.
- If LangSmith tracing is enabled, verify traces contain metadata-only request
  roots and child spans for retrieval, grading, routing, and tool execution;
  prompts, answers, credentials, and private identifiers must not appear.

## Rollback and hosting limits

Rollback by selecting the previous successful commit in the Render and Vercel
deployment histories, or by reverting the feature branch through a reviewed
commit. Do not force-push or edit production secrets during rollback.

The free Render tier can cold-start, sleep, and have limited memory. ChromaDB,
SQLite, session state, rate counters, and demo tickets are local/ephemeral;
they can disappear after restart or redeploy. Limits are process-local and do
not coordinate across multiple instances. A durable database, shared limiter,
production identity provider, and edge protection would be required beyond
this portfolio demo.
