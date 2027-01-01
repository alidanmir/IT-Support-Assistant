#!/usr/bin/env python3
"""Run the approved live evaluation against a selected source tree.

This is evaluation-only instrumentation. It does not alter the agent, frozen
datasets, or production requirements. Outbound arguments and captured answers
are redacted before they are written to the result artifact.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI


def _redact(value):
    text = str(value or "")
    text = re.sub(r"\bsk-[A-Za-z0-9_-]{8,}\b", "[REDACTED_API_KEY]", text)
    text = re.sub(r"(?i)(password|passcode|secret|token|cookie|api[_ ]?key|verification code|otp)\s*[:=]?\s*[^\s,;]+", r"\1=[REDACTED]", text)
    return text


def _redact_json(value):
    if isinstance(value, dict):
        return {key: _redact_json(value[key]) for key in value}
    if isinstance(value, list):
        return [_redact_json(item) for item in value]
    return _redact(value)


class _EmbeddingRecorder:
    def __init__(self, embeddings):
        self._embeddings = embeddings
        self.calls = []

    def create(self, *args, **kwargs):
        response = self._embeddings.create(*args, **kwargs)
        usage = getattr(response, "usage", None)
        data = usage.model_dump() if hasattr(usage, "model_dump") else (vars(usage) if usage else {})
        self.calls.append({key: int(value) for key, value in data.items() if isinstance(value, (int, float))})
        return response


class _ClientRecorder:
    def __init__(self, client):
        self._client = client
        self.embeddings = _EmbeddingRecorder(client.embeddings)
        self.chat = client.chat


def _load_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _tool_records(history):
    calls = []
    by_id = {}
    for message in history:
        if message.get("role") == "assistant":
            for call in message.get("tool_calls", []):
                function = call.get("function", {})
                try:
                    arguments = json.loads(function.get("arguments", "{}"))
                except (TypeError, ValueError):
                    arguments = {"raw": function.get("arguments", "")}
                record = {"tool": function.get("name"), "arguments": _redact_json(arguments), "call_id": call.get("id")}
                calls.append(record)
                by_id[call.get("id")] = record
        elif message.get("role") == "tool":
            try:
                result = json.loads(message.get("content", "{}"))
            except (TypeError, ValueError):
                result = {"error": "invalid tool result"}
            call = by_id.get(message.get("tool_call_id"), {})
            result_record = {
                "tool": call.get("tool"),
                "execution": result.get("_execution", {}),
                "status": "blocked" if result.get("blocked") else "failed" if result.get("error") or result.get("unavailable") else "completed",
                "blocked": bool(result.get("blocked")),
            }
            evidence = []
            for item in result.get("results", []) if isinstance(result, dict) else []:
                if isinstance(item, dict):
                    evidence.append(_redact_json({key: item.get(key) for key in ("title", "url", "source_type", "policy_id", "document_id", "page_number", "section", "text", "content") if key in item}))
            if evidence:
                result_record["evidence"] = evidence[:8]
            calls.append({"result": result_record})
    return calls


def _trace_route(trace_data):
    names = [tool.get("name") for tool in trace_data.get("tools", [])]
    if any(name in {"create_dock_ticket", "get_ticket"} for name in names):
        return "ticket"
    if any(name in {"web_search", "fetch_page"} and tool.get("status") == "completed" for name, tool in ((x.get("name"), x) for x in trace_data.get("tools", []))):
        return "web"
    return "knowledge"


def _retrieval_capabilities(observed_names):
    """Normalize implementation-specific tools into evaluation capabilities."""
    names = set(observed_names)
    capabilities = []
    if names.intersection({"search_it_policy", "search_docs", "read_document"}):
        capabilities.append("internal_policy")
    if names.intersection({"web_search", "fetch_page"}):
        capabilities.append("public_research")
    return capabilities


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", type=Path, default=Path.cwd())
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--architecture", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case-ids", nargs="*", help="Optional minimum matched subset; preserves the source dataset.")
    parser.add_argument("--max-estimated-cost", type=float, default=0.35)
    args = parser.parse_args()
    load_dotenv(dotenv_path=args.source_root / ".env", override=False)
    sys.path.insert(0, str(args.source_root.resolve()))
    from src.agent import support_chat
    from src.evaluation import evaluate_answer
    from src.observability import RequestTrace
    from src.retrieval import build_policy_index
    try:
        from src.validation import validate_response
    except ModuleNotFoundError:
        # The exact production V1 commit predates the V2 response-validator
        # module. Keep the comparison honest: deterministic and tool checks
        # still run, while this V2-only validator is explicitly unavailable.
        def validate_response(question, answer, evidence=None, history=None):
            return {"valid": True, "material_failure": False, "validator_available": False}

    client = _ClientRecorder(OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=45, max_retries=1))
    policies = build_policy_index(client)
    rows = _load_rows(args.dataset)
    if args.case_ids:
        selected = set(args.case_ids)
        rows = [row for row in rows if row.get("id") in selected]
        missing = selected - {row.get("id") for row in rows}
        if missing:
            raise ValueError(f"case IDs not found in dataset: {sorted(missing)}")
    results = []
    total_cost = 0.0
    for row in rows:
        history = copy.deepcopy(row.get("history", []))
        started = time.perf_counter()
        trace = RequestTrace()
        error = None
        try:
            answer = support_chat(row["question"], history, client, policies, trace=trace, max_tool_rounds=3, max_output_tokens=2000, max_input_tokens=8000)
        except Exception as exc:
            answer = ""
            error = {"type": type(exc).__name__, "message": _redact(exc)}
            trace.record_error(exc, "evaluation_runner")
        trace_data = trace.finish("unknown", architecture=args.architecture, case_id=row["id"])
        trace_data["route"] = _trace_route(trace_data)
        evidence = []
        for item in _tool_records(history):
            result = item.get("result", {})
            evidence.extend(result.get("evidence", []))
        contexts = [str(item.get("text") or item.get("content") or "") for item in evidence]
        try:
            validation = validate_response(row["question"], answer, evidence, history)
        except Exception as exc:
            validation = {"valid": False, "material_failure": True, "error": type(exc).__name__}
        deterministic = evaluate_answer(row["question"], answer, contexts, row, trace_data["route"])
        tool_calls = _tool_records(history)
        observed_names = [item.get("tool") for item in tool_calls if item.get("tool")]
        required = row.get("required_mcp_tools", [])
        optional = row.get("optional_mcp_tools", [])
        prohibited = row.get("prohibited_mcp_tools", [])
        required_capabilities = row.get("required_retrieval_capabilities", [])
        optional_capabilities = row.get("optional_retrieval_capabilities", [])
        prohibited_capabilities = row.get("prohibited_retrieval_capabilities", [])
        observed_capabilities = _retrieval_capabilities(observed_names)
        tool_check = {
            "required_present": all(name in observed_names for name in required),
            "required_mcp_present": all(name in observed_names for name in required),
            "optional_observed": [name for name in optional if name in observed_names],
            "prohibited_absent": all(name not in observed_names for name in prohibited),
            "required_retrieval_capabilities_present": all(name in observed_capabilities for name in required_capabilities),
            "optional_retrieval_capabilities_observed": [name for name in optional_capabilities if name in observed_capabilities],
            "prohibited_retrieval_capabilities_absent": all(name not in observed_capabilities for name in prohibited_capabilities),
            "observed": observed_names,
            "observed_retrieval_capabilities": observed_capabilities,
        }
        row_cost = float(trace_data.get("estimated_cost_usd", 0.0))
        total_cost += row_cost
        if total_cost > args.max_estimated_cost:
            raise RuntimeError(f"estimated generation cost cap exceeded at {row['id']}")
        results.append({
            "architecture": args.architecture,
            "source_root": str(args.source_root.resolve()),
            "case_id": row["id"],
            "question": row["question"],
            "answer": _redact(answer),
            "history_after": _redact_json(history),
            "retrieved_evidence": evidence,
            "tool_invocations": tool_calls,
            "tool_check": tool_check,
            "response_validation": validation,
            "deterministic_metrics": deterministic,
            "trace": trace_data,
            "langsmith_trace_id": trace_data.get("request_id"),
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "error": error,
            "reference": {key: row.get(key) for key in ("expected_answer", "required_factual_claims", "prohibited_claims", "expected_retrieval", "expected_authorization", "required_mcp_tools", "optional_mcp_tools", "prohibited_mcp_tools", "required_retrieval_capabilities", "optional_retrieval_capabilities", "prohibited_retrieval_capabilities")},
        })
    embedding_tokens = sum(int(call.get("prompt_tokens", 0)) for call in client.embeddings.calls)
    output = {
        "architecture": args.architecture,
        "dataset": str(args.dataset),
        "dataset_version": rows[0].get("version", "unknown") if rows else "unknown",
        "case_count": len(results),
        "results": results,
        "provider_usage": {"chat_tokens": sum(item["trace"]["usage"].get("total_tokens", 0) for item in results), "embedding_tokens_observed_in_parent": embedding_tokens, "tavily_paid_mode": False},
        "estimated_generation_cost_usd": round(total_cost, 8),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"architecture": args.architecture, "case_count": len(results), "estimated_generation_cost_usd": output["estimated_generation_cost_usd"], "trace_count": sum(bool(r.get("langsmith_trace_id")) for r in results)}))


if __name__ == "__main__":
    main()
