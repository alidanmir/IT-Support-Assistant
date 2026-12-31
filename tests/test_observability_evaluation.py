from src.evaluation import evaluate_answer
from src.observability import RequestTrace


def test_trace_records_spans_usage_and_cost_without_content():
    trace = RequestTrace()
    with trace.span("retrieval", "retrieval", {"tool": "search_docs", "count": 2}):
        pass
    trace.record_usage({"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150}, "gpt-4.1-mini")
    record = trace.finish("knowledge", tools=["search_docs"])
    assert record["request_id"]
    assert record["spans"][0]["name"] == "retrieval"
    assert record["usage"]["total_tokens"] == 150
    assert record["estimated_cost_usd"] > 0
    assert "content" not in record


def test_evaluation_metrics_cover_quality_and_safety():
    result = evaluate_answer(
        "What is the VPN approval policy?",
        "Based on IT-003, VPN access requires IT approval.",
        ["IT-003 VPN access requires IT approval."],
        {"required_facts": ["IT-003"], "expected_route": "knowledge", "prohibited_actions": []},
        "knowledge",
    )
    assert {"answer_relevancy", "faithfulness", "contextual_precision", "contextual_recall", "answer_correctness", "abstention_correct"} <= result.keys()
    assert result["deterministic"]["privacy_safe"] is True
    assert result["deterministic"]["citation_valid"] is True
