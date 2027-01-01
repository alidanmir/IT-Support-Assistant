import os

os.environ["OPENAI_API_KEY"] = ""
os.environ["IT_SUPPORT_SKIP_STARTUP_INGEST"] = "1"

from fastapi.testclient import TestClient

import backend.main as backend
from backend.main import app, auth
from src.demo_limits import DemoLimitExceeded, InMemoryBudget
from src.tickets import create_dock_ticket, get_ticket

client = TestClient(app)


def _anonymous_token():
    response = client.post("/auth/anonymous")
    assert response.status_code == 200
    return response.json()


def test_health_is_public_but_chat_requires_anonymous_session():
    assert client.get("/").status_code == 200
    assert client.post("/chat", json={"question": "hello"}).status_code == 401


def test_project_vercel_preview_origin_is_allowed_by_cors():
    origin = "https://it-support-assistant-preview123-it-support-assistant.vercel.app"
    response = client.options(
        "/chat",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_anonymous_sessions_are_signed_isolated_and_expire(monkeypatch):
    auth._attempts.clear()
    first = _anonymous_token()
    second = _anonymous_token()
    assert first["session_id"] != second["session_id"]
    assert first["access_token"] != second["access_token"]
    assert client.post(
        "/conversation/reset",
        headers={"Authorization": f"Bearer {first['access_token']}"},
    ).json()["session_id"] == first["session_id"]
    assert client.post(
        "/chat",
        headers={"Authorization": f"Bearer {first['access_token']}"},
        json={"question": "hello", "session_id": second["session_id"]},
    ).status_code == 403

    token = first["access_token"]
    monkeypatch.setattr("src.demo_auth.time.time", lambda: 9999999999)
    assert client.post(
        "/chat", headers={"Authorization": f"Bearer {token}"}, json={"question": "hello"}
    ).status_code == 401


def test_anonymous_session_issuance_is_rate_limited(monkeypatch):
    monkeypatch.setenv("DEMO_SESSION_ISSUES_PER_MINUTE", "1")
    auth._attempts.clear()
    assert client.post("/auth/anonymous").status_code == 200
    assert client.post("/auth/anonymous").status_code == 429


def test_provider_failure_is_safe_after_anonymous_session(monkeypatch):
    monkeypatch.setenv("DEMO_SESSION_ISSUES_PER_MINUTE", "5")
    # backend.main may have been imported by another test module while the
    # local .env contained a provider key. Isolate the provider-unavailable
    # condition explicitly instead of relying on import order.
    monkeypatch.setattr(backend, "client", None)
    auth._attempts.clear()
    token = _anonymous_token()["access_token"]
    assert client.post(
        "/chat", headers={"Authorization": f"Bearer {token}"}, json={"question": "hello"}
    ).status_code == 503


def test_ticket_ownership_and_duplicate_prevention(tmp_path, monkeypatch):
    from src import tickets

    monkeypatch.setattr(tickets, "TICKET_FILE", tmp_path / "tickets.json")
    first = create_dock_ticket("Dell", "WD19", "black monitor", "restarted", "session-a")
    duplicate = create_dock_ticket("Dell", "WD19", "black monitor", "restarted", "session-a")
    assert duplicate["ticket_id"] == first["ticket_id"]
    assert duplicate["duplicate"] is True
    assert get_ticket(first["ticket_id"], "session-b")["error"]
    assert get_ticket(first["ticket_id"], "session-a")["ticket_id"] == first["ticket_id"]


def test_request_and_token_budgets_reject_exhaustion():
    budget = InMemoryBudget(
        session_requests=1, client_requests=1, application_requests=1,
        input_tokens=2, cumulative_tokens=4, concurrent_requests=1,
    )
    reservation = budget.reserve("s", "c", 2)
    try:
        budget.reserve("s", "c", 1)
    except DemoLimitExceeded:
        pass
    else:
        raise AssertionError("budget should reject a second request")
    reservation.finish()


def test_conversation_reset_preserves_usage_allowance():
    auth._attempts.clear()
    token_data = _anonymous_token()
    session_id = token_data["session_id"]
    reservation = backend.budget.reserve(session_id, "test-client", 1, 1)
    requests_before_reset = len(backend.budget._sessions[session_id])
    response = client.post(
        "/conversation/reset",
        headers={"Authorization": f"Bearer {token_data['access_token']}"},
    )
    assert response.status_code == 200
    assert len(backend.budget._sessions[session_id]) == requests_before_reset
    reservation.finish()
