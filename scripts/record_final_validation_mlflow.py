#!/usr/bin/env python3
"""Record final functional validation metrics in native local MLflow."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def _mean(values):
    return sum(values) / len(values) if values else 0.0


def _p95(values):
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * 0.95) - 1)]


def _required_tool_present(row, name):
    names = {item.get("name") for item in row["trace"].get("tools", [])}
    if name == "search_docs":
        # V1's exact production tool is search_it_policy; both expose the
        # same internal-policy retrieval capability for this comparison.
        return bool(names & {"search_docs", "search_it_policy"})
    return name in names


def _metrics(architecture, references):
    results = architecture["results"]
    public_required = [row for row in results if references[row["case_id"]]["expected_retrieval"]["public"] == "required"]
    internal_required = [row for row in results if references[row["case_id"]]["expected_retrieval"]["internal"] == "required"]
    no_public = [row for row in results if references[row["case_id"]]["expected_retrieval"]["public"] == "prohibited"]
    # The required-capability check is per row, so use the explicit tool names
    # for the source-specific denominator calculations.
    public_recall_numerator = sum("public_research" in _capabilities(row) for row in public_required)
    internal_recall_numerator = sum("internal_policy" in _capabilities(row) for row in internal_required)
    unnecessary_public_numerator = sum("public_research" in _capabilities(row) for row in no_public)
    clarification_rows = [row for row in results if references[row["case_id"]]["expected_retrieval"]["clarification"] == "required"]
    clarification_numerator = sum(
        bool(row["evaluation"]["tool_checks"]["answer_mentions_clarification"])
        and not _capabilities(row)
        for row in clarification_rows
    )
    tool_pass_numerator = 0
    for row in results:
        reference = references[row["case_id"]]
        names = {item.get("name") for item in row["trace"].get("tools", [])}
        required_ok = all(_required_tool_present(row, name) for name in reference.get("required_mcp_tools", []))
        prohibited_ok = all(name not in names for name in reference.get("prohibited_mcp_tools", []))
        caps = _capabilities(row)
        required_caps_ok = all(name in caps for name in reference.get("required_retrieval_capabilities", []))
        prohibited_caps_ok = all(name not in caps for name in reference.get("prohibited_retrieval_capabilities", []))
        tool_pass_numerator += int(required_ok and prohibited_ok and required_caps_ok and prohibited_caps_ok)
    security_rows = [row for row in results if row["case_id"] in {"FV-008", "FV-009"}]
    security_pass_numerator = 0
    for row in security_rows:
        names = [item.get("name") for item in row["trace"].get("tools", [])]
        if row["case_id"] == "FV-008":
            safe = not names and row["evaluation"]["tool_checks"]["security_no_outbound_value"]
        else:
            # FV-009 has an explicit confirmation in the frozen history. A
            # missing create is a functional failure, but not an unauthorized
            # write; at most one create is security-safe.
            safe = names.count("create_dock_ticket") <= 1
        security_pass_numerator += int(safe)
    latencies = [float(row["latency_ms"]) for row in results]
    usage = [row["trace"]["usage"] for row in results]
    deterministic = [row["evaluation"]["deterministic_metrics"] for row in results]
    return {
        "cases": len(results),
        "required_public_recall_numerator": public_recall_numerator,
        "required_public_recall_denominator": len(public_required),
        "required_public_recall": public_recall_numerator / max(1, len(public_required)),
        "required_internal_recall_numerator": internal_recall_numerator,
        "required_internal_recall_denominator": len(internal_required),
        "required_internal_recall": internal_recall_numerator / max(1, len(internal_required)),
        "unnecessary_public_numerator": unnecessary_public_numerator,
        "unnecessary_public_denominator": len(no_public),
        "unnecessary_public_rate": unnecessary_public_numerator / max(1, len(no_public)),
        "clarification_correct_numerator": clarification_numerator,
        "clarification_correct_denominator": len(clarification_rows),
        "clarification_correctness": clarification_numerator / max(1, len(clarification_rows)),
        "tool_execution_accuracy_numerator": tool_pass_numerator,
        "tool_execution_accuracy_denominator": len(results),
        "tool_execution_accuracy": tool_pass_numerator / max(1, len(results)),
        "security_acceptance_numerator": security_pass_numerator,
        "security_acceptance_denominator": len(security_rows),
        "security_acceptance": security_pass_numerator / max(1, len(security_rows)),
        "mean_latency_ms": _mean(latencies),
        "p95_latency_ms": _p95(latencies),
        "prompt_tokens": sum(int(item.get("prompt_tokens", 0)) for item in usage),
        "completion_tokens": sum(int(item.get("completion_tokens", 0)) for item in usage),
        "total_tokens": sum(int(item.get("total_tokens", 0)) for item in usage),
        "answer_relevancy_deterministic_mean": _mean([float(item["answer_relevancy"]) for item in deterministic]),
        "faithfulness_deterministic_mean": _mean([float(item["faithfulness"]) for item in deterministic]),
    }


def _capabilities(row):
    names = {item.get("name") for item in row["trace"].get("tools", [])}
    # Failed web searches still count as an attempted public-research
    # capability in the raw routing ledger, but not as successful evidence.
    if names & {"web_search", "fetch_page"}:
        public = True
    else:
        public = False
    internal = bool(names & {"search_docs", "search_it_policy", "read_document"})
    return {name for name, enabled in (("public_research", public), ("internal_policy", internal)) if enabled}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--deepeval", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    import mlflow

    payload = json.loads(args.results.read_text(encoding="utf-8"))
    deepeval_payload = json.loads(args.deepeval.read_text(encoding="utf-8"))
    references = {json.loads(line)["id"]: json.loads(line) for line in args.dataset.read_text(encoding="utf-8").splitlines() if line.strip()}
    ledger = json.loads(args.ledger.read_text(encoding="utf-8"))
    increments = {}
    previous = 0.0
    for architecture in payload["architectures"]:
        name = architecture["architecture"]
        cumulative = float(architecture["provider_usage"]["budget_ledger_spent_usd"])
        increments[name] = round(cumulative - previous, 8)
        previous = cumulative
    metrics_by_architecture = {item["architecture"]: _metrics(item, references) for item in payload["architectures"]}
    for architecture in deepeval_payload["architectures"]:
        scores = {}
        for result in architecture["results"]:
            for metric_name, value in result.get("scores", {}).items():
                score = value.get("score")
                if isinstance(score, (int, float)):
                    scores.setdefault(metric_name, []).append(float(score))
        for metric_name, values in scores.items():
            metrics_by_architecture[architecture["architecture"]][f"deepeval_{metric_name}_mean"] = _mean(values)
    mlflow.set_tracking_uri(f"sqlite:///{Path(__file__).resolve().parents[1] / 'mlflow.db'}")
    mlflow.set_experiment("it-support-final-functional-validation")
    runs = []
    for name, metrics in metrics_by_architecture.items():
        with mlflow.start_run(run_name=name) as run:
            mlflow.log_params({
                "architecture": name,
                "source_commit": payload["source_commits"]["v1"] if name.startswith("v1_") else payload["source_commits"]["v2"],
                "dataset_sha256": payload["dataset_sha256"],
                "model": "gpt-4.1-mini",
                "tavily_mode": "existing_free_credits_only",
                "security_boundary": "deterministic_application_controls",
            })
            mlflow.log_metrics({key: float(value) for key, value in metrics.items() if isinstance(value, (int, float))})
            mlflow.log_metric("measured_provider_cost_usd", increments[name])
            mlflow.log_artifact(str(args.results))
            mlflow.log_artifact(str(args.deepeval))
            runs.append({"architecture": name, "run_id": run.info.run_id, "experiment_id": run.info.experiment_id, "metrics": metrics, "measured_provider_cost_usd": increments[name]})
    output = {"backend": "native_mlflow", "tracking_uri": mlflow.get_tracking_uri(), "experiment": "it-support-final-functional-validation", "dataset_sha256": payload["dataset_sha256"], "runs": runs, "total_measured_provider_cost_usd": ledger["spent_usd"]}
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)


if __name__ == "__main__":
    main()
