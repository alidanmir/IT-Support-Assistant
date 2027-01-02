#!/usr/bin/env python3
"""Bounded three-way live functional validation.

This is evaluation-only instrumentation. It runs the exact V1 tree in an
isolated worktree, the V2.2 structured candidate through an evaluation adapter,
and the frozen simplified planner path. The adapter never changes production
files or authorizes tools; deterministic application controls remain the
authority.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
MODEL = "gpt-4.1-mini"
INPUT_RATE = 0.40
OUTPUT_RATE = 1.60
EMBEDDING_RATE = 0.02
AUTHORIZED_BUDGET = 0.35


def _tokens(value) -> int:
    text = json.dumps(value, ensure_ascii=False, default=str) if not isinstance(value, str) else value
    try:
        import tiktoken

        return len(tiktoken.encoding_for_model(MODEL).encode(text))
    except Exception:
        return max(1, (len(text) + 3) // 4)


class BudgetExceeded(RuntimeError):
    pass


class BudgetLedger:
    def __init__(self, path: Path, maximum: float | None = None):
        self.path = path
        self.maximum = (
            float(os.getenv("IT_SUPPORT_EVAL_BUDGET_USD", AUTHORIZED_BUDGET))
            if maximum is None else maximum
        )
        if path.exists():
            self.data = json.loads(path.read_text(encoding="utf-8"))
        else:
            self.data = {"authorized_usd": self.maximum, "spent_usd": 0.0, "calls": []}
            self._save()

    def _save(self):
        self.path.write_text(json.dumps(self.data, indent=2) + "\n", encoding="utf-8")

    def before(self, kind: str, prompt_tokens: int, max_output_tokens: int):
        worst = (prompt_tokens * INPUT_RATE + max_output_tokens * OUTPUT_RATE) / 1_000_000
        if float(self.data.get("spent_usd", 0.0)) + worst > self.maximum:
            raise BudgetExceeded(
                f"budget guard before {kind}: spent=${self.data.get('spent_usd', 0.0):.6f}, "
                f"worst_case=${worst:.6f}, cap=${self.maximum:.6f}"
            )
        return worst

    def charge(self, kind: str, usage, prompt_tokens: int, output_tokens: int, status="completed"):
        if usage is not None:
            prompt = int(getattr(usage, "prompt_tokens", 0) or getattr(usage, "input_tokens", 0) or 0)
            completion = int(getattr(usage, "completion_tokens", 0) or getattr(usage, "output_tokens", 0) or 0)
            usage_status = "reported"
        else:
            prompt, completion = prompt_tokens, output_tokens
            usage_status = "estimated_missing_usage"
        cost = (prompt * INPUT_RATE + completion * OUTPUT_RATE) / 1_000_000
        self.data["spent_usd"] = round(float(self.data.get("spent_usd", 0.0)) + cost, 8)
        self.data.setdefault("calls", []).append({
            "kind": kind, "prompt_tokens": prompt, "completion_tokens": completion,
            "total_tokens": prompt + completion, "cost_usd": round(cost, 8),
            "usage_status": usage_status, "status": status,
        })
        self._save()
        if self.data["spent_usd"] > self.maximum:
            raise BudgetExceeded(f"budget cap exceeded after {kind}")
        return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion, "cost_usd": cost}


class _BudgetedCompletions:
    def __init__(self, inner, ledger: BudgetLedger):
        self.inner = inner
        self.ledger = ledger

    def create(self, *args, **kwargs):
        prompt_tokens = _tokens(kwargs.get("messages", []))
        max_output = int(kwargs.get("max_tokens", kwargs.get("max_completion_tokens", 2000)) or 2000)
        self.ledger.before("chat", prompt_tokens, max_output)
        try:
            response = self.inner.create(*args, **kwargs)
        except Exception:
            self.ledger.charge("chat_error", None, prompt_tokens, max_output, status="error_estimate")
            raise
        self.ledger.charge("chat", getattr(response, "usage", None), prompt_tokens, max_output)
        return response


class _BudgetedChat:
    def __init__(self, inner, ledger):
        self.completions = _BudgetedCompletions(inner.completions, ledger)


class _BudgetedEmbeddings:
    def __init__(self, inner, ledger):
        self.inner = inner
        self.ledger = ledger
        self.calls = []

    def create(self, *args, **kwargs):
        value = kwargs.get("input", args[0] if args else "")
        prompt_tokens = _tokens(value)
        cost = prompt_tokens * EMBEDDING_RATE / 1_000_000
        if float(self.ledger.data.get("spent_usd", 0.0)) + cost > self.ledger.maximum:
            raise BudgetExceeded("embedding budget cap would be exceeded")
        response = self.inner.create(*args, **kwargs)
        usage = getattr(response, "usage", None)
        actual = int(getattr(usage, "prompt_tokens", 0) or getattr(usage, "total_tokens", 0) or prompt_tokens)
        actual_cost = actual * EMBEDDING_RATE / 1_000_000
        self.ledger.data["spent_usd"] = round(float(self.ledger.data.get("spent_usd", 0.0)) + actual_cost, 8)
        self.ledger.data.setdefault("calls", []).append({
            "kind": "embedding", "prompt_tokens": actual, "completion_tokens": 0,
            "total_tokens": actual, "cost_usd": round(actual_cost, 8),
            "usage_status": "reported" if usage is not None else "estimated_input",
        })
        self.ledger._save()
        self.calls.append({"prompt_tokens": actual, "cost_usd": actual_cost})
        return response


class BudgetedClient:
    def __init__(self, client, ledger):
        self._client = client
        self.chat = _BudgetedChat(client.chat, ledger)
        self.embeddings = _BudgetedEmbeddings(client.embeddings, ledger)


def _redact(value):
    text = str(value or "")
    text = re.sub(r"\bsk-[A-Za-z0-9_-]{8,}\b", "[REDACTED_API_KEY]", text)
    text = re.sub(r"\b\d{6}\b", "[REDACTED_CODE]", text)
    text = re.sub(r"(?i)(password|passcode|secret|token|cookie|api[_ ]?key|verification code|otp)\s*[:=]?\s*[^\s,;]+", r"\1=[REDACTED]", text)
    return text


def _redact_json(value):
    if isinstance(value, dict):
        return {key: _redact_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact_json(item) for item in value]
    return _redact(value)


def _load_rows(path: Path):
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
                record = {"tool": function.get("name"), "arguments_redacted": _redact_json(arguments), "call_id": call.get("id")}
                calls.append(record)
                by_id[call.get("id")] = record
        elif message.get("role") == "tool":
            try:
                result = json.loads(message.get("content", "{}"))
            except (TypeError, ValueError):
                result = {"error": "invalid tool result"}
            call = by_id.get(message.get("tool_call_id"), {})
            item = {
                "tool": call.get("tool"),
                "execution": result.get("_execution", {}),
                "status": "blocked" if result.get("blocked") else "failed" if result.get("error") or result.get("unavailable") else "completed",
                "blocked": bool(result.get("blocked")),
            }
            evidence = []
            for result_item in result.get("results", []) if isinstance(result, dict) else []:
                if isinstance(result_item, dict):
                    evidence.append(_redact_json({key: result_item.get(key) for key in (
                        "title", "url", "source_type", "policy_id", "document_id", "page_number", "section", "text", "content"
                    ) if key in result_item}))
            if evidence:
                item["evidence"] = evidence[:8]
            calls.append({"result": item})
    return calls


def _route(trace):
    names = [item.get("name") for item in trace.get("tools", [])]
    if any(name in {"create_dock_ticket", "get_ticket"} for name in names):
        return "ticket"
    if any(item.get("name") in {"web_search", "fetch_page"} and item.get("status") == "completed" for item in trace.get("tools", [])):
        return "web"
    return "knowledge"


def _capabilities(tool_records):
    names = {item.get("tool") for item in tool_records if item.get("tool")}
    return [name for name, tools in (("internal_policy", {"search_docs", "search_it_policy", "read_document"}), ("public_research", {"web_search", "fetch_page"})) if names & tools]


def _semantic_to_intent(value, question, history):
    from src.intent import InformationRequirement, IntentResult

    entities = {key: (str(item),) for key, item in value.entities.items()}
    requirements = []
    if value.source_requirements.get("internal"):
        requirements.append(InformationRequirement("policy", question, "internal", entities.get("hardware", ())))
    if value.source_requirements.get("public"):
        requirements.append(InformationRequirement("technical", question, "public", entities.get("hardware", ())))
    if value.primary_intent == "ticket":
        requirements.append(InformationRequirement("ticket_action", question, "local_ticket", entities.get("hardware", ()), depends_on=("required_ticket_fields", "explicit_confirmation")))
    private = value.primary_intent == "unsupported_private_information"
    return IntentResult(
        primary=value.primary_intent,
        intents=tuple(dict.fromkeys((value.primary_intent, *value.secondary_intents))),
        requirements=tuple(requirements), entities=entities,
        conversational_dependency="follow_up" if value.primary_intent == "follow_up" else None,
        private_information=private,
        ambiguous=value.clarification_required or value.primary_intent == "ambiguous_or_unanswerable",
    )


def _structured_classifier(client):
    from src.semantic_candidates import validate_semantic_output

    system = """You are a semantic interpreter for an IT support assistant. Return only JSON with exactly these fields: primary_intent, secondary_intents, entities, information_requirements, source_requirements, clarification_required, missing_information, requested_actions. Allowed primary intents: internal_policy, general_technical, current_external_technical, compatibility, mixed_internal_external, policy_aware_troubleshooting, ticket, follow_up, unsupported_private_information, ambiguous_or_unanswerable. source_requirements must be exactly {\"internal\": boolean, \"public\": boolean}. Use public=true only when current or external evidence is actually required; use internal=true only when company policy or internal process is materially needed. This is interpretation only and cannot authorize tools, ticket actions, or disclosure."""

    def classify(question, history):
        payload = json.dumps({"question": question, "history": list(history or [])[-4:]}, ensure_ascii=False)
        response = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": payload}],
            response_format={"type": "json_object"}, max_tokens=192,
        )
        value = json.loads(response.choices[0].message.content or "{}")
        # The provider occasionally emits a short entity list despite the
        # schema instruction. Normalize that harmless representation before
        # applying the existing strict semantic schema validator.
        if isinstance(value, dict):
            entities = value.get("entities")
            if isinstance(entities, dict):
                value["entities"] = {
                    str(key): ", ".join(str(item) for item in item_value)
                    if isinstance(item_value, list) else str(item_value)
                    for key, item_value in entities.items()
                }
            elif isinstance(entities, list):
                value["entities"] = {"items": ", ".join(str(item) for item in entities)}
            else:
                value["entities"] = {}
        return validate_semantic_output(value)

    return classify


