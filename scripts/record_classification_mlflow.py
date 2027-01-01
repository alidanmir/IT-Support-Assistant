"""Record offline candidate metrics in the existing local MLflow setup."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.track_experiment import record

DEFAULT_RESULTS = ROOT / "data/evaluations/v2/classification_benchmark/v2.1.1_candidate_benchmark_results.json"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--version", default="v2.1.1")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--git-commit", help="Source commit to record; defaults to the checked-out HEAD.")
    args = parser.parse_args()
    source_commit = args.git_commit or subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    results_path = args.results
    output_path = args.output or results_path.with_name(f"{args.version}_mlflow_runs.json")
    payload = json.loads(results_path.read_text(encoding="utf-8"))
    runs = []
    for dataset_name in ("development", "known_failure", "independent_acceptance"):
        result = payload["datasets"][dataset_name]["results"]
        for candidate_name, candidate in result["candidates"].items():
            classification = candidate["classification"]
            routing = candidate["routing"]
            metrics = {
                "primary_accuracy": classification["accuracy"],
                "macro_f1": classification["macro_f1"],
                "micro_f1": classification["micro_f1"],
                "public_routing_accuracy": routing["public_accuracy"],
                "required_public_recall": routing["public_required_recall"],
                "unnecessary_public_rate": routing["unnecessary_public_rate"],
                "internal_routing_accuracy": routing["internal_accuracy"],
                "clarification_accuracy": routing["clarification_accuracy"],
                "mean_latency_ms": candidate["mean_latency_ms"],
                "p95_latency_ms": candidate["p95_latency_ms"],
                "provider_calls": candidate["provider_calls"],
                "estimated_cost_usd": candidate["provider_cost_usd"],
            }
            params = {
                "dataset_version": args.version,
                "dataset_split": dataset_name,
                "candidate": candidate_name,
                "execution_mode": "offline_deterministic_or_local_embedding",
                "security_boundary": "current_v2.1_deterministic_boundary",
                "source_commit": source_commit,
            }
            runs.append(record(metrics, params, results_path, git_commit=source_commit))
    output_path.write_text(json.dumps({"backend": "native_mlflow", "source_commit": source_commit, "runs": runs}, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"run_count": len(runs), "output": str(output_path), "run_ids": [run.get("run_id") for run in runs]}, indent=2))


if __name__ == "__main__":
    main()
