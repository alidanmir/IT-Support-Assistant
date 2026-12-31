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
`python scripts/evaluate.py` for deterministic metrics. LangSmith is installed
only from `requirements-observability.txt`, never from production requirements.
