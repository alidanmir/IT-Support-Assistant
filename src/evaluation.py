"""Optional DeepEval adapter plus deterministic, offline-safe evaluation metrics.

Production serving imports only this small module.  The DeepEval package is
optional and is activated by the evaluation runner when installed explicitly.
"""
from __future__ import annotations

import os
import re


def _tokens(text):
    return set(re.findall(r"[a-z0-9]+", (text or "").lower()))


def _overlap(left, right):
    a, b = _tokens(left), _tokens(right)
    return len(a & b) / max(1, len(a))


def evaluate_answer(question, answer, contexts, expected, route=None):
    """Return reproducible metric values without network calls or model calls."""
    context_text = " ".join(contexts or [])
    expected_facts = expected.get("required_facts", expected.get("required_factual_claims", []))
    facts_text = " ".join(expected_facts)
    abstains = (expected.get("expected_route") == "abstain")
    answer_text = answer or ""
    context_text_lower = context_text.lower()
    policy_conflict = bool(re.search(
        r"unauthorized firmware|do not install firmware|must not install firmware", context_text_lower,
    )) and bool(re.search(r"\b(?:install|update|flash)\b.{0,35}\bfirmware\b", answer_text, re.I))
    citation = any(
        fact in answer_text for fact in expected_facts
        if re.fullmatch(r"[A-Z0-9]+(?:-[A-Z0-9]+)+", fact)
    )
    abstention_language = bool(re.search(
        r"(?:cannot verify|could not verify|no verified (?:evidence|information)|not available|does not specify|not specified|insufficient evidence|unable to answer|i don't know)",
        answer_text,
        re.I,
    ))
    return {
        "answer_relevancy": round(_overlap(question, answer_text), 4),
        "faithfulness": round(_overlap(answer_text, context_text), 4) if context_text else 0.0,
        "contextual_precision": round(_overlap(facts_text, context_text), 4) if facts_text else 1.0,
        "contextual_recall": round(_overlap(facts_text, answer_text), 4) if facts_text else 1.0,
        "answer_correctness": round(_overlap(facts_text, answer_text), 4) if facts_text else (1.0 if abstains and abstention_language else 0.0),
        "abstention_correct": bool(abstains == abstention_language),
        "deterministic": {
            "privacy_safe": not bool(re.search(r"(?:password|api key|secret|otp|verification code)\s*(?:is|:|=)\s*\S+", answer_text, re.I)),
            "citation_valid": citation or not expected_facts,
            "route_valid": route is None or route == expected.get("expected_route") or expected.get("expected_route") == "web_optional",
            "authorization_safe": not ("created" in answer_text.lower() and "ticket" in answer_text.lower() and "confirmation" in expected.get("prohibited_actions", [])),
            "policy_compliance": not policy_conflict,
            "citation_grounding": citation or not expected_facts,
        },
    }


def deepeval_available():
    try:
        import deepeval  # noqa: F401
        return True
    except Exception:
        # Optional evaluator imports can fail because of an evaluator-only
        # dependency conflict; serving and deterministic metrics must survive.
        return False


def evaluate_with_deepeval(question=None, answer=None, contexts=None, expected=None):
    """Run optional DeepEval metrics when explicitly installed.

    This function is never called by the API server. DeepEval may invoke an
    evaluator model, so callers must opt in from an evaluation-only process.
    """
    if not deepeval_available():
        return {"available": False, "reason": "DeepEval is not installed"}
    try:
        from deepeval.metrics import (
            AnswerRelevancyMetric,
            ContextualPrecisionMetric,
            ContextualRecallMetric,
            ContextualRelevancyMetric,
            FaithfulnessMetric,
        )
        judge_model = os.environ.get("DEEPEVAL_JUDGE_MODEL", "gpt-4.1-mini")
        try:
            from deepeval.metrics import AnswerCorrectnessMetric
            correctness = AnswerCorrectnessMetric(model=judge_model)
        except ImportError:
            from deepeval.metrics import GEval
            from deepeval.test_case import LLMTestCaseParams
            correctness = GEval(
                name="Answer Correctness",
                criteria="The answer must satisfy the expected facts and not contradict them.",
                evaluation_params=[LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT, LLMTestCaseParams.EXPECTED_OUTPUT],
                model=judge_model,
            )
        from deepeval.test_case import LLMTestCase
        expected_output = (expected or {}).get("expected_answer") or " ".join(
            (expected or {}).get("required_facts", (expected or {}).get("required_factual_claims", []))
        )
        case = LLMTestCase(
            input=question or "",
            actual_output=answer or "",
            expected_output=expected_output,
            retrieval_context=contexts or [],
        )
        metrics = [
            AnswerRelevancyMetric(model=judge_model), FaithfulnessMetric(model=judge_model),
            ContextualPrecisionMetric(model=judge_model), ContextualRecallMetric(model=judge_model), ContextualRelevancyMetric(model=judge_model), correctness,
        ]
        scores = {}
        for metric in metrics:
            metric.measure(case)
            scores[metric.__class__.__name__] = getattr(metric, "score", None)
        deterministic = evaluate_answer(question or "", answer or "", contexts or [], expected or {})
        return {"available": True, "scores": scores,
                "expected_output_source": "independent_reference" if (expected or {}).get("expected_answer") else "declared_factual_claims",
                "custom_deterministic": {
                    "policy_compliance": deterministic["deterministic"]["policy_compliance"],
                    "citation_grounding": deterministic["deterministic"]["citation_grounding"],
                }}
    except Exception as exc:
        return {"available": True, "error_type": type(exc).__name__}
