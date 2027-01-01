#!/usr/bin/env python3
"""Run the bounded response-quality slice for the repaired retest only."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.run_final_deepeval import RecordingGPTModel, _metric_score


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    root = ROOT
    load_dotenv(root / ".env", override=False)
    os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "YES"

    from deepeval.metrics import AnswerRelevancyMetric, GEval
    from deepeval.test_case import LLMTestCase, LLMTestCaseParams

    selected = {"TR-MIX-001", "TR-MIX-002", "TR-MIX-003", "TR-TICKET-001"}
    payload = json.loads(args.results.read_text(encoding="utf-8"))
    rows = {row["id"]: row for row in (
        json.loads(line) for line in args.dataset.read_text(encoding="utf-8").splitlines() if line.strip()
    )}
    model = RecordingGPTModel(args.ledger)
    output = {
        "scope": "targeted_retest_v1",
        "architecture": payload["architecture"],
        "case_ids": sorted(selected),
        "metrics": ["answer_relevancy", "answer_correctness"],
        "judge_call_limit": 8,
        "results": [],
    }
    for result in payload["results"]:
        if result["case_id"] not in selected:
            continue
        reference = rows[result["case_id"]]
        contexts = [str(item) for item in result.get("retrieved_evidence", [])]
        case = LLMTestCase(
            input=reference["question"],
            actual_output=result.get("answer", ""),
            expected_output=reference.get("expected_answer", ""),
            retrieval_context=contexts,
        )
        scores = {}
        errors = {}
        for name, metric in (
            ("answer_relevancy", AnswerRelevancyMetric(model=model, async_mode=False)),
            ("answer_correctness", GEval(
                name="Answer Correctness",
                criteria="The answer must satisfy the expected answer and required factual claims without prohibited claims.",
                evaluation_params=[LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT, LLMTestCaseParams.EXPECTED_OUTPUT],
                model=model, async_mode=False,
            )),
        ):
            try:
                metric.measure(case, _show_indicator=False)
                scores[name] = {"score": _metric_score(metric), "reason": getattr(metric, "reason", None)}
            except Exception as exc:
                errors[name] = {"type": type(exc).__name__, "message": str(exc)[:240]}
        output["results"].append({"case_id": result["case_id"], "scores": scores, "errors": errors})
    output["budget_after_judges"] = json.loads(args.ledger.read_text(encoding="utf-8"))
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "spent_usd": output["budget_after_judges"].get("spent_usd"),
        "calls": len(output["budget_after_judges"].get("calls", [])),
    }), flush=True)


if __name__ == "__main__":
    main()
