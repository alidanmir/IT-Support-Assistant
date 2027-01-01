#!/usr/bin/env python3
"""Run deterministic and reference-dependent DeepEval metrics on captured results."""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv

from src.evaluation import evaluate_answer, evaluate_with_deepeval


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--run-deepeval", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    load_dotenv(dotenv_path=Path.cwd() / ".env", override=False)
    references = {row["id"]: row for row in (json.loads(line) for line in args.reference.read_text().splitlines() if line.strip())}
    captured = json.loads(args.results.read_text())
    def evaluate_row(row):
        ref = references[row["case_id"]]
        contexts = [str(item.get("text") or item.get("content") or "") for item in row.get("retrieved_evidence", [])]
        deterministic = evaluate_answer(row["question"], row.get("answer", ""), contexts, ref, row.get("trace", {}).get("route"))
        item = {"architecture": row.get("architecture"), "case_id": row["case_id"], "deterministic": deterministic, "tool_check": row.get("tool_check"), "response_validation": row.get("response_validation")}
        if args.run_deepeval:
            item["deepeval"] = evaluate_with_deepeval(row["question"], row.get("answer", ""), contexts, ref)
        return item
    rows = captured["results"]
    if args.run_deepeval and args.workers > 1:
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            details = list(executor.map(evaluate_row, rows))
    else:
        details = [evaluate_row(row) for row in rows]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"results_file": str(args.results), "reference_file": str(args.reference), "details": details}, indent=2) + "\n")
    print(json.dumps({"case_count": len(details), "deepeval_requested": args.run_deepeval}))


if __name__ == "__main__":
    main()
