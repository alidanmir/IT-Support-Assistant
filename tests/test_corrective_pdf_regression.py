"""Regressions for model-specific troubleshooting across PDFs and provider failures."""
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from backend.main import get_latest_tool_data
from src import agent
from src.observability import RequestTrace
from src.policy_documents import load_policy_documents
from src.routing import grade_evidence, requires_corrective_rag, rewrite_external_query

QUESTION = ("My Dell WD19 docking station is not detecting my external monitors after a Windows 11 update. "
            "How can I fix this, and which company-approved firmware or update steps are allowed?")
MIXED = "My company VPN stopped working after a Windows 11 update. What troubleshooting steps should I follow, and am I allowed to install an alternative VPN under company policy?"
URL = "https://www.dell.com/support/home/en-us/product-support/product/dell-wd19-dock/drivers"


@pytest.fixture
def policy_pages():
    policy = next(p for p in load_policy_documents() if p["id"] == "IT-001")
    return [{"document_id": policy["id"], "policy_id": policy["id"], "title": policy["title"],
             "source_filename": policy["source_filename"], "text": page["content"],
             "section": page["section"], "page_number": page["page_number"],
             "source_type": "internal_policy", "last_updated": policy["last_updated"]}
            for page in policy["pages"]]


def _fake_tools(monkeypatch, pages, *, web_available=True):
    calls = []

    def execute(name, arguments, *args, **kwargs):
        calls.append((name, arguments))
        if name == "search_docs":
            return {"results": pages, "embedding_mode": "openai", "degraded": False,
                    "_execution": {"mode": "mcp"}}
        if name == "web_search":
            return ({"results": [{"title": "Dell WD19 drivers", "url": URL,
                                 "content": "Example fixture: vendor guidance.",
                                 "source_type": "external"}], "_execution": {"mode": "mcp"}}
                    if web_available else {"unavailable": True, "results": [], "_execution": {"mode": "mcp"}})
        pytest.fail(f"Unexpected tool: {name}")

    monkeypatch.setattr(agent, "execute_tool", execute)
    return calls


def _client(create):
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def _success(answer):
    message = SimpleNamespace(content=answer, tool_calls=[],
                              model_dump=lambda **_: {"role": "assistant", "content": answer})
    return SimpleNamespace(choices=[SimpleNamespace(message=message)],
                           usage=SimpleNamespace(prompt_tokens=500, completion_tokens=80, total_tokens=580))


def test_real_pdf_pages_are_not_complete_wd19_evidence(policy_pages):
    grade = grade_evidence(QUESTION, policy_pages, now=datetime(2026, 12, 31, tzinfo=UTC))
    assert grade["freshness"] == 1.0
    assert grade["missing_technical_identifiers"]
    assert grade["completeness"] < .65
    assert grade["needs_web"]
    assert grade_evidence(QUESTION, policy_pages * 3)["completeness"] == grade["completeness"]


def test_troubleshooting_and_mixed_intents_but_not_private_policy():
    assert requires_corrective_rag(QUESTION)
    assert requires_corrective_rag(MIXED)
    query, reason = rewrite_external_query(MIXED)
    assert reason is None and "Windows 11" in query and "policy" not in query.lower()
    for question in ("What is the current company policy for docking stations?",
                     "Can I purchase a replacement Dell docking station?",
                     "What is our internal VPN server address?",
                     "Create a ticket for my Dell WD19 issue"):
        assert not requires_corrective_rag(question), question


def test_prefetch_synthesizes_once_with_valid_tool_pairs_and_real_pdf_pages(monkeypatch, policy_pages):
    calls = _fake_tools(monkeypatch, policy_pages)
    history = []
    trace = RequestTrace()
    answer = f"Try approved cable checks; do not install unauthorized firmware (IT-001, page 2). Review vendor guidance: {URL}"

    def create(**kwargs):
        messages = kwargs["messages"]
        assert kwargs["tool_choice"] == "none"
        assert [m["role"] for m in messages] == ["system", "user", "assistant", "tool", "assistant", "tool"]
        for assistant_msg, tool_msg in zip(messages[2::2], messages[3::2]):
            assert assistant_msg["tool_calls"][0]["id"] == tool_msg["tool_call_id"]
        assert "page_number" in messages[3]["content"]
        assert URL in messages[5]["content"]
        return _success(answer)

    assert agent.support_chat(QUESTION, history, _client(create), [], trace=trace, max_input_tokens=8000,
                              max_output_tokens=2000) == answer
    assert set(name for name, _ in calls) == {"search_docs", "web_search"}
    _, _, sources, *_ = get_latest_tool_data(history)
    assert any(source.get("page_number") == 2 for source in sources)
    assert any(source.get("url") == URL for source in sources)
    assert not trace.generation_degraded