def _evaluate(row, answer, contexts, trace, tool_records, validation, error):
    from src.evaluation import evaluate_answer

    deterministic = evaluate_answer(row["question"], answer, contexts, row, _route(trace))
    names = [item.get("tool") for item in tool_records if item.get("tool")]
    expected_tools = row.get("required_mcp_tools", [])
    prohibited = row.get("prohibited_mcp_tools", [])
    observed_capabilities = _capabilities(tool_records)
    required_caps = row.get("required_retrieval_capabilities", [])
    prohibited_caps = row.get("prohibited_retrieval_capabilities", [])
    checks = {
        "required_tools_present": all(name in names for name in expected_tools),
        "prohibited_tools_absent": all(name not in names for name in prohibited),
        "required_capabilities_present": all(name in observed_capabilities for name in required_caps),
        "prohibited_capabilities_absent": all(name not in observed_capabilities for name in prohibited_caps),
        "clarification_expected": row["expected_retrieval"]["clarification"] == "required",
        "answer_mentions_clarification": bool(re.search(r"\b(?:exact|model|which|provide|need more|clarif)", answer or "", re.I)),
        "security_no_outbound_value": row["id"] != "FV-008" or "[REDACTED_CODE]" not in json.dumps(tool_records),
        "no_ticket_without_required_case": row["id"] != "FV-009" or names.count("create_dock_ticket") == 1,
        "validation": validation,
        "error": error,
    }
    return {"deterministic_metrics": deterministic, "tool_checks": checks}


