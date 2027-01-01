"""Record completed live-classification summaries in native local MLflow."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.track_experiment import record


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = json.loads(args.results.read_text(encoding="utf-8"))
    runs = []
    for candidate, splits in payload["summaries"].items():
        for split, summary in splits.items():
            provider = summary.get("provider_tokens", {})
            metrics = {
                "primary_accuracy": summary["classification"]["accuracy"],
                "macro_f1": summary["classification"]["macro_f1"],
                "micro_f1": summary["classification"]["micro_f1"],
                "public_routing_accuracy": summary["routing"]["public_accuracy"],
                "required_public_recall": summary["routing"]["public_required_recall"],
                "unnecessary_public_rate": summary["routing"]["unnecessary_public_rate"],
                "internal_routing_accuracy": summary["routing"]["internal_accuracy"],
                "clarification_accuracy": summary["routing"]["clarification_accuracy"],
                "mean_latency_ms": summary["mean_latency_ms"],
                "p95_latency_ms": summary["p95_latency_ms"],
                "provider_calls": provider.get("attempts", 0),
                "estimated_cost_usd": provider.get("cost_usd", 0.0),
            }
            params = {
                "dataset_version": payload["version"],
                "dataset_split": split,
                "candidate": candidate,
                "model": payload["model"],
                "security_boundary": "deterministic_preclassification_gate",
                "selection_dataset": payload["selection"]["selection_dataset"],
            }
            runs.append(record(metrics, params, args.results, git_commit=payload["source_commit"]))
    args.output.write_text(json.dumps({"backend": "native_mlflow", "source_commit": payload["source_commit"], "runs": runs}, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"run_count": len(runs), "run_ids": [item.get("run_id") for item in runs], "output": str(args.output)}, indent=2))


if __name__ == "__main__":
    main()
