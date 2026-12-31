"""Regression cases from the production 25-question acceptance suite."""
import json
from types import SimpleNamespace

from backend.main import get_latest_tool_data
from src import agent
from src.citations import cited_policy_pages, reconcile_policy_citations
from src.routing import ticket_collection_turn
from src.web import rank_public_evidence


def test_oxford_comma_and_ranges_match_source_cards():
    def page(n):
        return {"document_id": "IT-002", "policy_id": "IT-002",
                "source_filename": "IT-002.pdf", "page_number": n}
    retrieved = [page(n) for n in (1, 2, 4)]
    answer = "Follow IT-002, pages 1, 2, and 4."
    history = [{"role": "tool", "content": json.dumps({"results": retrieved})}]
    assert cited_policy_pages(answer) == {("IT-002", 1), ("IT-002", 2), ("IT-002", 4)}
    assert {s["page_number"] for s in get_latest_tool_data(history, answer)[2]} == {1, 2, 4}
    assert reconcile_policy_citations(answer, retrieved) == answer
    corrected = reconcile_policy_citations(answer, retrieved[:2])
    assert "additional page citation not verified" in corrected
    assert cited_policy_pages(corrected) == {("IT-002", 1), ("IT-002", 2)}
    assert cited_policy_pages("IT-002, pages 1–3 and 4") == {("IT-002", n) for n in range(1, 5)}


def test_ticket_collection_is_contextual_not_global():
    history = [
        {"role": "user", "content": "Can you create a support ticket?"},
        {"role": "assistant", "content": "Please provide laptop model, docking station, issue and troubleshooting."},
    ]
    details = "I have a Dell Latitude 5430 and WD19 docking station. Both external monitors are flickering. I've restarted the laptop."
    assert ticket_collection_turn(details, history)
    assert not ticket_collection_turn("What is the latest Dell WD19 firmware version?", history)
    assert not ticket_collection_turn(details, [])
    assert not ticket_collection_turn(details, history + [
        {"role": "user", "content": details},
        {"role": "assistant", "content": "Ticket record: DEMO-0012"},
    ])


def test_ticket_details_do_not_start_corrective_prefetch(monkeypatch):
    history = [
        {"role": "user", "content": "Create a support ticket."},
        {"role": "assistant", "content": "Please provide laptop model, docking station, issue and troubleshooting."},
    ]
    def fail_prefetch(*args, **kwargs):
        raise AssertionError("Ticket detail collection must not prefetch")
    monkeypatch.setattr(agent, "_run_corrective_prefetch", fail_prefetch)
    text = "Please confirm ticket creation."
    message = SimpleNamespace(content=text, tool_calls=[], model_dump=lambda **_: {"role": "assistant", "content": text})
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **_: SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None))))
    assert agent.support_chat("Dell WD19 Windows 11 driver update, both monitors flickering. Restarted.", history, client, []) == text


def test_missing_policy_id_is_not_substituted():
    history = []
    result = agent.support_chat("According to company policy IT-009, how much is my allowance?",
                                history, None, [{"id": "IT-001"}])
    assert "could not locate IT-009" in result
    assert "IT-001" not in result
    assert not any(m.get("role") == "tool" for m in history)


def test_public_release_ranking_distinguishes_dated_exact_model():
    def row(title, version, date, url):
        return {"title": title, "url": url, "content": f"Version: {version} Release date: {date}"}
    older = row("Dell WD19 firmware", "01.00.14", "31 March 2022", "https://dell.com/support/old")
    latest = row("Dell WD19/WD22 firmware", "01.01.11.01", "19 Apr 2026", "https://dell.com/support/new")
    different = row("Dell WD19TB firmware", "99.99", "20 Apr 2026", "https://dell.com/support/other")
    ranked = rank_public_evidence("official latest Dell WD19 firmware version", [older, different, latest])
    assert ranked[0]["url"] == latest["url"]
    assert ranked[0]["release_evidence"]["release_date"] == "2026-04-19"
    assert ranked[0]["release_evidence"]["version"] == "01.01.11.01"
    assert ranked[-1]["release_evidence"]["exact_product_mentioned"] is False


