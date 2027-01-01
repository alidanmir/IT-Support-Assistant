#!/usr/bin/env python3
"""Sweep corrective-RAG routing thresholds over labelled score observations.

The observations are deliberately separate from production scoring. This makes
the experiment reproducible and prevents benchmark labels from silently changing
runtime behaviour. See docs/routing-threshold-calibration.md.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def _load(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    required = {"id", "expected_web", "relevance", "completeness", "freshness"}
    for row in rows:
        missing = required - row.keys()
        if missing:
            raise ValueError(f"{row.get('id', '<unknown>')} missing: {', '.join(sorted(missing))}")
        for key in ("relevance", "completeness", "freshness"):
            if not 0 <= float(row[key]) <= 1:
                raise ValueError(f"{row['id']} {key} must be between 0 and 1")
    if not rows:
        raise ValueError("No routing observations were supplied")
    return rows


def _metrics(rows: list[dict], threshold: tuple[float, float, float]) -> dict:
    tp = fp = fn = tn = 0
    for row in rows:
        predicted = any(float(row[key]) < limit for key, limit in zip(
            ("relevance", "completeness", "freshness"), threshold))
        expected = bool(row["expected_web"])
        if predicted and expected: tp += 1
        elif predicted: fp += 1
        elif expected: fn += 1
        else: tn += 1
    precision = tp / max(1, tp + fp)
    recall = tp / max(1, tp + fn)
    f1 = 2 * precision * recall / max(1e-12, precision + recall)
    return {"thresholds": dict(zip(("relevance", "completeness", "freshness"), threshold)),
            "true_positive": tp, "false_positive": fp, "false_negative": fn, "true_negative": tn,
            "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
            "web_rate": round((tp + fp) / len(rows), 4)}


def calibrate(rows: list[dict], minimum_recall: float = 0.9) -> dict:
    values = [round(0.4 + index * 0.05, 2) for index in range(11)]
    results = [_metrics(rows, (r, c, f)) for r in values for c in values for f in values]
    eligible = [result for result in results if result["recall"] >= minimum_recall]
    pool = eligible or results
    selected = max(pool, key=lambda result: (result["f1"], -result["web_rate"], -sum(result["thresholds"].values())))
    return {"observation_count": len(rows), "minimum_recall": minimum_recall,
            "selected": selected, "all_results": results}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--minimum-recall", type=float, default=0.9)
    args = parser.parse_args()
    result = calibrate(_load(args.observations), args.minimum_recall)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"observation_count": result["observation_count"], "selected": result["selected"]}, indent=2))


if __name__ == "__main__":
    main()
