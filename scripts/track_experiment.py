"""Record a local experiment with MLflow when available, else JSON metadata.

No hosted tracking service is used. The default URI is a local ``mlruns``
directory, which is intentionally ignored by Git.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


BASE_DIR = Path(__file__).resolve().parent.parent


def _git_commit(override=None):
    if override:
        return override
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=BASE_DIR, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def record(metrics: dict, params: dict, artifact: Path | None = None, git_commit=None):
    run = {
        "timestamp": datetime.now(UTC).isoformat(),
        "git_commit": _git_commit(git_commit),
        "params": params,
        "metrics": metrics,
        "artifact": str(artifact) if artifact else None,
    }
    try:
        import mlflow
    except ImportError:
        output = BASE_DIR / "data" / "evaluations" / "local_experiment_runs.jsonl"
        with output.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(run, ensure_ascii=False) + "\n")
        return {"backend": "jsonl", "path": str(output), **run}

    tracking_uri = os.getenv("MLFLOW_TRACKING_URI", f"file:{BASE_DIR / 'mlruns'}")
    # MLflow 3.x places the legacy file store behind an explicit compatibility
    # flag. Keep the existing local experiment history usable without forcing a
    # migration or changing the serving environment.
    if tracking_uri.startswith("file:"):
        os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(os.getenv("MLFLOW_EXPERIMENT", "it-support-intelligence-v2"))
    with mlflow.start_run() as active:
        mlflow.log_params(params)
        mlflow.log_metrics({key: float(value) for key, value in metrics.items()})
        mlflow.set_tag("git_commit", run["git_commit"])
        if artifact and artifact.exists():
            mlflow.log_artifact(str(artifact))
        return {"backend": "mlflow", "run_id": active.info.run_id, **run}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--metrics", type=Path, required=True)
    parser.add_argument("--artifact", type=Path)
    parser.add_argument("--git-commit", help="Explicit architecture/source commit for provenance.")
    parser.add_argument("--param", action="append", default=[], help="key=value; repeatable")
    args = parser.parse_args()
    payload = json.loads(args.metrics.read_text(encoding="utf-8"))
    metrics = {key: value for key, value in payload.items() if isinstance(value, (int, float))}
    params = dict(item.split("=", 1) for item in args.param if "=" in item)
    params.setdefault("dataset_version", args.metrics.name)
    print(json.dumps(record(metrics, params, args.artifact, args.git_commit), indent=2, default=str))


if __name__ == "__main__":
    main()
