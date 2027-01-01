#!/usr/bin/env python3
"""Evaluate captured answers against an independently authored reference set.

This runner never changes frozen suites. Reference-dependent acceptance metrics
are enabled only after the reference review metadata records human signoff.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.evaluation import evaluate_answer, evaluate_with_deepeval


def load_jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--reference", type=Path, default=Path("data/evaluations/v2/reference/v2.2.0_targeted_reference.jsonl"))
    parser.add_argument("--review", type=Path, default=Path("data/evaluations/v2/reference/v2.2.0_reference_review.json"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--deepeval", action="store_true")
    args = parser.parse_args()
    references = {row["question"]: row for row in load_jsonl(args.reference)}
    review = json.loads(args.review.read_text(encoding="utf-8"))
    acceptance_ready = review.get("human_signoff") not in {None, "", "pending independent human review"}
    rows = json.loads(args.results.read_text(encoding="utf-8"))
    captured = rows.get("results", rows) if isinstance(rows, dict) else rows
    matched = []
    missing = []
    totals = defaultdict(list)
    deepeval = []
    for row in captured:
        reference = references.get(row.get("question"))
        if reference is None:
            missing.append(row.get("case_id"))
            continue
        contexts = [str(item.get("text") or item.get("content") or "") for item in row.get("retrieved_evidence", [])]
        expected = {**reference, "required_facts": reference.get("required_factual_claims", [])}
        metrics = evaluate_answer(row.get("question", ""), row.get("answer", ""), contexts, expected)
        matched.append({"architecture": row.get("architecture"), "case_id": row.get("case_id"), "reference_id": reference["id"], "metrics": metrics})
        for key, value in metrics.items():
            if isinstance(value, (int, float)):
                totals[f"{row.get('architecture')}.{key}"].append(float(value))
            elif isinstance(value, dict):
                for check, result in value.items():
                    if isinstance(result, bool): totals[f"{row.get('architecture')}.{check}"].append(float(result))
        if args.deepeval:
            if not acceptance_ready:
                raise SystemExit("reference review has no human signoff; refusing acceptance DeepEval execution")
            deepeval.append({"architecture": row.get("architecture"), "case_id": row.get("case_id"), "reference_id": reference["id"], "result": evaluate_with_deepeval(row.get("question"), row.get("answer", ""), contexts, expected)})
    summary = {key: round(sum(values) / len(values), 4) for key, values in totals.items() if values}
    output = {"reference_version": review.get("reference_version"), "acceptance_metrics_ready": acceptance_ready, "matched": len(matched), "missing_reference_for_results": missing, "summary": summary, "details": matched, "deepeval": deepeval if args.deepeval else {"not_run": True, "reason": "human reference signoff required"}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: output[key] for key in ("reference_version", "acceptance_metrics_ready", "matched", "missing_reference_for_results", "summary")}, indent=2))


if __name__ == "__main__":
    main()
