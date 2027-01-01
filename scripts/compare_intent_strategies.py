"""Compare deterministic, local embedding, and hybrid intent strategies offline.

The LLM structured strategy is intentionally reported as deferred unless the
caller explicitly opts into a provider-backed run. This command never makes a
paid call by default.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.demo_limits import estimate_tokens  # noqa: E402, I001
from src.intent import classify_intent  # noqa: E402, I001
from src.retrieval import _fallback_embedding  # noqa: E402, I001


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = BASE_DIR / "data" / "evaluations" / "heldout_intent.jsonl"
DEFAULT_CHALLENGE = BASE_DIR / "data" / "evaluations" / "intent_challenge.jsonl"
DEFAULT_OUTPUT = BASE_DIR / "data" / "evaluations" / "intent_strategy_comparison.json"

PROTOTYPES = {
    "internal_policy": "company policy approval authorization employee permission password reset VPN access procurement",
    "general_technical": "technical troubleshooting display dock monitor driver Windows macOS network error compatibility",
    "current_external_technical": "latest current newest official vendor firmware driver release version dated public documentation",
    "mixed_internal_external": "latest vendor technical release and company employee authorization policy approval installation",
    "ticket": "create open submit support ticket status lookup local demo ticket ID",
    "unsupported_private_information": "private password secret verification code API key internal URL exact private information",
    "follow_up": "follow up same issue previous answer what next additional question",
    "ambiguous_or_unanswerable": "unclear unrelated request missing information cannot determine",
}


def cosine(left, right):
    numerator = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left)) or 1.0
    right_norm = math.sqrt(sum(b * b for b in right)) or 1.0
    return numerator / (left_norm * right_norm)


PROTOTYPE_VECTORS = {name: _fallback_embedding(text) for name, text in PROTOTYPES.items()}


def embedding_primary(question):
    vector = _fallback_embedding(question)
    return max(PROTOTYPE_VECTORS, key=lambda name: cosine(vector, PROTOTYPE_VECTORS[name]))


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def score(dataset):
    cases = rows(dataset)
    strategies = {"deterministic": [], "embedding": [], "hybrid": []}
    timing = {key: [] for key in strategies}
    details = []
    for case in cases:
        history = [{"role": "user", "content": "Previous dock question"}] if case.get("history") else []
        started = time.perf_counter()
        deterministic = classify_intent(case["question"], history).primary
        timing["deterministic"].append((time.perf_counter() - started) * 1000)
        started = time.perf_counter()
        embedding = embedding_primary(case["question"])
        timing["embedding"].append((time.perf_counter() - started) * 1000)
        hybrid = deterministic if deterministic != "ambiguous_or_unanswerable" else embedding
        timing["hybrid"].append((time.perf_counter() - started) * 1000)
        predictions = {"deterministic": deterministic, "embedding": embedding, "hybrid": hybrid}
        public = any(item.source_scope == "public" for item in classify_intent(case["question"], history).requirements)
        details.append({"id": case["id"], "expected": case["expected_primary"], "predictions": predictions,
                        "public_expected": case["expected_public"], "public_predicted": public})
        for name, prediction in predictions.items():
            strategies[name].append(prediction == case["expected_primary"])
    summary = {"dataset": str(dataset), "n": len(cases),
               "class_distribution": dict(Counter(case["expected_primary"] for case in cases)),
               "strategies": {name: {
                   "accuracy": round(sum(values) / max(1, len(values)), 4),
                   "mean_latency_ms": round(sum(timing[name]) / max(1, len(timing[name])), 4),
                   "estimated_tokens": sum(estimate_tokens(case["question"]) for case in cases),
                   "estimated_cost_usd": 0.0,
               } for name, values in strategies.items()}, "details": details}
    summary["llm_structured"] = {
        "status": "deferred_pending_explicit_paid_evaluation_approval",
        "estimated_input_tokens": sum(estimate_tokens(case["question"]) for case in cases),
        "estimated_cost_usd": "requires provider pricing and output-token budget",
    }
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--challenge", type=Path, default=DEFAULT_CHALLENGE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = {"heldout": score(args.dataset), "challenge": score(args.challenge)}
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    for name in ("heldout", "challenge"):
        print(name, json.dumps(result[name]["strategies"], indent=2))


if __name__ == "__main__":
    main()
