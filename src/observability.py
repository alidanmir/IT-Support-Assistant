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
        allowed = {"route", "tool", "model", "status", "source_id", "count", "mode", "error_type",
                   "request_id", "latency_ms", "span_count", "error_count", "estimated_cost_usd",
                   "prompt_tokens", "completion_tokens", "total_tokens", "relevance", "completeness",
                   "freshness", "needs_web", "needs_full_document", "has_local_results", "web_used",
                   "web_status", "forced", "provider_status", "missing_technical_identifiers", "generation_degraded",
                   "primary_intent", "intent_count", "requirement_count", "private_information", "ambiguous",
                   "query_transform_status", "authority", "applicability", "consistency", "source_class",
                   "valid", "material_failure", "finding_count", "context_token_count", "evidence_count",
                   "regeneration_count", "failing_stage", "fallback_reason", "finding_codes"}
        return {key: _safe_metadata(item) for key, item in value.items() if key in allowed}
    return type(value).__name__


class _LangSmithSink:
    """Best-effort LangSmith root run; importing it is optional in production."""

    def __init__(self, request_id):
        self.run = None
        self.run_id = uuid.UUID(request_id)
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
                id=self.run_id,
            )
            self.run = True
        except Exception:
            self.run = None

    def finish(self, outputs, error=None):
        if self.run is None:
            return
        try:
            self.client.update_run(
                self.run_id,
                outputs=_safe_metadata(outputs),
                error=type(error).__name__ if error else None,
            )
        except Exception:
            pass

    def start_span(self, name, kind, metadata):
        if self.run is None:
            return None
        try:
            child_id = uuid.uuid4()
            self.client.create_run(
                name=name,
                run_type="tool" if kind in {"mcp_tool", "retrieval"} else "chain",
                inputs=_safe_metadata(metadata),
                serialized={"name": name, "kind": kind},
                project_name=os.getenv("LANGSMITH_PROJECT", "it-support-assistant"),
                id=child_id,
                parent_run_id=self.run_id,
            )
            return child_id
        except Exception:
            return None

    def finish_span(self, child, span, error=None):
        if child is None:
            return
        try:
            self.client.update_run(
                child,
                outputs={"status": "error" if error else "completed", "latency_ms": span.get("latency_ms")},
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
        self.generation_degraded = False
        self.regeneration_count = 0
        self._sink = _LangSmithSink(self.request_id)

    @contextmanager
    def span(self, name, kind="custom", metadata=None):
        started = time.perf_counter()
        span = {"name": name, "kind": kind, "metadata": _safe_metadata(metadata or {})}
        child = self._sink.start_span(name, kind, metadata or {})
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
            self._sink.finish_span(child, span, None if span["status"] == "completed" else RuntimeError(span.get("error_type", "span_error")))

    def record_usage(self, usage, model=None):
        if usage is None:
            return
        if hasattr(usage, "model_dump"):
            data = usage.model_dump()
        elif isinstance(usage, dict):
            data = usage
        else:
            data = vars(usage)
        prompt = int(data.get("prompt_tokens", data.get("input_tokens", 0)) or 0)
        completion = int(data.get("completion_tokens", data.get("output_tokens", 0)) or 0)
        total = int(data.get("total_tokens", prompt + completion) or 0)
        self.usage["prompt_tokens"] += prompt
        self.usage["completion_tokens"] += completion
        self.usage["total_tokens"] += total
        self.usage["model"] = model

    def record_error(self, error, span="request"):
        self.errors.append({"span": span, "error_type": type(error).__name__})

    def record_tool(self, name, duration_ms=0, status="completed", execution=None):
        self.tools.append({
            "name": name,
            "duration_ms": round(duration_ms, 2),
            "status": status,
            "execution": execution or "unknown",
        })

    def record_decision(self, metadata, name="routing"):
        span = {
            "name": name,
            "kind": "routing",
            "metadata": _safe_metadata(metadata),
            "status": "completed",
            "latency_ms": 0,
        }
        child = self._sink.start_span(name, "routing", metadata)
        self.spans.append(span)
        self._sink.finish_span(child, span)

    def finish(self, route, **extra):
        record = {"request_id": self.request_id, "route": route, "tools": self.tools,
                  "spans": self.spans,
                  "usage": self.usage,
                  "estimated_cost_usd": self.estimated_cost_usd(),
                  "errors": self.errors, "generation_degraded": self.generation_degraded,
                  "regeneration_count": self.regeneration_count,
                  "latency_ms": round((time.perf_counter() - self.started) * 1000, 2), **extra}
        self._sink.finish({
            "status": "error" if self.errors else "completed",
            "request_id": self.request_id,
            "latency_ms": record["latency_ms"],
            "span_count": len(self.spans),
            "error_count": len(self.errors),
            "generation_degraded": self.generation_degraded,
            "regeneration_count": self.regeneration_count,
            "prompt_tokens": self.usage["prompt_tokens"],
            "completion_tokens": self.usage["completion_tokens"],
            "total_tokens": self.usage["total_tokens"],
            "estimated_cost_usd": record["estimated_cost_usd"],
        }, self.errors[0] if self.errors else None)
        logger.info(json.dumps(record, separators=(",", ":")))
        return record

    def estimated_cost_usd(self):
        model = self.usage.get("model") or "gpt-4.1-mini"
        default_in, default_out = MODEL_PRICES.get(model, (0.40, 1.60))
        input_price = float(os.getenv("IT_SUPPORT_INPUT_COST_PER_MILLION", default_in))
        output_price = float(os.getenv("IT_SUPPORT_OUTPUT_COST_PER_MILLION", default_out))
        return round((self.usage["prompt_tokens"] * input_price + self.usage["completion_tokens"] * output_price) / 1_000_000, 8)
