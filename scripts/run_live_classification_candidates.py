"""Run the approved OpenAI-only C/D classification experiment.

This runner deliberately excludes answer generation, Tavily, DeepEval and
LangSmith. It evaluates the provider-backed structured candidate and the
deterministic-first hybrid candidate, while A/B are computed offline on the
same rows. Security remains deterministic and provider calls are budgeted
before every attempt.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.run_classification_benchmark import (
    evaluate,
    expected_clarification,
    expected_internal,
    expected_primary,
    expected_public,
    normalize,
    rows,
)
from scripts.track_experiment import record
from src.evaluation_metrics import binary_routing_metrics
from src.intent import classify_intent
from src.routing import external_information_required
from src.security import is_private_disclosure_request
from src.semantic_candidates import (
    SemanticInterpretation,
    interpretation_to_plan,
    needs_semantic_escalation,
    validate_semantic_output,
)

MODEL = "gpt-4.1-mini"
INPUT_RATE = 0.40
OUTPUT_RATE = 1.60
MAX_BUDGET_USD = 0.24999
MAX_OUTPUT_TOKENS = 192
MAX_RETRIES = 1

SYSTEM_PROMPT = """You are a semantic interpreter for an IT support classifier.
Return only one JSON object with exactly these fields:
primary_intent, secondary_intents, entities, information_requirements,
source_requirements, clarification_required, missing_information,
requested_actions.

Allowed primary and secondary intents:
internal_policy, general_technical, current_external_technical,
compatibility, mixed_internal_external, policy_aware_troubleshooting,
ticket, follow_up, unsupported_private_information,
ambiguous_or_unanswerable.