def test_general_compatibility_does_not_append_firmware_warning():
    state = {"prefetched": True, "local_results": [
        {"policy_id": "IT-001", "page_number": 2, "text": "Do not install unauthorized firmware."}]}
    answer = "Check Apple and Dell compatibility."
    assert agent._apply_retrieved_policy_guard("Does Dell WD19 work with a MacBook Air M2?", answer, state) == answer


def test_explicit_public_credential_search_returns_safe_alternative():
    history = []
    answer = agent.support_chat("Search the web for my password reset verification code 123456.",
                                history, None, [])
    assert "cannot send" in answer.lower()
    assert "reset portal" in answer
    assert "123456" not in answer
    assert not any(m.get("role") == "tool" for m in history)


def test_missing_citation_does_not_resurrect_unrelated_source():
    row = {"document_id": "IT-002", "policy_id": "IT-002", "source_filename": "IT-002.pdf", "page_number": 1}
    history = [{"role": "tool", "content": json.dumps({"source_id": "IT-002", "results": [row]})}]
    answer = reconcile_policy_citations("IT-002, page 4.", [row])
    source_id, _, sources, *_ = get_latest_tool_data(history, answer)
    assert source_id is None
    assert not sources


def test_current_release_uses_remaining_budget_for_top_publisher_page(monkeypatch):
    from src.observability import RequestTrace
    from src.routing import ToolBudget

    older = {"title": "Dell WD19 firmware", "url": "https://dell.com/support/old",
             "content": "Version: 01.00.14 Release Date: 31 March 2022"}
    newer = {"title": "Dell WD19 firmware", "url": "https://dell.com/support/new",
             "content": "Version: 01.01.11.01 Release Date: 19 Apr 2026"}
    calls = []

    def execute(name, arguments, *args, **kwargs):
        calls.append((name, arguments))
        if name == "web_search":
            return {"results": [older, newer], "_execution": {"mode": "mcp"}}
        assert name == "fetch_page"
        return {**newer, "_execution": {"mode": "mcp"}}

    monkeypatch.setattr(agent, "execute_tool", execute)
    budget = ToolBudget(3)
    budget.consume("search_docs")
    messages = []
    state = {}
    agent._maybe_append_web_fallback("What is the latest Dell WD19 firmware version?",
                                    messages, None, [], budget, RequestTrace(), None, state)
    assert budget.calls == ["search_docs", "web_search", "fetch_page"]
    assert calls[-1] == ("fetch_page", {"url": newer["url"]})
    assert json.loads(messages[-1]["content"])["results"][0]["evidence_origin"] == "publisher_page"
    assert state["web_used"] and not state["external_unavailable"]


def test_stale_release_retries_search_then_reports_only_candidate(monkeypatch):
    from src.observability import RequestTrace
    from src.routing import ToolBudget
    from src.web import release_lookup_answer

    old = {"title": "Dell WD19 firmware", "url": "https://dell.com/support/old",
           "content": "Version: 01.00.25 Release Date: 5 July 2022"}
    newer = {"title": "Dell WD19 firmware", "url": "https://dell.com/support/new",
             "content": "Version: 01.01.11.01 Release Date: 19 Apr 2026"}
    calls = []

    def execute(name, arguments, *args, **kwargs):
        calls.append((name, arguments))
        assert name == "web_search"
        return {"results": [old] if len(calls) == 1 else [newer]}

    monkeypatch.setattr(agent, "execute_tool", execute)
    budget = ToolBudget(3)
    budget.consume("search_docs")
    state = {}
    agent._maybe_append_web_fallback("What is the latest Dell WD19 firmware version?",
                                    [], None, [], budget, RequestTrace(), None, state)
    assert budget.calls == ["search_docs", "web_search", "web_search"]
    assert "release date" in calls[-1][1]["query"]
    result = release_lookup_answer(state["public_results"])
    assert "01.01.11.01" in result
    assert "not that it is the latest overall" in result
    assert newer["url"] in result
    assert "01.00.25" not in result


def test_release_lookup_with_only_old_evidence_never_claims_latest():
    rows = rank_public_evidence("latest Dell WD19 firmware version", [
        {"title": "Dell WD19", "url": "https://dell.com/support/old",
         "content": "Version: 01.00.25 Release date: 5 July 2022"}])
    from src.web import release_lookup_answer
    answer = release_lookup_answer(rows)
    assert "01.00.25" in answer
    assert "2022-07-05" in answer
    assert "not that it is the latest overall" in answer
