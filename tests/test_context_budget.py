import json
import os
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("IT_SUPPORT_SKIP_STARTUP_INGEST", "1")

import backend.main as backend
import src.agent as agent
from src.context import fit_model_prompt, prompt_tokens, stored_turn, trim_history
from src.demo_limits import (
    DemoLimitExceeded,
    InMemoryBudget,
    configured_token_limit,
    estimate_tokens,
)
from src.tools import assistant_tools


def make_budget(*, cumulative=250000, concurrency=4):
    return InMemoryBudget(session_requests=40, client_requests=60,
                          application_requests=500, input_tokens=8000,
                          cumulative_tokens=cumulative, concurrent_requests=concurrency)


def test_usage_reconciliation_across_rounds_and_unknown_usage():
    budget = make_budget(cumulative=10000)
    request = budget.reserve("s", "c", 1000, 3000)
    request.begin_call(1500, 2000)
    assert budget._reserved["s"] == 3500
    request.settle_call({"prompt_tokens": 1200, "completion_tokens": 50, "total_tokens": 1250})
    assert budget._tokens["s"] == 1250
    assert budget._reserved["s"] == 0
    request.begin_call(2000, 2000)
    request.settle_call(None)
    assert budget._tokens["s"] == 5250
    request.finish()
    request.finish()
    assert budget._active == 0
    assert budget._reserved["s"] == 0


def test_concurrent_reservations_never_double_spend_and_unused_hold_refunded():
    budget = make_budget(cumulative=7000)
    first = budget.reserve("s", "c", 1000, 3500)
    second = budget.reserve("s", "c", 1000, 3500)
    with pytest.raises(DemoLimitExceeded):
        first.begin_call(2000, 2000)
    second.finish()
    first.begin_call(2000, 2000)
    first.settle_call({"total_tokens": 500})
    first.finish()
    assert budget._tokens["s"] == 500
    assert budget._reserved["s"] == 0
    assert budget._active == 0


def test_actual_usage_over_estimate_is_never_discarded():
    budget = make_budget(cumulative=5000)
    request = budget.reserve("s", "c", 1000, 3000)
    request.begin_call(1000, 2000)
    request.settle_call({"total_tokens": 5100})
    request.finish()
    assert budget._tokens["s"] == 5100
    with pytest.raises(DemoLimitExceeded):
        budget.reserve("s", "c", 1, 1)


def test_history_preserves_recent_confirmation_and_actual_ticket_record():
    history = [{"role": "user", "content": "old " * 2000},
               {"role": "assistant", "content": "old answer"}]
    history += stored_turn("I am using Dell Latitude 5420 and a WD19.",
                           "Please confirm the support ticket.", None)
    kept = trim_history(history, token_limit=180)
    assert len(kept) == 2
    assert "WD19" in kept[0]["content"]
    assert agent._has_explicit_confirmation("Yes, create the ticket", kept)
    new_turn = stored_turn("Yes, create the ticket", "The request succeeded.",
                           {"ticket_id": "DEMO-0001", "status": "open", "laptop_model": "Dell"})
    assert "DEMO-0001" in new_turn[-1]["content"]


def test_prompt_prunes_old_turns_and_shrinks_current_evidence_without_mutation():
    old = [{"role": "user", "content": "old " * 9000},
           {"role": "assistant", "content": "old answer"}]
    tool = {"role": "assistant", "tool_calls": [{
        "id": "call_a", "type": "function",
        "function": {"name": "search_docs", "arguments": '{"query":"dock"}'},
    }]}
    source = {"results": [{"text": "evidence " * 10000, "url": "https://example.com/docs",
                           "title": "Official docs"}]}
    result = {"role": "tool", "tool_call_id": "call_a", "content": json.dumps(source)}
    messages = [{"role": "system", "content": agent.SYSTEM_PROMPT}] + old + [
        {"role": "user", "content": "Current dock question"}, tool, result]
    fitted = fit_model_prompt(messages, 2, max_input_tokens=8000, tools=assistant_tools)
    assert prompt_tokens(fitted, assistant_tools) <= 8000
    assert fitted[-2] == tool
    reduced = json.loads(fitted[-1]["content"])["results"][0]
    assert reduced["url"] == "https://example.com/docs"
    assert reduced["title"] == "Official docs"
    assert len(reduced["text"]) < len(source["results"][0]["text"])
    assert json.loads(result["content"]) == source
    assert all("old answer" != item.get("content") for item in fitted)


