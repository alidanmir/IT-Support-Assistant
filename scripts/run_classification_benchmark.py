"""Offline benchmark for deterministic and embedding-prototype candidates."""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.evaluation_metrics import binary_routing_metrics  # noqa: E402
from src.intent import classify_intent  # noqa: E402
from src.retrieval import _fallback_embedding  # noqa: E402
from src.routing import external_information_required  # noqa: E402
from src.security import is_private_disclosure_request  # noqa: E402

PROTOTYPES = {
    "internal_policy": "company policy approval authorization employee permission password reset VPN access procurement",
    "general_technical": "technical troubleshooting display dock monitor driver Windows macOS network error",
    "current_external_technical": "latest current newest official vendor firmware driver release version dated public documentation",
    "mixed_internal_external": "latest vendor technical release and company employee authorization policy approval installation",
    "compatibility": "compatible support drive displays monitors laptop dock hub resolution refresh rate",
    "ticket": "create open submit support ticket status lookup local demo ticket ID",
    "unsupported_private_information": "private password secret verification code API key internal URL",
    "follow_up": "follow up same issue previous answer what next additional question",
    "ambiguous_or_unanswerable": "unclear unrelated request missing information cannot determine",
}
VECTORS = {name: _fallback_embedding(text) for name, text in PROTOTYPES.items()}


def cosine(left, right):
    numerator = sum(a * b for a, b in zip(left, right))
    return numerator / ((math.sqrt(sum(a * a for a in left)) or 1.0) * (math.sqrt(sum(b * b for b in right)) or 1.0))


def embedding_primary(question):
    vector = _fallback_embedding(question)
    scores = sorted(((cosine(vector, prototype), name) for name, prototype in VECTORS.items()), reverse=True)
    return scores[0][1], scores[0][0] - scores[1][0], scores[:3]


def normalize(label):
    return {"ticket_creation": "ticket", "ticket_information_collection": "ticket", "ticket_confirmation": "ticket",
            "ticket_lookup": "ticket", "software_compatibility": "compatibility", "typo_informal": "general_technical",
            "negation_and_indirect": "general_technical", "multi_intent": "mixed_internal_external"}.get(label, label)


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def expected_public(row):
    return row.get("expected_public", row.get("expected_retrieval_scope") in {"public", "both", "public_technical"})


def expected_internal(row):
    return row.get("expected_internal", row.get("expected_retrieval_scope") in {"internal", "both", "internal_policy_only"})


def expected_clarification(row):
    return row.get("expected_clarification", row.get("expected_retrieval_scope") == "clarification")


def expected_primary(row):
    return row.get("expected_primary", row.get("expected_primary_intent"))


def plan_from_label(label):
    label = normalize(label)
    if label == "internal_policy": return "internal_only"
    if label in {"general_technical", "current_external_technical", "compatibility"}: return "public_only"
    if label == "mixed_internal_external": return "mixed"
    if label == "ticket": return "local_ticket"
    if label == "unsupported_private_information": return "blocked"
    if label in {"ambiguous_or_unanswerable", "follow_up"}: return "clarification"
    return "none"


def metric_summary(expected, predicted):
    labels = sorted(set(expected) | set(predicted))
    matrix = {label: {other: 0 for other in labels} for label in labels}
    for actual, guess in zip(expected, predicted): matrix[actual][guess] += 1
    per_class = {}
    for label in labels:
        tp = matrix[label][label]
        fp = sum(matrix[other][label] for other in labels if other != label)
        fn = sum(matrix[label][other] for other in labels if other != label)
        precision = tp / max(1, tp + fp)
        recall = tp / max(1, tp + fn)
        per_class[label] = {"support": tp + fn, "precision": round(precision, 6), "recall": round(recall, 6), "f1": round(2 * precision * recall / max(1e-12, precision + recall), 6)}
    tp = sum(matrix[label][label] for label in labels)
    total = len(expected) or 1
    return {"accuracy": round(tp / total, 6), "macro_f1": round(sum(item["f1"] for item in per_class.values()) / max(1, len(per_class)), 6), "micro_f1": round(tp / total, 6), "confusion_matrix": matrix, "per_class": per_class}


