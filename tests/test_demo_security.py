import os

os.environ["OPENAI_API_KEY"] = ""
os.environ["DEMO_ACCESS_CODE"] = "test-demo-code"
os.environ["IT_SUPPORT_SKIP_STARTUP_INGEST"] = "1"

from fastapi.testclient import TestClient

from backend.main import app, auth
from src.demo_limits import DemoLimitExceeded, InMemoryBudget
from src.tickets import create_dock_ticket, get_ticket

client = TestClient(app)


def test_health_is_public_but_chat_requires_authentication():
    assert client.get("/").status_code == 200
    assert client.post("/chat", json={"question": "hello"}).status_code == 401


def test_invalid_and_expired_demo_sessions_are_rejected(monkeypatch):
    auth._attempts.clear()
    response = client.post("/auth/demo", json={"access_code": "wrong"})
    assert response.status_code == 401

    token = client.post("/auth/demo", json={"access_code": "test-demo-code"}).json()["access_token"]
    monkeypatch.setattr("src.demo_auth.time.time", lambda: 9999999999)
    assert client.post(
        "/chat", headers={"Authorization": f"Bearer {token}"}, json={"question": "hello"}
    ).status_code == 401


def test_authentication_attempts_are_rate_limited(monkeypatch):
    monkeypatch.setenv("DEMO_AUTH_ATTEMPTS_PER_MINUTE", "1")
    auth._attempts.clear()
    assert client.post("/auth/demo", json={"access_code": "wrong"}).status_code == 401
    assert client.post("/auth/demo", json={"access_code": "wrong"}).status_code == 429


def test_provider_failure_is_safe_after_authentication(monkeypatch):
    monkeypatch.setenv("DEMO_AUTH_ATTEMPTS_PER_MINUTE", "5")
    auth._attempts.clear()
    token = client.post("/auth/demo", json={"access_code": "test-demo-code"}).json()["access_token"]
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
    budget.reserve("s", "c", 2)
    try:
        budget.reserve("s", "c", 1)
    except DemoLimitExceeded:
        pass
    else:
        raise AssertionError("budget should reject a second request")
    budget.release()
