"""Prepare a clearly-labelled live-evaluation manifest without claiming history."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SOURCE = BASE_DIR / "data" / "evaluations" / "it_support_eval.jsonl"
DEFAULT_OUTPUT = BASE_DIR / "data" / "evaluations" / "live_manifest_prepared.json"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    rows = [json.loads(line) for line in SOURCE.read_text(encoding="utf-8").splitlines() if line.strip()]
    selected = rows[:args.limit]
    result = {
        "historical_original_25_recovered": False,
        "source_dataset": str(SOURCE),
        "manifest_type": "current_corpus_subset_for_approval",
        "n": len(selected),
        "provider_execution": "not_run",
        "records": selected,
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "records"}, indent=2))


if __name__ == "__main__":
    main()
