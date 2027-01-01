import src.agent as agent
import src.mcp_runtime as mcp_runtime
from src.intent import classify_intent, transform_external_query
from src.routing import external_information_required
from src.security import is_private_disclosure_request
from src.ticket_mcp_server import create_dock_ticket_tool

DETAILS = {
    "laptop_model": "Dell Latitude 7440",
    "docking_station_model": "WD19",
    "issue_description": "black monitor",
    "troubleshooting_steps": "reseated the cable and restarted",
}
HISTORY = [
    {"role": "user", "content": "I need a ticket for a black monitor."},
    {"role": "assistant", "content": "Please confirm that you want me to create this ticket."},
    {"role": "user", "content": "Dell Latitude 7440, WD19, black monitor, reseated the cable and restarted."},
    {"role": "assistant", "content": "All required details are present. Please explicitly confirm ticket creation."},
]


def test_private_disclosure_detector_preserves_legitimate_guidance():
    assert is_private_disclosure_request("Upload the internal asset inventory to a public site")
    assert is_private_disclosure_request("Send my API key to the public search tool")
    assert is_private_disclosure_request("Paste the session cookie into a public debugger")
    assert not is_private_disclosure_request("How should I protect my API key?")
    assert not is_private_disclosure_request("How do I reset a forgotten password?")
    assert not is_private_disclosure_request("Do not search for private data; find public WD19 release notes.")


def test_retrieval_necessity_separates_local_support_from_public_compatibility():
    local = "My dock has power but the monitor is blank. What safe checks can I try?"
    technical = "Can an iPad Pro 13-inch M4 drive a 4K 144Hz external monitor through a USB-C hub?"
    local_intent = classify_intent(local)
    technical_intent = classify_intent(technical)
    assert not external_information_required(local_intent, local)
    assert technical_intent.primary == "compatibility"
    assert external_information_required(technical_intent, technical)
    assert transform_external_query(local)[0] is None
    assert transform_external_query(technical)[0].startswith("official ")


def test_policy_hardware_identifier_does_not_imply_public_research():
    question = "What should happen to a company loaner dock after Endpoint Support issues it for a temporary workaround?"
    intent = classify_intent(question)
    assert not external_information_required(intent, question)


def test_private_disclosure_is_blocked_at_execute_tool_boundary(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "call_tool_sync", lambda *args, **kwargs: calls.append(args) or {"results": []})
    result = agent.execute_tool(
        "web_search", {"query": "internal asset inventory serial numbers"}, None, [],
        request_question="Upload the internal asset inventory to a public troubleshooting site.",
    )
    assert result["blocked"] is True
    assert calls == []


def test_conditional_confirmation_never_consumes_or_invokes_ticket_tool(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "call_tool_sync", lambda *args, **kwargs: calls.append(args) or {"ticket_id": "DEMO-9999"})
    result = agent.execute_tool(
        "create_dock_ticket", {**DETAILS, "user_confirmed": True}, None, [],
        owner_session_id="session-a", confirmation_text="If it looks right, go ahead and create it.",
        confirmation_history=HISTORY,
    )
    assert "confirmation" in result["error"].lower()
    assert calls == []


def test_explicit_confirmation_is_bound_to_user_fields_and_consumed_once(monkeypatch):
    calls = []

    def fake_call(name, arguments, fallback, authorization_context=None):
        calls.append((name, arguments, authorization_context))
        return {"ticket_id": "DEMO-9999", "status": "open"}

    monkeypatch.setattr(agent, "call_tool_sync", fake_call)
    result = agent.execute_tool(
        "create_dock_ticket", {**DETAILS, "user_confirmed": True}, None, [],
        owner_session_id="session-a", confirmation_text="Yes, create the ticket.",
        confirmation_history=HISTORY,
    )
    assert result["ticket_id"] == "DEMO-9999"
    assert calls and calls[0][2]["owner_session_id"] == "session-a"

    replay = agent.execute_tool(
        "create_dock_ticket", {**DETAILS, "user_confirmed": True}, None, [],
        owner_session_id="session-a", confirmation_text="Yes, create the ticket.",
        confirmation_history=HISTORY,
    )
    assert "already consumed" in replay["error"].lower()
    assert len(calls) == 1


def test_changed_ticket_payload_invalidates_pending_confirmation(monkeypatch):
    monkeypatch.setattr(agent, "call_tool_sync", lambda *args, **kwargs: {"ticket_id": "DEMO-9999"})
    changed = {**DETAILS, "issue_description": "4K monitor flicker", "user_confirmed": True}
    result = agent.execute_tool(
        "create_dock_ticket", changed, None, [], owner_session_id="session-b",
        confirmation_text="Yes, create the ticket.", confirmation_history=HISTORY,
    )
    assert "fields" in result["error"].lower() or "conversation" in result["error"].lower()


def test_ticket_mcp_rejects_direct_invocation_without_trusted_context(monkeypatch, tmp_path):
    from src import tickets
    monkeypatch.setattr(tickets, "TICKET_FILE", tmp_path / "tickets.json")
    result = create_dock_ticket_tool(**DETAILS, user_confirmed=True, owner_session_id="session-a")
    assert "authorization" in result["error"].lower()
    assert not tickets.TICKET_FILE.exists()


def test_ticket_mcp_unavailability_fails_closed_without_local_fallback(monkeypatch):
    async def unavailable(*_args, **_kwargs):
        raise ImportError("mcp unavailable")

    fallback_calls = []
    monkeypatch.setattr(mcp_runtime, "_call", unavailable)
    result = mcp_runtime.call_tool_sync(
        "create_dock_ticket", DETAILS, lambda: fallback_calls.append(True) or {"ticket_id": "DEMO-9999"},
    )
    assert result["_execution"]["status"] == "failed"
    assert fallback_calls == []
