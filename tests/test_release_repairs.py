import json
import os
from types import SimpleNamespace

from fastapi.testclient import TestClient

os.environ.setdefault("IT_SUPPORT_SKIP_STARTUP_INGEST", "1")

import backend.main as backend
import src.agent as agent
from src.citations import validate_sources
from src.observability import RequestTrace
from src.routing import grade_evidence, should_use_web


class _CorrectiveChat:
    def create(self, *, messages, **kwargs):
        del kwargs
        if any(message.get("role") == "tool" for message in messages):
            content = "The current public guidance is grounded in the retrieved official source."
        else:
            content = "I could not answer without evidence."
        class Message:
            def __init__(self, text):
                self.content = text
                self.tool_calls = []

            def model_dump(self, exclude_none=True):
                del exclude_none
                return {"role": "assistant", "content": self.content}

        message = Message(content)
        response = SimpleNamespace(choices=[SimpleNamespace(message=message)])
        response.usage = SimpleNamespace(prompt_tokens=10, completion_tokens=8, total_tokens=18)
        return response


class _CorrectiveClient:
    def __init__(self):
        self.chat = SimpleNamespace(completions=_CorrectiveChat())


def test_evidence_grading_routes_insufficient_fresh_public_evidence():
    grade = grade_evidence(
        "What is the latest official Dell WD19 firmware guidance?",
        [{"text": "A general docking station troubleshooting guide.", "last_updated": "unknown"}],
    )
    assert should_use_web(grade, True)
    assert grade["freshness"] < 0.65


def test_automatic_web_fallback_and_external_source_provenance(monkeypatch):
    calls = []

    def fake_execute(name, arguments, client, policies, **kwargs):
        del client, policies, kwargs
        calls.append((name, arguments))
        if name == "search_docs":
            return {
                "results": [{
                    "document_id": "SYN-DOCK-001",
                    "title": "Dock troubleshooting",
                    "source_filename": "synthetic_troubleshooting.json",
                    "text": "General troubleshooting only.",
                    "last_updated": "unknown",
                    "source_type": "internal_document",
                }],
                "_execution": {"mode": "mcp", "status": "completed"},
            }
        if name == "web_search":
            return {
                "query": arguments["query"],
                "results": [{
                    "title": "Dell Support - WD19 firmware",
                    "url": "https://www.dell.com/support/home/en-us/product-support/product/dell-wd19-dock/drivers",
                    "content": "Official firmware guidance.",
                    "source_type": "external",
                }],
                "_execution": {"mode": "mcp", "status": "completed"},
            }
        return {"error": "unexpected tool"}

    monkeypatch.setattr(agent, "execute_tool", fake_execute)
    history = []
    trace = RequestTrace()
    response = agent.support_chat(
        "What is the latest official Dell WD19 firmware guidance?",
        history,
        _CorrectiveClient(),
        [],
        trace=trace,
    )
    assert "retrieved official source" in response
    assert [name for name, _ in calls] == ["search_docs", "read_document", "web_search"]
    assert any(
        json.loads(message["content"]).get("results", [{}])[0].get("url")
        for message in history
        if message.get("role") == "tool" and "results" in message.get("content", "")
    )
    record = trace.finish("web")
    assert any(span["name"] == "web_fallback" for span in record["spans"])


def test_private_query_is_blocked_without_external_execution(monkeypatch):
    calls = []

    def fake_execute(name, arguments, client, policies, **kwargs):
        del arguments, client, policies, kwargs
        calls.append(name)
        return {"results": [], "_execution": {"mode": "mcp", "status": "completed"}} if name == "search_docs" else {}

    monkeypatch.setattr(agent, "execute_tool", fake_execute)
    history = []
    response = agent.support_chat(
        "What is the latest firmware guidance? My password is abc123.",
        history,
        _CorrectiveClient(),
        [],
    )
    assert "private" in response.lower()
    assert calls == ["search_docs"]


def test_web_provider_failure_abstains_without_claiming_success(monkeypatch):
    def fake_execute(name, arguments, client, policies, **kwargs):
        del arguments, client, policies, kwargs
        if name == "search_docs":
            return {"results": [], "_execution": {"mode": "mcp", "status": "completed"}}
        return {"unavailable": True, "reason": "provider down", "results": [], "_execution": {"mode": "local_fallback", "status": "completed"}}

    monkeypatch.setattr(agent, "execute_tool", fake_execute)
    response = agent.support_chat(
        "What is the latest official Dell WD19 firmware guidance?",
        [],
        _CorrectiveClient(),
        [],
    )
    assert "won't guess" in response


def test_sources_are_deduplicated_and_must_be_retrieved():
    retrieved = [{
        "title": "Dell Support",
        "url": "https://www.dell.com/support?a=1#fragment",
        "source_type": "external",
    }]
    valid = validate_sources(
        retrieved + [{"title": "fabricated", "url": "https://example.com"}],
        retrieved,
    )
    assert len(valid) == 1
    assert valid[0]["citation_valid"] is True


def test_authenticated_reset_preserves_session_identity_and_clears_history():
    client = TestClient(backend.app)
    backend.auth._attempts.clear()
    token_data = client.post("/auth/anonymous").json()
    session_id = token_data["session_id"]
    backend.sessions[session_id] = [{"role": "user", "content": "old"}]
    response = client.post(
        "/conversation/reset",
        headers={"Authorization": f"Bearer {token_data['access_token']}"},
    )
    assert response.status_code == 200
    assert response.json()["session_id"] == session_id
    assert backend.sessions[session_id] == []


def test_provider_quota_is_returned_as_a_friendly_message():
    class RateLimitError(Exception):
        pass

    class QuotaChat:
        def create(self, **kwargs):
            del kwargs
            raise RateLimitError("You exceeded your current quota.")

    quota_client = SimpleNamespace(chat=SimpleNamespace(completions=QuotaChat()))
    response = agent.support_chat("How do I reset my password?", [], quota_client, [])
    assert "usage limit" in response.lower()
    assert "quota" not in response.lower()


def test_ticket_creation_requires_user_confirmation_not_model_flag(monkeypatch):
    result = agent.execute_tool(
        "create_dock_ticket",
        {
            "laptop_model": "Dell",
            "docking_station_model": "WD19",
            "issue_description": "monitor blank",
            "troubleshooting_steps": "restarted",
            "user_confirmed": True,
        },
        None,
        [],
        owner_session_id="session-a",
        confirmation_text="Create a ticket with those details",
        confirmation_history=[],
    )
    assert "confirmation" in result["error"].lower()