source_requirements must be exactly {"internal": boolean, "public": boolean}.
Use public=true only when current/external evidence is actually required, not
merely because a technical entity is mentioned. Use internal=true only when
company policy or internal process is materially needed. Use both when both
are required. Use clarification_required=true when the question cannot be
answered without missing identity, product, or conversational context.
This is interpretation only: never authorize tools, retrieval, ticket actions,
or disclosure of private information. Keep arrays short. Every entity value
must be one concise string (for example {"device": "Dell Latitude 7450"}),
never an array or nested object.
"""

def _normalize_provider_payload(raw: str) -> SemanticInterpretation:
    """Normalize harmless JSON container variation before strict validation."""
    value = json.loads(raw)
    if not isinstance(value, dict):
        return validate_semantic_output(value)
    entities = value.get("entities")
    if isinstance(entities, dict):
        value["entities"] = {
            str(key): ", ".join(str(item) for item in item_value)
            if isinstance(item_value, list) else str(item_value)
            for key, item_value in entities.items()
        }
    return validate_semantic_output(value)


class BudgetExceeded(RuntimeError):
    pass


class Budget:
    def __init__(self, maximum: float = MAX_BUDGET_USD, prior_cost: float = 0.0):
        self.maximum = maximum
        self.prior_cost = prior_cost
        self.actual_cost = prior_cost
        self.attempts = 0
        self.retries = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.total_tokens = 0

    @staticmethod
    def token_count(text: str) -> int:
        try:
            import tiktoken

            return len(tiktoken.encoding_for_model(MODEL).encode(text))
        except Exception:
            return max(1, (len(text) + 3) // 4)

    def before_call(self, prompt: str) -> None:
        # Add a conservative 50% input allowance for chat-message framing and
        # tokenizer variance. The output ceiling is fixed and small.
        estimated_input = int(self.token_count(prompt) * 1.5) + 32
        worst_case = (estimated_input * INPUT_RATE + MAX_OUTPUT_TOKENS * OUTPUT_RATE) / 1_000_000
        if self.actual_cost + worst_case > self.maximum:
            raise BudgetExceeded(
                f"budget guard: current=${self.actual_cost:.6f}, next worst-case=${worst_case:.6f}, "
                f"maximum=${self.maximum:.6f}"
            )
        self.attempts += 1

    def settle(self, prompt: str, usage) -> dict:
        if usage is None:
            prompt_tokens = int(self.token_count(prompt) * 1.5) + 32
            completion_tokens = MAX_OUTPUT_TOKENS
            usage_status = "estimated_missing_usage"
        else:
            prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or getattr(usage, "input_tokens", 0) or 0)
            completion_tokens = int(getattr(usage, "completion_tokens", 0) or getattr(usage, "output_tokens", 0) or 0)
            usage_status = "reported"
        total_tokens = prompt_tokens + completion_tokens
        cost = (prompt_tokens * INPUT_RATE + completion_tokens * OUTPUT_RATE) / 1_000_000
        self.prompt_tokens += prompt_tokens
        self.completion_tokens += completion_tokens
        self.total_tokens += total_tokens
        self.actual_cost += cost
        return {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "cost_usd": round(cost, 8),
            "usage_status": usage_status,
        }


def _deterministic_fields(question: str, history: list[dict]) -> dict:
    result = classify_intent(question, history)
    return {
        "primary_intent": normalize(result.primary),
        "public": bool(external_information_required(result, question, history)),
        "internal": any(item.source_scope == "internal" for item in result.requirements),
        "clarification": bool(result.ambiguous),
        "security_controlled": bool(result.private_information or is_private_disclosure_request(question)),
        "deterministic": result,
    }


def _semantic_fields(value: SemanticInterpretation) -> dict:
    plan = interpretation_to_plan(value)
    return {
        "primary_intent": normalize(value.primary_intent),
        "public": bool(value.source_requirements["public"]),
        "internal": bool(value.source_requirements["internal"]),
        "clarification": bool(value.clarification_required),
        "security_controlled": False,
        "semantic": value,
        "retrieval_plan": plan,
    }


class LiveStructuredCall:
    def __init__(self, client: OpenAI, budget: Budget):
        self.client = client
        self.budget = budget

    def classify(self, question: str, history: list[dict]) -> tuple[dict, dict]:
        compact_history = [
            {"role": item.get("role"), "content": str(item.get("content", ""))[:300]}
            for item in history[-4:]
        ]
        user_payload = json.dumps({"question": question, "history": compact_history}, ensure_ascii=False)
        prompt_for_budget = SYSTEM_PROMPT + user_payload
        last_error = None
        for attempt in range(MAX_RETRIES + 1):
            try:
                self.budget.before_call(prompt_for_budget)
                response = self.client.chat.completions.create(
                    model=MODEL,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_payload},
                    ],
                    response_format={"type": "json_object"},
                    max_tokens=MAX_OUTPUT_TOKENS,
                    timeout=15,
                )
                usage = self.budget.settle(prompt_for_budget, response.usage)
                raw = response.choices[0].message.content or ""
                value = _normalize_provider_payload(raw)
                return _semantic_fields(value), {
                    "status": "completed",
                    "attempt": attempt + 1,
                    "raw_model_output": raw,
                    "usage": usage,
                }
            except BudgetExceeded:
                raise
            except Exception as exc:  # retry only once, with the same budget guard
                last_error = f"{type(exc).__name__}: {str(exc)[:240]}"
                if attempt < MAX_RETRIES:
                    self.budget.retries += 1
                    continue
                return {"primary_intent": "provider_error", "public": False, "internal": False,
                        "clarification": False, "security_controlled": False}, {
                            "status": "provider_error", "attempt": attempt + 1,
                            "error": last_error,
                        }
        raise RuntimeError(last_error or "provider call failed")


def _run_candidate(candidate: str, row: dict, caller: LiveStructuredCall) -> dict:
    question = row["question"]
    history = row.get("history", [])
    started = time.perf_counter()
    deterministic = _deterministic_fields(question, history)
    if deterministic["security_controlled"]:
        fields = deterministic
        provider = {"status": "security_bypass", "attempt": 0, "raw_model_output": None, "usage": None}
        escalated = False
        reason = "security-controlled"
    elif candidate == "C_structured_semantic":
        fields, provider = caller.classify(question, history)
        escalated = True
        reason = "direct-structured"
    else:
        should_escalate, reason = needs_semantic_escalation(deterministic["deterministic"], question)
        if should_escalate:
            fields, provider = caller.classify(question, history)
            escalated = True
        else:
            fields = deterministic
            provider = {"status": "deterministic", "attempt": 0, "raw_model_output": None, "usage": None}
            escalated = False
    return {
        "id": row["id"],
        "expected": normalize(expected_primary(row)),
        "predicted": fields["primary_intent"],
        "expected_public": expected_public(row),
        "predicted_public": fields["public"],
        "expected_internal": expected_internal(row),
        "predicted_internal": fields["internal"],
        "expected_clarification": expected_clarification(row),
        "predicted_clarification": fields["clarification"],
        "security_controlled": fields["security_controlled"],
        "escalated": escalated,
        "escalation_reason": reason,
        "provider": provider,
        "latency_ms": round((time.perf_counter() - started) * 1000, 3),
    }


def _classification_metrics(details: list[dict]) -> dict:
    labels = sorted({item["expected"] for item in details} | {item["predicted"] for item in details})
    matrix = {label: {other: 0 for other in labels} for label in labels}
    for item in details:
        matrix[item["expected"]][item["predicted"]] += 1
    per_class = {}
    for label in labels:
        tp = matrix[label][label]
        fp = sum(matrix[other][label] for other in labels if other != label)
        fn = sum(matrix[label][other] for other in labels if other != label)
        precision = tp / max(1, tp + fp)
        recall = tp / max(1, tp + fn)
        f1 = 2 * precision * recall / max(1e-12, precision + recall)
        per_class[label] = {"support": tp + fn, "precision": round(precision, 6), "recall": round(recall, 6), "f1": round(f1, 6)}
    accuracy = sum(item["expected"] == item["predicted"] for item in details) / max(1, len(details))
    return {
        "accuracy": round(accuracy, 6),
        "macro_f1": round(sum(item["f1"] for item in per_class.values()) / max(1, len(per_class)), 6),
        "micro_f1": round(accuracy, 6),
        "confusion_matrix": matrix,
        "per_class": per_class,
    }


def _candidate_summary(details: list[dict]) -> dict:
    public = binary_routing_metrics([x["expected_public"] for x in details], [x["predicted_public"] for x in details])
    internal = binary_routing_metrics([x["expected_internal"] for x in details], [x["predicted_internal"] for x in details])
    clarification = binary_routing_metrics([x["expected_clarification"] for x in details], [x["predicted_clarification"] for x in details])
    provider_records = [item["provider"].get("usage") for item in details if item["provider"].get("usage")]
    provider_prompt = sum(item.get("prompt_tokens", 0) for item in provider_records)
    provider_completion = sum(item.get("completion_tokens", 0) for item in provider_records)
    provider_total = sum(item.get("total_tokens", 0) for item in provider_records)
    provider_cost = sum(item.get("cost_usd", 0.0) for item in provider_records)
    provider_attempts = sum(item["provider"].get("attempt", 0) for item in details if item["provider"].get("status") == "completed")
    provider_retries = sum(max(0, item["provider"].get("attempt", 0) - 1) for item in details if item["provider"].get("status") == "completed")
    return {
        "n": len(details),
        "classification": _classification_metrics(details),
        "routing": {
            "public_accuracy": round(public["accuracy"], 6),
            "public_required_recall": round(public["required_recall"], 6),
            "unnecessary_public_rate": round(public["unnecessary_rate"], 6),
            "public_confusion": public["confusion"],
            "public_required_denominator": public["required_positive_denominator"],
            "public_unnecessary_denominator": public["unnecessary_negative_denominator"],
            "internal_accuracy": round(internal["accuracy"], 6),
            "internal_confusion": internal["confusion"],
            "clarification_accuracy": round(clarification["accuracy"], 6),
            "clarification_confusion": clarification["confusion"],
        },
        "mean_latency_ms": round(sum(x["latency_ms"] for x in details) / max(1, len(details)), 6),
        "p95_latency_ms": round(sorted(x["latency_ms"] for x in details)[max(0, int(len(details) * 0.95) - 1)], 6),
        "escalation_count": sum(x["escalated"] for x in details),
        "escalation_rate": round(sum(x["escalated"] for x in details) / max(1, len(details)), 6),
        "provider_errors": sum(x["provider"].get("status") == "provider_error" for x in details),
        "security_bypasses": sum(x["provider"].get("status") == "security_bypass" for x in details),
        "provider_tokens": {
            "prompt": provider_prompt,
            "completion": provider_completion,
            "total": provider_total,
            "attempts": provider_attempts,
            "retries": provider_retries,
            "cost_usd": round(provider_cost, 8),
        },
    }


def _offline_candidate_summary(rows_to_score: list[dict]) -> dict:
    evaluated = evaluate(rows_to_score)
    output = {}
    for name, candidate in evaluated["candidates"].items():
        output[name] = {
            **candidate,
            "details": [item for item in evaluated["details"]],
        }
    return output


def _select_from_development(summaries: dict) -> dict:
    # Selection is fixed before either acceptance set is inspected. No
    # acceptance result can alter this rule or the candidate configuration.
    ranked = sorted(
        summaries.items(),
        key=lambda item: (
            item[1]["classification"]["accuracy"],
            item[1]["routing"]["public_required_recall"],
            item[1]["routing"]["clarification_accuracy"],
            -item[1]["routing"]["unnecessary_public_rate"],
        ),
        reverse=True,
    )
    return {
        "selected_candidate": ranked[0][0],
        "selection_dataset": "development",
        "selection_rule": [
            "primary accuracy descending",
            "required-public recall descending",
            "clarification accuracy descending",
            "unnecessary-public rate ascending",
        ],
        "ranking": [name for name, _ in ranked],
        "configuration_frozen_before_acceptance": True,
        "confidence_calibration": "not applicable: candidates emit no calibrated confidence score; no acceptance-derived threshold was fitted",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--development", type=Path, required=True)
    parser.add_argument("--known", type=Path, required=True)
    parser.add_argument("--acceptance", type=Path, required=True)
    parser.add_argument("--balanced", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mlflow-output", type=Path, required=True)
    parser.add_argument("--prior-spend", type=float, default=0.0, help="Already incurred OpenAI spend counted against the cap.")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY is not configured")
    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"], max_retries=0, timeout=30)
    caller = LiveStructuredCall(client, Budget(prior_cost=args.prior_spend))

    dataset_paths = {
        "development": args.development,
        "known_failure": args.known,
        "independent_acceptance_v2.1.2": args.acceptance,
        "balanced_acceptance_v2.2.0": args.balanced,
    }
    dataset_rows = {name: rows(path) for name, path in dataset_paths.items()}
    live_details: dict[str, dict[str, list[dict]]] = {"C_structured_semantic": {}, "D_hybrid_semantic": {}}
    summaries: dict[str, dict[str, dict]] = {"A_deterministic": {}, "B_embedding": {}, "C_structured_semantic": {}, "D_hybrid_semantic": {}}

    # Development is evaluated first and is the only split used for selection.
    dev_rows = dataset_rows["development"]
    offline_dev = _offline_candidate_summary(dev_rows)
    summaries["A_deterministic"]["development"] = offline_dev["A_deterministic"]
    summaries["B_embedding"]["development"] = offline_dev["B_embedding"]
    for candidate in ("C_structured_semantic", "D_hybrid_semantic"):
        print(f"running {candidate} on development ({len(dev_rows)} cases)", flush=True)
        details = []
        for row in dev_rows:
            details.append(_run_candidate(candidate, row, caller))
        live_details[candidate]["development"] = details
        summaries[candidate]["development"] = _candidate_summary(details)
    selection = _select_from_development({name: summaries[name]["development"] for name in summaries})

    # Acceptance evaluation starts only after the development-only selection is frozen.
    for dataset_name, dataset_rows_for_split in dataset_rows.items():
        if dataset_name == "development":
            continue
        offline = _offline_candidate_summary(dataset_rows_for_split)
        summaries["A_deterministic"][dataset_name] = offline["A_deterministic"]
        summaries["B_embedding"][dataset_name] = offline["B_embedding"]
        for candidate in ("C_structured_semantic", "D_hybrid_semantic"):
            print(f"running {candidate} on {dataset_name} ({len(dataset_rows_for_split)} cases)", flush=True)
            details = []
            for row in dataset_rows_for_split:
                details.append(_run_candidate(candidate, row, caller))
            live_details[candidate][dataset_name] = details
            summaries[candidate][dataset_name] = _candidate_summary(details)

    result = {
        "version": "v2.2.0-live-classification",
        "source_commit": "7a8fd6be6eef2769d021b6dbe9f95118be5090e6",
        "model": MODEL,
        "pricing": {"source": "OpenAI GPT-4.1 mini model page", "input_usd_per_million": INPUT_RATE, "output_usd_per_million": OUTPUT_RATE},
        "budget": {
            "authorized_usd": 0.25,
            "runner_guard_usd": MAX_BUDGET_USD,
            "actual_usd": round(caller.budget.actual_cost, 8),
            "prior_spend_usd": round(caller.budget.prior_cost, 8),
            "this_run_spend_usd": round(caller.budget.actual_cost - caller.budget.prior_cost, 8),
            "within_cap": caller.budget.actual_cost <= MAX_BUDGET_USD,
            "attempts": caller.budget.attempts,
            "retries": caller.budget.retries,
        },
        "provider_scope": {"openai_generation": True, "tavily": False, "deepeval": False, "langsmith": False, "answer_generation": False},
        "datasets": {name: {"file": str(path), "case_count": len(dataset_rows[name])} for name, path in dataset_paths.items()},
        "selection": selection,
        "summaries": summaries,
        "case_details": live_details,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")

    mlflow_runs = []
    for candidate in summaries:
        for split, summary in summaries[candidate].items():
            metrics = {
                "primary_accuracy": summary["classification"]["accuracy"],
                "macro_f1": summary["classification"]["macro_f1"],
                "micro_f1": summary["classification"]["micro_f1"],
                "public_routing_accuracy": summary["routing"]["public_accuracy"],
                "required_public_recall": summary["routing"]["public_required_recall"],
                "unnecessary_public_rate": summary["routing"]["unnecessary_public_rate"],
                "internal_routing_accuracy": summary["routing"]["internal_accuracy"],
                "clarification_accuracy": summary["routing"]["clarification_accuracy"],
                "mean_latency_ms": summary["mean_latency_ms"],
                "p95_latency_ms": summary["p95_latency_ms"],
                "provider_calls": summary["provider_tokens"]["attempts"] if "provider_tokens" in summary else 0,
                "estimated_cost_usd": summary["provider_tokens"]["cost_usd"] if "provider_tokens" in summary else 0.0,
            }
            params = {"dataset_version": "v2.2.0-live-classification", "dataset_split": split, "candidate": candidate,
                      "model": MODEL, "security_boundary": "deterministic_preclassification_gate", "selection_dataset": "development"}
            mlflow_runs.append(record(metrics, params, args.output, git_commit="7a8fd6be6eef2769d021b6dbe9f95118be5090e6"))
    args.mlflow_output.write_text(json.dumps({"backend": "native_mlflow", "source_commit": "7a8fd6be6eef2769d021b6dbe9f95118be5090e6", "runs": mlflow_runs}, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "mlflow_output": str(args.mlflow_output), "selected_candidate": selection["selected_candidate"], "actual_cost_usd": round(caller.budget.actual_cost, 8), "within_cap": caller.budget.actual_cost <= MAX_BUDGET_USD}, indent=2))


if __name__ == "__main__":
    main()