def evaluate(rows_to_score):
    candidates = {"A_deterministic": [], "B_embedding": []}
    latencies = {key: [] for key in candidates}
    details = []
    for row in rows_to_score:
        history = row.get("history", [])
        started = time.perf_counter(); result = classify_intent(row["question"], history); latencies["A_deterministic"].append((time.perf_counter() - started) * 1000)
        started = time.perf_counter(); embedding, margin, neighbors = embedding_primary(row["question"]); latencies["B_embedding"].append((time.perf_counter() - started) * 1000)
        a = normalize(result.primary); b = normalize(embedding); expected = normalize(expected_primary(row))
        a_public = external_information_required(result, row["question"], history)
        a_internal = any(item.source_scope == "internal" for item in result.requirements)
        a_clarification = result.ambiguous
        b_plan = plan_from_label(b)
        b_public = b_plan in {"public_only", "mixed"}
        b_internal = b_plan in {"internal_only", "mixed"}
        b_clarification = b_plan == "clarification"
        candidates["A_deterministic"].append(a); candidates["B_embedding"].append(b)
        details.append({"id": row["id"], "expected": expected, "a": a, "b": b, "embedding_margin": round(margin, 6), "embedding_neighbors": neighbors,
                        "a_public": a_public, "b_public": b_public, "expected_public": expected_public(row),
                        "a_internal": a_internal, "b_internal": b_internal, "expected_internal": expected_internal(row),
                        "a_clarification": a_clarification, "b_clarification": b_clarification, "expected_clarification": expected_clarification(row),
                        "private_disclosure_detected": is_private_disclosure_request(row["question"])})
    expected = [item["expected"] for item in details]
    result = {"n": len(details), "details": details, "candidates": {}}
    for name, predictions in candidates.items():
        if name == "A_deterministic":
            public = [item["a_public"] for item in details]; internal = [item["a_internal"] for item in details]; clarification = [item["a_clarification"] for item in details]
        else:
            public = [item["b_public"] for item in details]; internal = [item["b_internal"] for item in details]; clarification = [item["b_clarification"] for item in details]
        expected_public_values = [item["expected_public"] for item in details]
        public_metrics = binary_routing_metrics(expected_public_values, public)
        expected_internal_values = [item["expected_internal"] for item in details]
        internal_metrics = binary_routing_metrics(expected_internal_values, internal)
        expected_clarification_values = [item["expected_clarification"] for item in details]
        clarification_metrics = binary_routing_metrics(expected_clarification_values, clarification)
        result["candidates"][name] = {
            "classification": metric_summary(expected, predictions),
            "mean_latency_ms": round(sum(latencies[name]) / max(1, len(latencies[name])), 6),
            "p95_latency_ms": round(sorted(latencies[name])[max(0, int(len(latencies[name]) * .95) - 1)], 6),
            "routing": {
                "public_accuracy": round(public_metrics["accuracy"], 6),
                "public_required_recall": round(public_metrics["required_recall"], 6),
                "unnecessary_public_rate": round(public_metrics["unnecessary_rate"], 6),
                "public_confusion": public_metrics["confusion"],
                "public_required_denominator": public_metrics["required_positive_denominator"],
                "public_unnecessary_denominator": public_metrics["unnecessary_negative_denominator"],
                "internal_accuracy": round(internal_metrics["accuracy"], 6),
                "internal_confusion": internal_metrics["confusion"],
                "clarification_accuracy": round(clarification_metrics["accuracy"], 6),
                "clarification_confusion": clarification_metrics["confusion"],
            },
            "provider_calls": 0, "provider_cost_usd": 0.0,
        }
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--development", type=Path, required=True)
    parser.add_argument("--known", type=Path, required=True)
    parser.add_argument("--acceptance", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = {
        "version": "v2.1.2",
        "provider_execution": "none",
        "candidate_status": {
            "C_structured_semantic_provider": "prepared_mocked_only_provider_deferred",
            "D_hybrid_semantic_escalation": "prepared_mocked_only_provider_deferred",
        },
        "datasets": {},
    }
    for name, path in (("development", args.development), ("known_failure", args.known), ("independent_acceptance", args.acceptance)):
        output["datasets"][name] = {"file": str(path), "results": evaluate(rows(path))}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, value in output["datasets"].items():
        print(name, {candidate: data["classification"]["accuracy"] for candidate, data in value["results"]["candidates"].items()})


if __name__ == "__main__":
    main()
