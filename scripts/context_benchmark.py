"""Measure intent-aware context packaging and token compression offline."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.context import build_context_package  # noqa: E402, I001
from src.demo_limits import estimate_tokens  # noqa: E402, I001
from src.intent import classify_intent  # noqa: E402, I001
from src.retrieval import search_docs  # noqa: E402, I001


BASE_DIR = Path(__file__).resolve().parent.parent
DATASET = BASE_DIR / "data" / "evaluations" / "retrieval_eval.jsonl"
OUTPUT = BASE_DIR / "data" / "evaluations" / "context_benchmark_results.json"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
    measurements = []
    for row in rows:
        started = time.perf_counter()
        intent = classify_intent(row["query"])
        local = search_docs(row["query"], client=None, limit=5)
        package = build_context_package(intent, local, [], None)
        elapsed = (time.perf_counter() - started) * 1000
        raw_tokens = estimate_tokens(json.dumps(local, ensure_ascii=False))
        package_tokens = estimate_tokens(json.dumps(package, ensure_ascii=False))
        measurements.append({"id": row["id"], "raw_evidence_tokens": raw_tokens,
                             "package_tokens": package_tokens, "latency_ms": round(elapsed, 4),
                             "internal_evidence": len(package["internal_policy"]),
                             "external_evidence": len(package["external_technical"]),
                             "unknowns": len(package["unknowns"])})
    result = {
        "dataset": str(args.dataset), "n": len(measurements), "measurements": measurements,
        "mean_raw_evidence_tokens": round(sum(item["raw_evidence_tokens"] for item in measurements) / max(1, len(measurements)), 2),
        "mean_package_tokens": round(sum(item["package_tokens"] for item in measurements) / max(1, len(measurements)), 2),
        "mean_latency_ms": round(sum(item["latency_ms"] for item in measurements) / max(1, len(measurements)), 4),
        "answer_quality_comparison": "deferred; requires provider-backed generation and explicit budget approval",
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "measurements"}, indent=2))


if __name__ == "__main__":
    main()
