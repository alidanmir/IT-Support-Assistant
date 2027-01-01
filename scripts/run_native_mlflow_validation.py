"""Log separate local native-MLflow V1/V2 evaluation runs.

This command intentionally fails clearly when the optional MLflow dependency is
absent; it never silently substitutes JSONL tracking.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_RESULTS = BASE_DIR / "data" / "evaluations" / "v2" / "offline_results.json"
DEFAULT_SUITE = BASE_DIR / "data" / "evaluations" / "v2" / "manifest.json"


def git_commit():
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=BASE_DIR, text=True).strip()


def dataset_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def log_run(mlflow, name, metrics, params, artifact):
    with mlflow.start_run(run_name=name) as run:
        mlflow.log_params(params)
        mlflow.log_metrics({key: float(value) for key, value in metrics.items() if isinstance(value, (int, float))})
        mlflow.log_artifact(str(artifact))
        return {"run_name": name, "run_id": run.info.run_id, "experiment_id": run.info.experiment_id}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--suite-manifest", type=Path, default=DEFAULT_SUITE)
    parser.add_argument("--tracking-uri", default=None)
    args = parser.parse_args()
    try:
        import mlflow
    except ImportError as exc:
        raise SystemExit("MLflow is not installed in this evaluation environment; install requirements-evaluation.txt before running this command.") from exc

    payload = json.loads(args.results.read_text(encoding="utf-8"))
    manifest = json.loads(args.suite_manifest.read_text(encoding="utf-8"))
    if args.tracking_uri:
        mlflow.set_tracking_uri(args.tracking_uri)
    else:
        mlflow.set_tracking_uri(f"sqlite:///{BASE_DIR / 'mlflow.db'}")
    mlflow.set_experiment("it-support-intelligence-v2-release-validation")
    suite_hash = dataset_hash(args.suite_manifest)
    common = {
        "dataset_version": manifest["suite_version"], "dataset_manifest_sha256": suite_hash,
        "git_commit": git_commit(), "knowledge_corpus_version": "repository-snapshot",
        "evaluation_mode": "offline_deterministic", "model": "not_run",
        "retrieval_strategy": "current-index-plus-staged-offline-comparison",
        "context_strategy": "policy-precedence-package", "validation_strategy": "bounded-deterministic-validator",
    }
    runs = []
    for version in ("v1", "v2"):
        metrics = payload["intent_comparison"][version]
        flat = {
            "primary_accuracy": metrics["primary_accuracy"], "macro_f1": metrics["multi_label"]["macro_f1"],
            "micro_f1": metrics["multi_label"]["micro_f1"], "public_routing_accuracy": metrics["public_routing_accuracy"],
            "unnecessary_public_rate": metrics["unnecessary_public_rate"], "mean_latency_ms": metrics["mean_latency_ms"],
            "p95_latency_ms": metrics["p95_latency_ms"],
        }
        runs.append(log_run(mlflow, version, flat, {**common, "architecture_version": version, "routing_strategy": version}, args.results))
    output = {"backend": "native_mlflow", "tracking_uri": mlflow.get_tracking_uri(), "runs": runs,
              "artifact": str(args.results), "dataset_manifest": str(args.suite_manifest)}
    output_path = BASE_DIR / "data" / "evaluations" / "v2" / "mlflow_native_runs.json"
    output_path.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
