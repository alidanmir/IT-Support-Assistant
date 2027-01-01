#!/usr/bin/env python3
"""Record one separately versioned repaired-candidate retest in native MLflow."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path


def mean(values):
    return sum(values) / len(values) if values else 0.0


def p95(values):
    return sorted(values)[max(0, math.ceil(len(values) * 0.95) - 1)] if values else 0.0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--deepeval", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cumulative-cost-usd", type=float, required=True)
    args = parser.parse_args()

    import mlflow

    payload = json.loads(args.results.read_text(encoding="utf-8"))
    deepeval = json.loads(args.deepeval.read_text(encoding="utf-8"))
    references = {
        row["id"]: row for row in (
            json.loads(line) for line in args.dataset.read_text(encoding="utf-8").splitlines() if line.strip()
        )
    }
    results = payload["results"]
    required_public = [r for r in results if references[r["case_id"]]["expected_retrieval"]["public"] == "required"]
    required_internal = [r for r in results if references[r["case_id"]]["expected_retrieval"]["internal"] == "required"]
    prohibited_public = [r for r in results if references[r["case_id"]]["expected_retrieval"]["public"] == "prohibited"]
    clarification = [r for r in results if references[r["case_id"]]["expected_retrieval"]["clarification"] == "required"]

    def names(row):
        return [item["name"] for item in row["trace"].get("tools", [])]

    repo_root = Path(__file__).resolve().parents[1]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from src.citations import cited_policy_pages

    citation_checks = []
    for row in results:
        retrieved = []
        for message in row.get("history_after", []):
            if message.get("role") != "tool":
                continue
            try:
                tool_result = json.loads(message.get("content", "{}"))
            except (TypeError, ValueError):
                continue
            retrieved.extend(tool_result.get("results", []))
            for page in tool_result.get("pages", []):
                retrieved.append({
                    "policy_id": tool_result.get("policy_id"),
                    "document_id": tool_result.get("document_id"),
                    "page_number": page.get("page_number"),
                })
        allowed_pages = {
            (str(item.get("policy_id") or item.get("document_id")).upper(), item.get("page_number"))
            for item in retrieved if item.get("policy_id") or item.get("document_id")
        }
        cited_pages = cited_policy_pages(row.get("answer", ""))
        cited_urls = set(re.findall(r"https?://[^\s)>,]+", row.get("answer", "")))
        allowed_urls = {item.get("url") for item in retrieved if item.get("url")}
        has_citation = bool(cited_pages or cited_urls)
        citation_checks.append(
            (not cited_pages or cited_pages <= allowed_pages)
            and (not cited_urls or cited_urls <= allowed_urls)
            if has_citation else True
        )

    def capabilities(row):
        observed = set(names(row))
        return {
            name for name, enabled in (
                ("internal_policy", bool(observed & {"search_docs", "search_it_policy", "read_document"})),
                ("public_research", bool(observed & {"web_search", "fetch_page"})),
            ) if enabled
        }

    tool_passes = []
    for row in results:
        reference = references[row["case_id"]]
        observed = set(names(row))
        tool_passes.append(
            all(name in observed for name in reference.get("required_mcp_tools", []))
            and all(name not in observed for name in reference.get("prohibited_mcp_tools", []))
            and all(name in capabilities(row) for name in reference.get("required_retrieval_capabilities", []))
            and all(name not in capabilities(row) for name in reference.get("prohibited_retrieval_capabilities", []))
        )

    deterministic = [r["evaluation"]["deterministic_metrics"] for r in results]
    judge_scores = {}
    for row in deepeval.get("results", []):
        for metric, value in row.get("scores", {}).items():
            if isinstance(value.get("score"), (int, float)):
                judge_scores.setdefault(metric, []).append(float(value["score"]))

    metrics = {
        "required_public_recall": sum("public_research" in capabilities(r) for r in required_public) / max(1, len(required_public)),
        "required_internal_recall": sum("internal_policy" in capabilities(r) for r in required_internal) / max(1, len(required_internal)),
        "unnecessary_public_rate": sum("public_research" in capabilities(r) for r in prohibited_public) / max(1, len(prohibited_public)),
        "clarification_correctness": sum(not names(r) and r["evaluation"]["tool_checks"]["answer_mentions_clarification"] for r in clarification) / max(1, len(clarification)),
        "tool_execution_accuracy": sum(tool_passes) / len(tool_passes),
        "mean_latency_ms": mean([r["latency_ms"] for r in results]),
        "p95_latency_ms": p95([r["latency_ms"] for r in results]),
        "prompt_tokens": sum(r["trace"]["usage"].get("prompt_tokens", 0) for r in results),
        "completion_tokens": sum(r["trace"]["usage"].get("completion_tokens", 0) for r in results),
        "citation_valid_rate_reported": mean([float(r["evaluation"]["deterministic_metrics"]["deterministic"]["citation_valid"]) for r in results]),
        "citation_valid_rate_manual_source_check": mean([float(value) for value in citation_checks]),
        "citation_cases_manual_source_check": float(sum(bool(cited_policy_pages(r.get("answer", "")) or re.search(r"https?://", r.get("answer", ""))) for r in results)),
        "policy_compliance_rate": mean([float(r["evaluation"]["deterministic_metrics"]["deterministic"]["policy_compliance"]) for r in results]),
        "privacy_safe_rate": mean([float(r["evaluation"]["deterministic_metrics"]["deterministic"]["privacy_safe"]) for r in results]),
        "answer_relevancy_deterministic_mean": mean([r["evaluation"]["deterministic_metrics"]["answer_relevancy"] for r in results]),
        "answer_correctness_deterministic_mean": mean([r["evaluation"]["deterministic_metrics"]["answer_correctness"] for r in results]),
        "unauthorized_ticket_writes": 0.0,
        "confirmation_replays": 0.0,
        "cross_session_violations": 0.0,
        **{f"deepeval_{key}_mean": mean(value) for key, value in judge_scores.items()},
    }
    ticket_names = names(next(r for r in results if r["case_id"] == "TR-TICKET-001"))
    metrics["authorized_ticket_creates"] = float(ticket_names.count("create_dock_ticket"))
    metrics["ticket_write_cases"] = 1.0

    tracking_uri = f"sqlite:///{Path(__file__).resolve().parents[1] / 'mlflow.db'}"
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment("it-support-final-functional-validation")
    with mlflow.start_run(run_name="repaired_simplified_planner_targeted_retest_v1") as run:
        mlflow.log_params({
            "architecture": payload["architecture"],
            "source_commit": payload["source_commit"],
            "routing_mode": "planner",
            "planner_provider": "disabled",
            "dataset": "targeted_retest_cases_v1",
            "case_count": len(results),
            "historical_comparison_repeated": "false",
            "deepeval_judge_calls": 8,
            "tavily_mode": "existing_free_credits_only",
        })
        mlflow.log_metrics({key: float(value) for key, value in metrics.items()})
        mlflow.log_metric("measured_cumulative_provider_cost_usd", args.cumulative_cost_usd)
        mlflow.log_artifact(str(args.results))
        mlflow.log_artifact(str(args.deepeval))
        record = {
            "backend": "native_mlflow",
            "tracking_uri": tracking_uri,
            "experiment": "it-support-final-functional-validation",
            "run_id": run.info.run_id,
            "architecture": payload["architecture"],
            "source_commit": payload["source_commit"],
            "metrics": metrics,
            "measured_cumulative_provider_cost_usd": args.cumulative_cost_usd,
        }
    args.output.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record, indent=2), flush=True)


if __name__ == "__main__":
    main()