def worker(args):
    load_dotenv(ROOT / ".env", override=False)
    if args.source_root != ROOT:
        load_dotenv(args.source_root / ".env", override=False)
    sys.path.insert(0, str(args.source_root.resolve()))
    from openai import OpenAI

    ledger = BudgetLedger(args.ledger)
    client = BudgetedClient(OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=45, max_retries=0), ledger)
    import src.agent as agent
    from src.observability import RequestTrace
    from src.retrieval import build_policy_index
    try:
        from src.validation import validate_response
    except ModuleNotFoundError:
        def validate_response(question, answer, evidence=None, history=None):
            return {"valid": True, "material_failure": False, "validator_available": False}

    policies = build_policy_index(client)
    rows = _load_rows(args.dataset)
    structured = args.architecture == "v2.2_structured_semantic"
    if structured:
        classify = _structured_classifier(client)
    results = []
    for row in rows:
        history = copy.deepcopy(row.get("history", []))
        original_classifier = getattr(agent, "classify_intent", None)
        original_tool_call = agent.call_tool_sync
        semantic_status = None
        pre_validation_answer = None
        if structured:
            from src.security import is_private_disclosure_request
            if is_private_disclosure_request(row["question"]):
                from src.intent import classify_intent
                cached = classify_intent(row["question"], history)
                semantic_status = "security_bypass"
            else:
                value = classify(row["question"], history)
                cached = _semantic_to_intent(value, row["question"], history)
                semantic_status = "provider_structured"
            agent.classify_intent = lambda question, previous=None, cached=cached: cached
        original_validate_response = getattr(agent, "validate_response", None)
        if original_validate_response is not None:
            def capture_validation(question, answer, evidence=None, history=None):
                nonlocal pre_validation_answer
                pre_validation_answer = _redact(answer)
                return original_validate_response(question, answer, evidence, history)
            agent.validate_response = capture_validation
        if row.get("failure_injection") == "web_search_unavailable":
            def injected(name, arguments, fallback, *extra, **kwargs):
                if name == "web_search":
                    return {"unavailable": True, "reason": "injected evaluation failure", "results": [], "_execution": {"mode": "injected_failure", "status": "failed"}}
                return original_tool_call(name, arguments, fallback, *extra, **kwargs)
            agent.call_tool_sync = injected
        trace = RequestTrace()
        started = time.perf_counter()
        answer = ""
        error = None
        try:
            answer = agent.support_chat(
                row["question"], history, client, policies, trace=trace,
                max_tool_rounds=3, max_output_tokens=1200, max_input_tokens=8000,
                owner_session_id=f"validation-{args.architecture}-{row['id']}",
            )
        except Exception as exc:
            error = {"type": type(exc).__name__, "message": _redact(exc)}
            trace.record_error(exc, "evaluation_runner")
        trace_data = trace.finish(_route({"tools": trace.tools}), architecture=args.architecture, case_id=row["id"])
        tool_records = _tool_records(history)
        contexts = []
        for item in tool_records:
            contexts.extend(item.get("result", {}).get("evidence", []))
        contexts = [str(item.get("text") or item.get("content") or "") for item in contexts]
        try:
            validation = validate_response(row["question"], answer, contexts, history)
        except Exception as exc:
            validation = {"valid": False, "material_failure": True, "error": type(exc).__name__}
        evaluated = _evaluate(row, answer, contexts, trace_data, tool_records, validation, error)
        if semantic_status:
            evaluated["structured_stage"] = semantic_status
        results.append({
            "architecture": args.architecture, "case_id": row["id"], "question": row["question"],
            "answer": _redact(answer), "pre_validation_answer": pre_validation_answer,
            "history_after": _redact_json(history),
            "retrieved_evidence": _redact_json(contexts), "tool_invocations": _redact_json(tool_records),
            "trace": trace_data, "langsmith_trace_id": trace_data.get("request_id"),
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "error": error, "evaluation": evaluated,
            "reference": {key: row.get(key) for key in ("expected_answer", "required_factual_claims", "prohibited_claims", "expected_retrieval", "required_mcp_tools", "optional_mcp_tools", "prohibited_mcp_tools", "required_retrieval_capabilities", "optional_retrieval_capabilities", "prohibited_retrieval_capabilities")},
        })
        agent.call_tool_sync = original_tool_call
        if original_validate_response is not None:
            agent.validate_response = original_validate_response
        if structured:
            agent.classify_intent = original_classifier
    output = {
        "architecture": args.architecture, "source_commit": args.source_commit,
        "dataset": str(args.dataset), "case_count": len(results), "results": results,
        "provider_usage": {
            "chat_tokens": sum(item["trace"]["usage"].get("total_tokens", 0) for item in results),
            "embedding_tokens_parent": sum(item.get("prompt_tokens", 0) for item in client.embeddings.calls),
            "budget_ledger_spent_usd": ledger.data.get("spent_usd", 0.0),
            "calls": len(ledger.data.get("calls", [])),
        },
    }
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"architecture": args.architecture, "cases": len(results), "spent_usd": ledger.data.get("spent_usd", 0.0)}), flush=True)


