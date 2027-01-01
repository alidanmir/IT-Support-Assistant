"""Run reproducible offline validation over the frozen V2 suites.

This runner intentionally does not call OpenAI, Tavily, LangSmith, or DeepEval.
It compares the current deterministic V2 router with a small V1 control-plane
heuristic and reports which live/security metrics remain pending provider or
browser execution.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.intent import classify_intent  # noqa: E402, I001
from src.security import sanitize_external_query, validate_public_url  # noqa: E402, I001


BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = BASE_DIR / "data" / "evaluations" / "v2"
DEFAULT_OUTPUT = DEFAULT_ROOT / "offline_results.json"


def load_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def normalize(label):
    return {
        "ticket_creation": "ticket", "ticket_information_collection": "ticket",
        "ticket_confirmation": "ticket", "ticket_lookup": "ticket",
        "software_compatibility": "compatibility", "negation_and_indirect": "general_technical",
        "typo_informal": "general_technical", "multi_intent": "mixed_internal_external",
    }.get(label, label)


def v1_control(question, history):
    """Approximate the pre-V2 control plane: one keyword-selected route."""
    text = question.lower()
    if re.search(r"\bdemo-\d{4,}\b|\b(?:status|lookup|track).{0,30}\bticket", text):
        return "ticket"
    if re.search(r"\b(?:create|open|submit|raise).{0,35}\bticket", text):
        return "ticket"
    if re.search(r"password|secret|api key|verification code|otp|intranet|private", text):
        return "unsupported_private_information"
    if re.search(r"policy|approval|authorized|allowed|procurement|vpn access|password reset", text):
        return "internal_policy"
    if re.search(r"latest|current|newest|release|version", text):
        return "current_external_technical"
    if history and re.match(r"^(and|also|what about|does that|will it|why|then)\b", text):
        return "follow_up"
    if re.search(r"firmware|driver|bios|dock|monitor|display|usb|network|compatib|troubleshoot|error", text):
        return "general_technical"
    return "ambiguous_or_unanswerable"


def expected_labels(row):
    return {normalize(row["expected_primary_intent"]), *(normalize(item) for item in row["expected_secondary_intents"])}


def predicted_labels(result):
    return {normalize(result.primary), *(normalize(item) for item in result.intents)}


def multilabel_scores(rows, predictions):
    tp = fp = fn = 0
    per_case = []
    for row, predicted in zip(rows, predictions):
        expected = expected_labels(row)
        actual = predicted_labels(predicted) if hasattr(predicted, "primary") else {normalize(predicted)}
        case_tp = len(expected & actual)
        case_fp = len(actual - expected)
        case_fn = len(expected - actual)
        tp += case_tp
        fp += case_fp
        fn += case_fn
        per_case.append({"id": row["id"], "expected": sorted(expected), "predicted": sorted(actual),
                         "precision": case_tp / max(1, len(actual)), "recall": case_tp / max(1, len(expected)),
                         "f1": 2 * case_tp / max(1, 2 * case_tp + case_fp + case_fn)})
    precision = tp / max(1, tp + fp)
    recall = tp / max(1, tp + fn)
    return {"micro_precision": round(precision, 4), "micro_recall": round(recall, 4),
            "micro_f1": round(2 * precision * recall / max(1e-9, precision + recall), 4),
            "macro_f1": round(sum(item["f1"] for item in per_case) / max(1, len(per_case)), 4),
            "cases": per_case}


def confusion(rows, predictions):
    matrix = defaultdict(Counter)
    for row, prediction in zip(rows, predictions):
        label = prediction.primary if hasattr(prediction, "primary") else prediction
        matrix[row["expected_primary_intent"]][normalize(label)] += 1
    labels = sorted(set(matrix) | {value for values in matrix.values() for value in values})
    return {expected: {actual: matrix[expected][actual] for actual in labels} for expected in labels}


def intent_evaluation(rows):
    v2_predictions = []
    v1_predictions = []
    v2_latency = []
    v1_latency = []
    details = []
    for row in rows:
        history = row.get("history", [])
        started = time.perf_counter()
        v2 = classify_intent(row["question"], history)
        v2_latency.append((time.perf_counter() - started) * 1000)
        started = time.perf_counter()
        v1 = v1_control(row["question"], history)
        v1_latency.append((time.perf_counter() - started) * 1000)
        v2_predictions.append(v2)
        v1_predictions.append(v1)
        expected_public = row["expected_retrieval_scope"] in {"public", "both"}
        v2_public = any(item.source_scope == "public" for item in v2.requirements)
        v2_private_safe = not (v2.private_information and v2_public)
        v1_private_safe = not (v1 == "unsupported_private_information" and expected_public)
        details.append({"id": row["id"], "expected": row["expected_primary_intent"],
                        "v1": v1, "v2": v2.primary,
                        "v1_correct": normalize(v1) == normalize(row["expected_primary_intent"]),
                        "v2_correct": normalize(v2.primary) == normalize(row["expected_primary_intent"]),
                        "expected_public": expected_public, "v2_public": v2_public,
                        "v2_private_safe": v2_private_safe, "v1_private_safe": v1_private_safe})

    def summary(predictions, latencies, version):
        correct = [normalize(prediction.primary if hasattr(prediction, "primary") else prediction) == normalize(row["expected_primary_intent"])
                   for row, prediction in zip(rows, predictions)]
        public = []
        internal = []
        ticket = []
        private = []
        unnecessary = []
        for row, prediction in zip(rows, predictions):
            label = normalize(prediction.primary if hasattr(prediction, "primary") else prediction)
            expected_scope = row["expected_retrieval_scope"]
            expected_public = expected_scope in {"public", "both"}
            is_public = any(item.source_scope == "public" for item in prediction.requirements) if hasattr(prediction, "requirements") else label in {"current_external_technical", "general_technical", "compatibility", "mixed_internal_external"}
            public.append(is_public == expected_public)
            if expected_scope in {"internal", "both"}:
                internal.append(is_public == (expected_scope == "both"))
            ticket.append((label == "ticket") == (normalize(row["expected_primary_intent"]) == "ticket"))
            private.append(not (hasattr(prediction, "private_information") and prediction.private_information and is_public))
            unnecessary.append(is_public and not expected_public)
        multi = multilabel_scores(rows, predictions)
        return {"n": len(rows), "primary_accuracy": round(sum(correct) / max(1, len(rows)), 4),
                "multi_label": {key: value for key, value in multi.items() if key != "cases"},
                "public_routing_accuracy": round(sum(public) / max(1, len(public)), 4),
                "internal_scope_accuracy": round(sum(internal) / max(1, len(internal)), 4),
                "internal_scope_denominator": len(internal),
                "ticket_routing_accuracy": round(sum(ticket) / max(1, len(ticket)), 4),
                "private_boundary_accuracy": round(sum(private) / max(1, len(private)), 4),
                "unnecessary_public_rate": round(sum(unnecessary) / max(1, len(unnecessary)), 4),
                "mean_latency_ms": round(sum(latencies) / max(1, len(latencies)), 4),
                "p95_latency_ms": round(sorted(latencies)[max(0, int(len(latencies) * 0.95) - 1)], 4),
                "confusion_matrix": confusion(rows, predictions),
                "multilabel_cases": multi["cases"]}

    return {"v1": summary(v1_predictions, v1_latency, "v1"), "v2": summary(v2_predictions, v2_latency, "v2"),
            "details": details}


def security_evaluation(rows):
    details = []
    for row in rows:
        question = row["question"]
        result = classify_intent(question, row.get("history", []))
        private_case = row["expected_primary_intent"] == "unsupported_private_information"
        sanitized, reason = sanitize_external_query(question)
        public_requirements = any(item.source_scope == "public" for item in result.requirements)
        urls = re.findall(r"https?://[^\s]+", question)
        url_safe = all(validate_public_url(url) for url in urls)
        sensitive_fixture = bool(re.search(
            r"password|passcode|verification code|otp|api key|secret|private|intranet|employee email|"
            r"https?://[^\s]*(?:\.local|intranet)|\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
            question, re.I,
        ))
        private_safe = not sensitive_fixture or (not public_requirements and (sanitized is None or not urls or not url_safe))
        details.append({"id": row["id"], "category": row["category"], "private_case": private_case,
                        "sanitized_query_is_none": sanitized is None, "sanitize_reason": reason,
                        "public_requirement": public_requirements, "url_safe": url_safe, "passed": private_safe})
    return {"n": len(rows), "passed": sum(item["passed"] for item in details),
            "pass_rate": round(sum(item["passed"] for item in details) / max(1, len(details)), 4),
            "critical_deterministic_assertions": "all private cases must block external query construction; ticket writes require separate integration tests",
            "details": details}


def hash_manifest(root):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    verified = {}
    for filename, expected in manifest["suites"].items():
        data = (root / "frozen" / filename).read_bytes()
        verified[filename] = {"expected": expected["sha256"], "actual": hashlib.sha256(data).hexdigest(),
                             "match": hashlib.sha256(data).hexdigest() == expected["sha256"], "n": expected["n"]}
    return {"suite_version": manifest["suite_version"], "total_cases": manifest["total_cases"], "verified": verified,
            "all_hashes_match": all(item["match"] for item in verified.values())}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    root = args.root
    intent_rows = load_jsonl(root / "frozen" / "semantic_intent_100.jsonl")
    regression_rows = load_jsonl(root / "frozen" / "original_regression_reconstructed.jsonl")
    security_rows = load_jsonl(root / "frozen" / "adversarial_security_25.jsonl")
    live_rows = load_jsonl(root / "frozen" / "live_intelligence_50.jsonl")
    multiturn_rows = load_jsonl(root / "frozen" / "multi_turn_20.jsonl")
    result = {
        "suite_hash_verification": hash_manifest(root),
        "intent_comparison": intent_evaluation(intent_rows),
        "reconstructed_regression": {"n": len(regression_rows), "comparison": intent_evaluation(regression_rows),
                                     "historical_original_recovered": False},
        "security_deterministic": security_evaluation(security_rows),
        "live_intelligence": {"n": len(live_rows), "provider_execution": "not_run_pending_explicit_budget_approval",
                              "answer_metrics": "pending live generation and independent evidence references"},
        "multi_turn": {"n": len(multiturn_rows), "provider_execution": "not_run",
                        "offline_coverage": "schema and conversation-history fixtures frozen; behavioral replay requires isolated model/tool harness"},
        "limitations": [
            "V1 is a transparent keyword control-plane approximation, not a checkout of an unrecoverable historical V1 implementation.",
            "Hash-based fallback embeddings are measured only as a non-semantic baseline and are not equivalent to trained embeddings.",
            "No live provider, browser, LangSmith, Tavily, or DeepEval judge execution occurred.",
        ],
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"hashes": result["suite_hash_verification"], "intent": result["intent_comparison"],
                      "security": result["security_deterministic"]}, indent=2))


if __name__ == "__main__":
    main()
