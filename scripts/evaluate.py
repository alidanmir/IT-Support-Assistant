#!/usr/bin/env python3
"""Evaluate benchmark answers offline; optionally report DeepEval availability."""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.evaluation import evaluate_answer, evaluate_with_deepeval


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", default="data/evaluations/results.jsonl")
    parser.add_argument("--dataset", default="data/evaluations/it_support_eval.jsonl")
    parser.add_argument("--output", default="data/evaluations/metrics.json")
    parser.add_argument("--deepeval", action="store_true")
    args = parser.parse_args()
    expected = {json.loads(line)["id"]: json.loads(line) for line in Path(args.dataset).read_text().splitlines() if line.strip()}
    totals = defaultdict(list)
    deepeval_results = []
    for line in Path(args.results).read_text().splitlines():
        row = json.loads(line)
        metrics = row.get("metrics") or evaluate_answer(row["question"], row.get("answer", ""), [item.get("text", "") for item in row.get("contexts", [])], expected[row["id"]])
        if args.deepeval:
            deepeval_results.append(evaluate_with_deepeval(
                row["question"], row.get("answer", ""),
                [item.get("text", "") for item in row.get("contexts", [])], expected[row["id"]]))
        for key, value in metrics.items():
            if isinstance(value, (int, float)):
                totals[row["approach"] + "." + key].append(value)
            elif isinstance(value, dict):
                for check, result in value.items():
                    totals[row["approach"] + "." + check].append(int(bool(result)))
    summary = {key: round(sum(values) / len(values), 4) for key, values in totals.items() if values}
    output = {"summary": summary, "deepeval": deepeval_results if args.deepeval else {"available": False, "not_requested": True}}
    Path(args.output).write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
