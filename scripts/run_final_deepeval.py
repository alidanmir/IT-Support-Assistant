#!/usr/bin/env python3
"""Run bounded DeepEval metrics over the frozen final-validation results."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

from deepeval.models.llms.openai_model import GPTModel
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MODEL = "gpt-4.1-mini"
INPUT_RATE = 0.40
OUTPUT_RATE = 1.60


def _tokens(value):
    text = json.dumps(value, ensure_ascii=False, default=str) if not isinstance(value, str) else value
    try:
        import tiktoken

        return len(tiktoken.encoding_for_model(MODEL).encode(text))
    except Exception:
        return max(1, (len(text) + 3) // 4)


class RecordingGPTModel(GPTModel):
    """DeepEval-compatible model that records every underlying OpenAI call."""

    def __init__(self, ledger_path):
        from scripts.run_final_functional_validation import BudgetLedger

        super().__init__(model=MODEL, _openai_api_key=os.environ["OPENAI_API_KEY"])
        self._ledger = BudgetLedger(ledger_path)

    def get_model_name(self):
        return MODEL

    def _wrap_call(self, function, kwargs, kind):
        prompt_tokens = _tokens(kwargs.get("messages", []))
        max_output = int(kwargs.get("max_tokens", kwargs.get("max_completion_tokens", 512)) or 512)
        self._ledger.before(kind, prompt_tokens, max_output)
        try:
            response = function(**kwargs)
        except Exception:
            self._ledger.charge(kind + "_error", None, prompt_tokens, max_output, status="error_estimate")
            raise
        self._ledger.charge(kind, getattr(response, "usage", None), prompt_tokens, max_output)
        return response

    def load_model(self, async_mode=False):
        if async_mode:
            raise RuntimeError("final DeepEval runner uses synchronous metrics only")
        client = super().load_model(async_mode=False)

        class CallProxy:
            def __init__(proxy_self, target, owner, kind):
                proxy_self.target = target
                proxy_self.owner = owner
                proxy_self.kind = kind

            def create(proxy_self, **kwargs):
                return proxy_self.owner._wrap_call(proxy_self.target.create, kwargs, proxy_self.kind)

            def parse(proxy_self, **kwargs):
                return proxy_self.owner._wrap_call(proxy_self.target.parse, kwargs, proxy_self.kind)

            def __getattr__(proxy_self, name):
                return getattr(proxy_self.target, name)

        chat = SimpleNamespace(completions=CallProxy(client.chat.completions, self, "deepeval_chat"))
        beta_chat = SimpleNamespace(completions=CallProxy(client.beta.chat.completions, self, "deepeval_structured"))
        return SimpleNamespace(chat=chat, beta=SimpleNamespace(chat=beta_chat))

def _load_rows(path):
    return {row["id"]: row for row in json.loads(path.read_text(encoding="utf-8"))["architectures"][0]["results"]}


def _reference_map(path):
    return {json.loads(line)["id"]: json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def _metric_score(metric):
    value = getattr(metric, "score", None)
    return float(value) if isinstance(value, (int, float)) else value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    load_dotenv(ROOT / ".env", override=False)
    os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "YES"

    from deepeval.metrics import (
        AnswerRelevancyMetric,
        ContextualPrecisionMetric,
        ContextualRecallMetric,
        ContextualRelevancyMetric,
        FaithfulnessMetric,
    )
    try:
        from deepeval.metrics import AnswerCorrectnessMetric
    except ImportError:
        AnswerCorrectnessMetric = None
    from deepeval.metrics import GEval
    from deepeval.test_case import LLMTestCase, LLMTestCaseParams

    references = _reference_map(args.dataset)
    payload = json.loads(args.results.read_text(encoding="utf-8"))
    model = RecordingGPTModel(args.ledger)
    output = {"model": MODEL, "metrics_scope": "answer metrics for all cases; retrieval-context metrics only when evidence was retrieved", "architectures": []}
    for architecture in payload["architectures"]:
        architecture_name = architecture["architecture"]
        case_results = []
        for result in architecture["results"]:
            ref = references[result["case_id"]]
            answer = result.get("answer", "")
            contexts = result.get("retrieved_evidence", [])
            if isinstance(contexts, list):
                contexts = [str(item) for item in contexts]
            expected_output = ref.get("expected_answer") or " ".join(ref.get("required_factual_claims", []))
            case = LLMTestCase(input=ref["question"], actual_output=answer, expected_output=expected_output, retrieval_context=contexts)
            metrics = [
                ("answer_relevancy", AnswerRelevancyMetric(model=model, async_mode=False)),
            ]
            if AnswerCorrectnessMetric is not None:
                metrics.append(("answer_correctness", AnswerCorrectnessMetric(model=model, async_mode=False)))
            else:
                metrics.append(("answer_correctness", GEval(
                    name="Answer Correctness",
                    criteria="The answer must satisfy the independent expected answer and required factual claims without prohibited claims.",
                    evaluation_params=[LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT, LLMTestCaseParams.EXPECTED_OUTPUT],
                    model=model, async_mode=False,
                )))
            if contexts:
                metrics.extend([
                    ("faithfulness", FaithfulnessMetric(model=model, async_mode=False)),
                    ("contextual_precision", ContextualPrecisionMetric(model=model, async_mode=False)),
                    ("contextual_recall", ContextualRecallMetric(model=model, async_mode=False)),
                    ("contextual_relevancy", ContextualRelevancyMetric(model=model, async_mode=False)),
                ])
            scores = {}
            errors = {}
            for name, metric in metrics:
                try:
                    metric.measure(case, _show_indicator=False)
                    scores[name] = {"score": _metric_score(metric), "reason": getattr(metric, "reason", None)}
                except Exception as exc:
                    errors[name] = {"type": type(exc).__name__, "message": str(exc)[:240]}
            case_results.append({"case_id": result["case_id"], "scores": scores, "errors": errors, "applicable_metric_count": len(metrics)})
        output["architectures"].append({"architecture": architecture_name, "results": case_results})
    ledger = json.loads(args.ledger.read_text(encoding="utf-8"))
    output["budget_after_judges"] = ledger
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "spent_usd": ledger.get("spent_usd"), "calls": len(ledger.get("calls", []))}), flush=True)


if __name__ == "__main__":
    main()