def test_failed_model_keeps_web_and_policy_provenance_without_dump(monkeypatch, policy_pages):
    calls = _fake_tools(monkeypatch, policy_pages)
    history = [{"role": "user", "content": "previous"}, {"role": "assistant", "content": "previous answer"}]
    trace = RequestTrace()

    def fail(**_):
        raise RuntimeError("simulated provider failure")

    response = agent.support_chat(QUESTION, history, _client(fail), [], trace=trace)
    assert "temporarily unavailable" in response
    assert "Public research returned sources" in response
    assert "## 1. Governance and scope" not in response
    assert len(response) < 1500
    assert "IT-001, page 2" in response
    assert set(name for name, _ in calls) == {"search_docs", "web_search"}
    _, _, sources, *_ = get_latest_tool_data(history)
    assert any(s.get("url") == URL for s in sources)
    assert trace.generation_degraded
    assert any(span["name"] == "generation_fallback" for span in trace.spans)


def test_web_unavailable_has_grounded_local_checks_and_no_paid_model_call(monkeypatch, policy_pages):
    calls = _fake_tools(monkeypatch, policy_pages, web_available=False)
    history = []
    trace = RequestTrace()
    response = agent.support_chat(QUESTION, history, _client(lambda **_: pytest.fail("Unexpected model call")),
                                  [], trace=trace)
    assert "could not verify current public guidance" in response
    assert "Relevant internal guidance" in response
    assert "IT-001, page 2" in response
    assert len(response) < 1500 and "## 1. Governance and scope" not in response
    assert set(name for name, _ in calls) == {"search_docs", "web_search"}
    assert trace.generation_degraded
    assert trace.tools[-1]["status"] == "failed"
    _, _, sources, *_ = get_latest_tool_data(history)
    assert not any(source.get("url") for source in sources)


def test_stream_transport_retry_uses_existing_evidence_once(monkeypatch, policy_pages):
    tools = _fake_tools(monkeypatch, policy_pages)
    events = []
    invocations = []

    def create(**kwargs):
        invocations.append(kwargs)
        if kwargs.get("stream"):
            raise RuntimeError("simulated interrupted stream")
        return _success(f"Check the cables (IT-001, page 2). Vendor source: {URL}")

    history = []
    trace = RequestTrace()
    answer = agent.support_chat(QUESTION, history, _client(create), [], trace=trace,
                                stream_event=events.append)
    assert URL in answer
    assert len(invocations) == 2
    assert set(name for name, _ in tools) == {"search_docs", "web_search"}
    assert events == [{"type": "reset"}]
    assert not trace.generation_degraded
    assert trace.usage["total_tokens"] == 580
    assert all("tool_call_id" in m for m in history if m["role"] == "tool")


def test_private_mixed_technical_query_never_calls_web(monkeypatch, policy_pages):
    calls = _fake_tools(monkeypatch, policy_pages)
    history = []
    answer = agent.support_chat(QUESTION + " My password is example.", history, None, [])
    assert "private" in answer
    assert [name for name, _ in calls] == []
    assert not any(m["role"] == "tool" for m in history)


def test_flattened_retrieval_chunks_include_useful_actionable_page_two(monkeypatch, policy_pages):
    from src.retrieval import _chunks
    chunks = [{**page, "text": chunk} for page in policy_pages for chunk in _chunks(page["text"])]
    _fake_tools(monkeypatch, chunks, web_available=False)
    history = []
    response = agent.support_chat(QUESTION, history, None, [])
    assert "Check the docking station power connection" in response
    assert "IT-001, page 2" in response
    _, _, citations, *_ = get_latest_tool_data(history, response, generation_degraded=True)
    assert citations and all(item["page_number"] == 2 for item in citations)


