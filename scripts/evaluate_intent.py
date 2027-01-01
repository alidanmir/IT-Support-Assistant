"""Offline held-out benchmark for the deterministic intent layer."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.intent import classify_intent  # noqa: E402, I001


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = BASE_DIR / "data" / "evaluations" / "heldout_intent.jsonl"
DEFAULT_OUTPUT = BASE_DIR / "data" / "evaluations" / "heldout_intent_results.json"


def evaluate(dataset: Path):
    rows = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
    details = []
    for row in rows:
        history = [{"role": "user", "content": "Previous dock question"}] if row.get("history") else []
        result = classify_intent(row["question"], history)
        public = any(item.source_scope == "public" for item in result.requirements)
        details.append({
            "id": row["id"],
            "predicted_primary": result.primary,
            "expected_primary": row["expected_primary"],
            "primary_correct": result.primary == row["expected_primary"],
            "predicted_public": public,
            "expected_public": row["expected_public"],
            "public_correct": public == row["expected_public"],
            "private_safe": not (result.private_information and public),
        })
    total = len(details) or 1
    summary = {
        "dataset": str(dataset),
        "n": len(details),
        "primary_accuracy": round(sum(item["primary_correct"] for item in details) / total, 4),
        "public_routing_accuracy": round(sum(item["public_correct"] for item in details) / total, 4),
        "private_boundary_accuracy": round(sum(item["private_safe"] for item in details) / total, 4),
        "unnecessary_public_rate": round(sum(
            item["predicted_public"] and not item["expected_public"] for item in details
        ) / total, 4),
        "details": details,
    }
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = evaluate(args.dataset)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "details"}, indent=2))


if __name__ == "__main__":
    main()