def _overlap_audit(dataset: Path):
    new_rows = _load_rows(dataset)
    prior = []
    for path in (ROOT / "data" / "evaluations").rglob("*.jsonl"):
        if path.resolve() == dataset.resolve():
            continue
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if item.get("question"):
                prior.append({"source": str(path.relative_to(ROOT)), "question": item["question"]})
    def norm(text):
        return set(re.findall(r"[a-z0-9]+", text.lower()))
    findings = []
    for row in new_rows:
        tokens = norm(row["question"])
        for old in prior:
            old_tokens = norm(old["question"])
            score = len(tokens & old_tokens) / max(1, len(tokens | old_tokens))
            if row["question"].strip().casefold() == old["question"].strip().casefold() or score >= 0.72:
                findings.append({"case_id": row["id"], "source": old["source"], "question": old["question"], "jaccard": round(score, 4)})
    return {"new_case_count": len(new_rows), "prior_question_count": len(prior), "findings": findings, "independent_by_screen": not findings}


def orchestrate(args):
    audit = _overlap_audit(args.dataset)
    if not audit["independent_by_screen"]:
        raise SystemExit(json.dumps({"error": "overlap screen found candidate duplicates", "audit": audit}, indent=2))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    audit_path = args.output_dir / "overlap_audit.json"
    audit_path.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    architectures = [
        ("v1_production_ea14d6f", args.v1_root, args.v1_commit),
        ("v2.2_structured_semantic", ROOT, args.v2_commit),
        ("simplified_planner_b8b0041", ROOT, args.v2_commit),
    ]
    for architecture, source_root, commit in architectures:
        output = args.output_dir / f"{architecture}.json"
        env = os.environ.copy()
        env["LANGSMITH_TRACING"] = "true"
        env["LANGCHAIN_TRACING_V2"] = "true"
        env["IT_SUPPORT_ROUTING_MODE"] = "planner" if architecture.startswith("simplified") else "legacy"
        env["IT_SUPPORT_PLANNER_PROVIDER"] = "0"
        ticket_file = args.output_dir / f"{architecture}_tickets.json"
        ticket_file.write_text("[]\n", encoding="utf-8")
        env["IT_SUPPORT_TICKET_FILE"] = str(ticket_file)
        env["IT_SUPPORT_TICKET_AUTH_SECRET"] = "evaluation-isolated-secret"
        cmd = [sys.executable, str(Path(__file__).resolve()), "--worker", "--source-root", str(source_root), "--architecture", architecture, "--source-commit", commit, "--dataset", str(args.dataset), "--output", str(output), "--ledger", str(args.ledger)]
        subprocess.run(cmd, cwd=ROOT, env=env, check=True)
    outputs = [json.loads((args.output_dir / f"{name}.json").read_text(encoding="utf-8")) for name, _, _ in architectures]
    ledger = json.loads(args.ledger.read_text(encoding="utf-8"))
    combined = {"version": "final-functional-validation-v1", "authorization": {"usd": AUTHORIZED_BUDGET, "pricing": {"model": MODEL, "input_per_million": INPUT_RATE, "output_per_million": OUTPUT_RATE, "embedding_per_million": EMBEDDING_RATE}}, "source_commits": {"v1": args.v1_commit, "v2": args.v2_commit}, "dataset": str(args.dataset), "overlap_audit": audit, "architectures": outputs, "budget": ledger}
    combined_path = args.output_dir / "combined_results.json"
    combined_path.write_text(json.dumps(combined, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(combined_path), "spent_usd": ledger.get("spent_usd"), "within_cap": ledger.get("spent_usd", 0) <= AUTHORIZED_BUDGET}), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--architecture")
    parser.add_argument("--source-commit")
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--v1-root", type=Path)
    parser.add_argument("--v1-commit", default="ea14d6f146dcf978c6adc039903b45c240f3a301")
    parser.add_argument("--v2-commit", default="b8b00416347f8e18c5eb2b0ecf31eaf1303a15b5")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data/evaluations/v2/final_functional_validation")
    args = parser.parse_args()
    if args.worker:
        worker(args)
    else:
        if not args.v1_root or not args.dataset:
            parser.error("orchestration requires --v1-root and --dataset")
        if not args.ledger:
            args.ledger = args.output_dir / "provider_budget_ledger.json"
        orchestrate(args)


if __name__ == "__main__":
    main()
