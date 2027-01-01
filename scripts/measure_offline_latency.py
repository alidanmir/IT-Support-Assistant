"""Measure local Intelligence Layer stages without provider or web calls."""
from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.context import build_context_package  # noqa: E402, I001
from src.intent import classify_intent, transform_external_query  # noqa: E402, I001
from src.retrieval import search_docs  # noqa: E402, I001
from src.routing import grade_evidence  # noqa: E402, I001
from src.validation import validate_response  # noqa: E402, I001


BASE_DIR = Path(__file__).resolve().parents[1]
DATASET = BASE_DIR / "data" / "evaluations" / "v2" / "frozen" / "live_intelligence_50.jsonl"
OUTPUT = BASE_DIR / "data" / "evaluations" / "v2" / "offline_latency_breakdown.json"


def percentile(values, fraction):
    values = sorted(values)
    if not values:
        return 0.0
    index = min(len(values) - 1, max(0, int(round((len(values) - 1) * fraction))))
    return values[index]


def measure(stage, function, rows):
    values = []
    for row in rows:
        started = time.perf_counter()
        function(row)
        values.append((time.perf_counter() - started) * 1000)
    return {"n": len(values), "mean_ms": round(statistics.mean(values), 4),
            "median_ms": round(percentile(values, 0.50), 4), "p95_ms": round(percentile(values, 0.95), 4),
            "stage": stage}


def main():
    rows = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]
    def intent(row):
        return classify_intent(row["question"], row.get("history", []))
    def transform(row):
        return transform_external_query(row["question"])
    def retrieval(row):
        return search_docs(row["question"], client=None, limit=5)
    def context(row):
        intent_result = classify_intent(row["question"], row.get("history", []))
        local = search_docs(row["question"], client=None, limit=5)
        grade = grade_evidence(row["question"], local)
        return build_context_package(intent_result, local, [], grade)
    def validation(row):
        return validate_response(row["question"], "I need more evidence before making that claim.", [], row.get("history", []))

    stages = [measure("intent_classification", intent, rows), measure("query_transformation", transform, rows),
              measure("retrieval_local", retrieval, rows), measure("context_construction", context, rows),
              measure("response_validation", validation, rows)]
    result = {
        "dataset": str(DATASET), "n": len(rows), "provider_execution": "not_run",
        "stages": stages,
        "end_to_end_provider_latency": "pending explicit live evaluation approval",
        "latency_components_not_measured": ["provider latency", "MCP startup/execution", "external search", "publisher fetch", "generation", "stream playback", "deployment cold start"],
    }
    OUTPUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
