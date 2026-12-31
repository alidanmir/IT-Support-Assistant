from fastapi.testclient import TestClient

from backend.main import app, auth
from src.retrieval import load_policies


def test_policy_catalog_requires_valid_anonymous_session():
    client = TestClient(app)
    assert client.get("/policies").status_code == 401
    assert client.get("/policies", headers={"Authorization": "Bearer invalid"}).status_code == 401


def test_policy_catalog_is_exact_read_only_source_without_provider_calls(monkeypatch):
    import backend.main as backend

    class UnavailableProvider:
        def __getattr__(self, name):
            raise AssertionError(f"policy catalog accessed provider: {name}")

    monkeypatch.setattr(backend, "client", UnavailableProvider())
    monkeypatch.setattr(backend, "budget", UnavailableProvider())
    auth._attempts.clear()
    client = TestClient(app)
    session = client.post("/auth/anonymous").json()
    headers = {"Authorization": f"Bearer {session['access_token']}"}
    response = client.get("/policies", headers=headers)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == load_policies()
    assert all(set(item) == {"id", "title", "content"} for item in response.json())
    assert client.post("/policies", headers=headers, json={"id": "IT-001"}).status_code == 405
