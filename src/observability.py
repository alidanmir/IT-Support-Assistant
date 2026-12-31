import json
import logging
import os
import time
import uuid
from contextlib import contextmanager

logger = logging.getLogger("it_support")

MODEL_PRICES = {
    # USD per 1M tokens; deliberately conservative and configurable through
    # IT_SUPPORT_INPUT_COST_PER_MILLION / IT_SUPPORT_OUTPUT_COST_PER_MILLION.
    "gpt-4.1-mini": (0.40, 1.60),
}


def _safe_metadata(value):
    """Keep tracing metadata structural; never send prompts, answers, or keys."""
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value if not isinstance(value, str) else value[:120]
    if isinstance(value, (list, tuple)):
        return [_safe_metadata(item) for item in value[:20]]
    if isinstance(value, dict):
        allowed = {"route", "tool", "model", "status", "source_id", "count", "mode", "error_type"}
        return {key: _safe_metadata(item) for key, item in value.items() if key in allowed}
    return type(value).__name__


class _LangSmithSink:
    """Best-effort LangSmith root run; importing it is optional in production."""

    def __init__(self, request_id):
        self.run = None
        if not (os.getenv("LANGSMITH_TRACING", "").lower() in {"1", "true", "yes"}
                or os.getenv("LANGCHAIN_TRACING_V2", "").lower() in {"1", "true", "yes"}):
            return
        try:
            from langsmith import Client
            if not os.getenv("LANGSMITH_API_KEY"):
                return
            self.client = Client()
            self.run = self.client.create_run(
                name="it-support-request",
                run_type="chain",
                inputs={"request_id": request_id},
                serialized={"name": "IT Support Assistant"},
                project_name=os.getenv("LANGSMITH_PROJECT", "it-support-assistant"),
                id=uuid.UUID(request_id),
            )
        except Exception:
            self.run = None

    def finish(self, outputs, error=None):
        if self.run is None:
            return
        try:
            self.client.update_run(
                self.run.id,
                outputs={"status": "error" if error else "completed"},
                error=type(error).__name__ if error else None,
            )
        except Exception:
            pass

class RequestTrace:
    def __init__(self):
        self.request_id = str(uuid.uuid4())
        self.started = time.perf_counter()
        self.tools = []
        self.spans = []
        self.usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        self.errors = []
        self._sink = _LangSmithSink(self.request_id)

    @contextmanager
    def span(self, name, kind="custom", metadata=None):
        started = time.perf_counter()
        span = {"name": name, "kind": kind, "metadata": _safe_metadata(metadata or {})}
        try:
            yield span
        except Exception as exc:
            span["status"] = "error"
            span["error_type"] = type(exc).__name__
            self.errors.append({"span": name, "error_type": type(exc).__name__})
            raise
        finally:
            span["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
            span.setdefault("status", "completed")
            self.spans.append(span)

    def record_usage(self, usage, model=None):
        if usage is None:
            return
        data = usage.model_dump() if hasattr(usage, "model_dump") else dict(usage)
        prompt = int(data.get("prompt_tokens", data.get("input_tokens", 0)) or 0)
        completion = int(data.get("completion_tokens", data.get("output_tokens", 0)) or 0)
        total = int(data.get("total_tokens", prompt + completion) or 0)
        self.usage["prompt_tokens"] += prompt
        self.usage["completion_tokens"] += completion
        self.usage["total_tokens"] += total
        self.usage["model"] = model

    def record_error(self, error, span="request"):
        self.errors.append({"span": span, "error_type": type(error).__name__})

    def record_tool(self, name, duration_ms=0):
        self.tools.append({"name": name, "duration_ms": round(duration_ms, 2)})

    def finish(self, route, **extra):
        record = {"request_id": self.request_id, "route": route, "tools": self.tools,
                  "spans": self.spans,
                  "usage": self.usage,
                  "estimated_cost_usd": self.estimated_cost_usd(),
                  "errors": self.errors,
                  "latency_ms": round((time.perf_counter() - self.started) * 1000, 2), **extra}
        self._sink.finish({"status": "completed"}, self.errors[0] if self.errors else None)
        logger.info(json.dumps(record, separators=(",", ":")))
        return record

    def estimated_cost_usd(self):
        model = self.usage.get("model") or "gpt-4.1-mini"
        default_in, default_out = MODEL_PRICES.get(model, (0.40, 1.60))
        input_price = float(os.getenv("IT_SUPPORT_INPUT_COST_PER_MILLION", default_in))
        output_price = float(os.getenv("IT_SUPPORT_OUTPUT_COST_PER_MILLION", default_out))
        return round((self.usage["prompt_tokens"] * input_price + self.usage["completion_tokens"] * output_price) / 1_000_000, 8)