def test_twenty_turns_use_actual_usage_with_old_retrieval_removed(monkeypatch):
    budget = make_budget()
    monkeypatch.setattr(backend, "budget", budget)
    monkeypatch.setattr(agent, "requires_corrective_rag", lambda _: False)
    backend.auth._attempts.clear()
    backend.request_windows.clear()
    calls = []
    source = {"source_id": "IT-001", "title": "Dock policy", "content": "IT approval. " * 900}
    monkeypatch.setattr(agent, "execute_tool", lambda *args, **kwargs: source)

    class Message:
        def __init__(self, content, tool_calls):
            self.content = content
            self.tool_calls = tool_calls

        def model_dump(self, **kwargs):
            data = {"role": "assistant", "content": self.content}
            if self.tool_calls:
                data["tool_calls"] = [{
                    "id": tool.id, "type": "function",
                    "function": {"name": tool.function.name, "arguments": tool.function.arguments},
                } for tool in self.tool_calls]
            return data

    def create(**kwargs):
        messages = kwargs["messages"]
        assert kwargs["max_tokens"] == 2000
        assert prompt_tokens(messages, kwargs["tools"]) <= 8000
        calls.append(kwargs)
        if len(calls) % 2:
            assert not any(message["role"] == "tool" for message in messages)
            tool = SimpleNamespace(id="call_test", function=SimpleNamespace(
                name="search_it_policy", arguments='{"query":"dock"}'))
            message = Message(None, [tool])
        else:
            message = Message("IT approval is required. " + "Follow-up detail. " * 120, [])
            assert any(message["role"] == "tool" for message in messages)
        usage = SimpleNamespace(prompt_tokens=900, completion_tokens=100, total_tokens=1000)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)

    monkeypatch.setattr(backend, "client", SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    http = TestClient(backend.app)
    session = http.post("/auth/anonymous").json()
    headers = {"Authorization": "Bearer " + session["access_token"]}
    sid = session["session_id"]
    for number in range(20):
        reply = http.post("/chat", headers=headers, json={"question": f"Dock policy follow-up {number}?"})
        assert reply.status_code == 200, reply.text
        assert reply.json()["source_id"] == "IT-001"
        assert reply.json()["sources"]
        assert budget._active == 0 and budget._reserved[sid] == 0
    assert len(calls) == 40
    assert budget._tokens[sid] == 40000
    assert all(message["role"] in {"user", "assistant"} for message in backend.sessions[sid])
    assert "follow-up 19" in backend.sessions[sid][-2]["content"]
    assert estimate_tokens(json.dumps(backend.sessions[sid])) <= 8000
    http.post("/conversation/reset", headers=headers)
    assert budget._tokens[sid] == 40000


@pytest.mark.parametrize("name,previous,new", [
    ("DEMO_MAX_INPUT_TOKENS", 1200, 8000),
    ("DEMO_MAX_OUTPUT_TOKENS", 800, 2000),
    ("DEMO_MAX_CUMULATIVE_TOKENS", 20000, 250000),
])
def test_legacy_render_defaults_migrate_without_overriding_custom_values(monkeypatch, name, previous, new):
    monkeypatch.delenv("DEMO_TOKEN_LIMITS_CONFIG_VERSION", raising=False)
    monkeypatch.delenv(name, raising=False)
    assert configured_token_limit(name, previous, new) == new
    monkeypatch.setenv(name, str(previous))
    assert configured_token_limit(name, previous, new) == new
    monkeypatch.setenv(name, "123")
    assert configured_token_limit(name, previous, new) == 123
    monkeypatch.setenv(name, str(previous))
    monkeypatch.setenv("DEMO_TOKEN_LIMITS_CONFIG_VERSION", "2")
    assert configured_token_limit(name, previous, new) == previous


def test_health_reports_effective_limits_without_secrets(monkeypatch):
    monkeypatch.setattr(backend, "MAX_INPUT_TOKENS", 8000)
    monkeypatch.setattr(backend, "MAX_OUTPUT_TOKENS", 2000)
    monkeypatch.setattr(backend, "MAX_CUMULATIVE_TOKENS", 250000)
    payload = TestClient(backend.app).get("/").json()
    assert payload["token_limits"] == {"input": 8000, "output": 2000, "session": 250000}
