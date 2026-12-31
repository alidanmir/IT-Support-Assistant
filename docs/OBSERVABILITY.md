# Observability

Each API request gets a UUID request ID. The local trace records route, latency,
MCP/tool spans, retrieval/response span names, errors, actual OpenAI usage when
the provider returns it, and an estimated USD cost. Cost rates are configurable
with `IT_SUPPORT_INPUT_COST_PER_MILLION` and
`IT_SUPPORT_OUTPUT_COST_PER_MILLION`.

Tracing is metadata-only: prompts, completions, credentials, ticket contents,
emails, and private URLs are not sent to logs or LangSmith. Set
`LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, and optionally
`LANGSMITH_PROJECT` to enable the optional LangSmith root run. If the package,
key, or service is unavailable, the application continues with local traces.

Run `python scripts/benchmark.py --limit 5 --dry-run` for an offline pilot and
`python scripts/evaluate.py` for deterministic metrics. LangSmith is included
in the production requirements and Render installs it through
`requirements.txt`; the observability requirements file remains useful for
standalone evaluation environments.

The API applies lightweight deployment guards: 64 KiB request bodies, 4,000
question characters, 128-character session IDs, 40 retained messages per
session, 30 chat requests per minute per process/IP, a 1,000-session in-memory
cap, 30-second OpenAI timeouts, and 15-second MCP tool timeouts. The rate limit
is per-process; a public multi-instance deployment still needs an edge/API
gateway limit. In-memory session, IP and application limits reset after restart
or redeploy and cannot guarantee a provider billing cap.