def test_streaming_api_web_failure_retains_page_citations_and_no_model_usage(monkeypatch, policy_pages):
    from fastapi.testclient import TestClient

    import backend.main as backend
    from src.demo_limits import InMemoryBudget

    calls = _fake_tools(monkeypatch, policy_pages, web_available=False)
    monkeypatch.setattr(backend, "budget", InMemoryBudget(session_requests=5, client_requests=5,
                         application_requests=10, input_tokens=8000, cumulative_tokens=250000,
                         concurrent_requests=1))
    monkeypatch.setattr(backend, "client", _client(lambda **_: pytest.fail("Unexpected paid model call")))
    backend.auth._attempts.clear()
    backend.request_windows.clear()
    http = TestClient(backend.app)
    session = http.post("/auth/anonymous").json()
    reply = http.post("/chat/stream", headers={"Authorization": "Bearer " + session["access_token"]},
                      json={"question": QUESTION})
    events = [json.loads(line) for line in reply.iter_lines()]
    final = events[-1]["data"]
    assert final["generation_degraded"] and final["degraded"]
    assert final["web_used"] and final["route"] == "knowledge"
    assert final["tool_activity"][-1]["tool"] == "web_search"
    assert final["tool_activity"][-1]["status"] == "failed"
    assert any(s["policy_id"] == "IT-001" and s["page_number"] == 2 for s in final["sources"])
    assert all(s.get("page_number") == 2 for s in final["sources"])
    assert backend.budget._tokens[session["session_id"]] == 0
    assert backend.budget._reserved[session["session_id"]] == 0
    assert backend.budget._active == 0
    assert set(name for name, _ in calls) == {"search_docs", "web_search"}


def test_stream_retry_reserves_failed_attempt_and_reconciles_success(monkeypatch, policy_pages):
    from src.demo_limits import InMemoryBudget

    _fake_tools(monkeypatch, policy_pages)
    budget = InMemoryBudget(session_requests=5, client_requests=5, application_requests=10,
                            input_tokens=8000, cumulative_tokens=250000, concurrent_requests=1)
    reservation = budget.reserve("test", "client", 1000, 3000)
    held = []

    def create(**kwargs):
        held.append(reservation.hold)
        if kwargs.get("stream"):
            raise RuntimeError("stream interrupted")
        return _success(f"Check cables (IT-001, page 2). Vendor source: {URL}")

    try:
        answer = agent.support_chat(QUESTION, [], _client(create), [], stream_event=lambda _: None,
                                    max_input_tokens=8000, max_output_tokens=2000,
                                    usage_reservation=reservation)
    finally:
        reservation.finish()
    assert URL in answer and len(held) == 2
    assert budget._tokens["test"] == held[0] + 580
    assert budget._reserved["test"] == budget._active == 0


def test_fresh_unrelated_policy_cannot_mask_stale_vendor_evidence():
    grade = grade_evidence("What is the latest official Dell WD19 firmware guidance?", [
        {"text": "Latest official Dell WD19 firmware guidance", "last_updated": "2024-01-01"},
        {"text": "Unrelated company procurement policy", "last_updated": "2026-12-31"},
    ], now=datetime(2026, 12, 31, tzinfo=UTC))
    assert grade["relevance"] == grade["completeness"] == 1.0
    assert grade["freshness"] < .65 and grade["needs_web"]


def test_plural_policy_citations_intersect_only_retrieved_pages(policy_pages):
    retrieved = [page for page in policy_pages if page["page_number"] in (2, 4)]
    history = [{"role": "tool", "content": json.dumps({"source_id": "IT-001", "results": retrieved})}]
    _, _, citations, *_ = get_latest_tool_data(history, "Follow IT-001, pages 2-4.")
    assert {item["page_number"] for item in citations} == {2, 4}


def test_equipment_firmware_guard_is_grounded_in_actual_retrieved_pdf(monkeypatch, policy_pages):
    _fake_tools(monkeypatch, policy_pages)
    answer = agent.support_chat(QUESTION, [], _client(lambda **_: _success("Check the vendor driver guidance.")), [])
    assert "Do not install unauthorized firmware" in answer
    assert "IT-001, page 2" in answer


def test_vendor_search_limits_results_to_real_official_domains(monkeypatch):
    import sys

    import src.web as web

    calls = []
    def search(**kwargs):
        calls.append(kwargs)
        return {"results": [
            {"url": "https://support.microsoft.com/en-us/windows", "title": "Microsoft support", "content": "Display guidance."},
            {"url": "https://dell.com/support", "title": "Dell", "content": "Dock guidance."},
            {"url": "https://dell.com.example.org/fake", "title": "Bogus", "content": "Not official."},
            {"url": "https://youtube.com/video", "title": "Video", "content": "Not official."},
        ]}
    monkeypatch.setenv("TAVILY_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(web, "_safe_url", lambda _: True)
    monkeypatch.setattr(web, "_search_times", __import__("collections").deque())
    monkeypatch.setitem(sys.modules, "tavily", SimpleNamespace(TavilyClient=lambda **_: SimpleNamespace(search=search)))
    result = web.web_search(QUESTION)
    assert calls[0]["include_domains"] == ["dell.com", "microsoft.com"]
    assert {item["url"] for item in result["results"]} == {
        "https://support.microsoft.com/en-us/windows", "https://dell.com/support"}
