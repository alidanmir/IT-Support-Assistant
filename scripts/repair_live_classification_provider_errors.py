"""Retry only provider-error classification cases with a larger output ceiling."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.run_classification_benchmark import rows
from scripts.run_live_classification_candidates import (
    Budget,
    LiveStructuredCall,
    _candidate_summary,
    _run_candidate,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prior-spend", type=float, required=True)
    args = parser.parse_args()
    payload = json.loads(args.results.read_text(encoding="utf-8"))
    load_dotenv(ROOT / ".env")
    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"], max_retries=0, timeout=15)
    budget = Budget(prior_cost=args.prior_spend)
    caller = LiveStructuredCall(client, budget)
    paths = {
        "development": ROOT / "data/evaluations/v2/frozen/semantic_intent_100.jsonl",
        "known_failure": ROOT / "data/evaluations/v2/v2.1_heldout_acceptance_v2.1.0.jsonl",
        "independent_acceptance_v2.1.2": ROOT / "data/evaluations/v2/classification_benchmark/v2.1.2_independent_acceptance.jsonl",
        "balanced_acceptance_v2.2.0": ROOT / "data/evaluations/v2/classification_benchmark/v2.2.0_final_acceptance.jsonl",
    }
    lookup = {split: {row["id"]: row for row in rows(path)} for split, path in paths.items()}
    repaired = []
    for candidate in ("C_structured_semantic", "D_hybrid_semantic"):
        for split, details in payload["case_details"][candidate].items():
            for index, detail in enumerate(details):
                if detail["provider"].get("status") != "provider_error":
                    continue
                replacement = _run_candidate(candidate, lookup[split][detail["id"]], caller)
                payload["case_details"][candidate][split][index] = replacement
                repaired.append({"candidate": candidate, "split": split, "id": detail["id"], "status": replacement["provider"]["status"]})
            payload["summaries"][candidate][split] = _candidate_summary(payload["case_details"][candidate][split])
    payload["budget"]["repair_prior_spend_usd"] = args.prior_spend
    payload["budget"]["repair_spend_usd"] = round(budget.actual_cost - args.prior_spend, 8)
    payload["budget"]["actual_usd"] = round(budget.actual_cost, 8)
    payload["budget"]["attempts"] += budget.attempts
    payload["budget"]["retries"] += budget.retries
    payload["budget"]["within_cap"] = budget.actual_cost <= 0.25
    payload["repair"] = {"case_count": len(repaired), "cases": repaired, "reason": "provider-error completion only; no acceptance tuning"}
    args.output.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"repaired_case_count": len(repaired), "repair_spend_usd": round(budget.actual_cost - args.prior_spend, 8), "cumulative_spend_usd": round(budget.actual_cost, 8), "within_cap": budget.actual_cost <= 0.25, "output": str(args.output)}, indent=2))


if __name__ == "__main__":
    main()
