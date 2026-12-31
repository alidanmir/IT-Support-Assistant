import json
import os
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("IT_SUPPORT_SKIP_STARTUP_INGEST", "1")

import backend.main as backend
import src.agent as agent
from src.demo_limits import InMemoryBudget
from src.streaming import StreamCancelled, collect_completion


def chunk(content=None, calls=None, finish=None, usage=None):
    return SimpleNamespace(
        choices=[SimpleNamespace(
            delta=SimpleNamespace(content=content, tool_calls=calls),
            finish_reason=finish,
        )] if not usage else [],
        usage=usage,
    )


class FakeStream:
    def __init__(self, chunks):
        self.chunks = chunks
        self.closed = False

    def __iter__(self):
        yield from self.chunks

    def close(self):
        self.closed = True


def fake_client(*streams):
    calls = []

    def create(**kwargs):
        assert kwargs["stream"] is True
        assert kwargs["stream_options"] == {"include_usage": True}
        stream = streams[len(calls)]
        calls.append(kwargs)
        return stream

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def tool_part(call_id=None, name=None, arguments=None):
    return SimpleNamespace(index=0, id=call_id,
                           function=SimpleNamespace(name=name, arguments=arguments))


def test_native_stream_delivers_text_before_completion_and_preserves_usage():
    events = []
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=4, total_tokens=14)

    def chunks():
        yield chunk("Hello ")
        assert events == [{"type": "delta", "text": "Hello "}]
        yield chunk("world")
        yield chunk(finish="stop")
        yield chunk(usage=usage)

    stream = FakeStream(chunks())
    message, measured = collect_completion(fake_client(stream), {}, events.append,
                                           lambda: False, show_draft=True)
    assert message.content == "Hello world"
    assert measured is usage
    assert stream.closed


def test_tool_round_never_streams_arguments_and_discards_preliminary_text():
    stream = FakeStream([
        chunk("Checking"),
        chunk(calls=[tool_part("call_1", "search_it_policy", '{"query":')]),
        chunk(calls=[tool_part(arguments='"dock"}')]),
        chunk(finish="tool_calls"),
    ])
    events = []
    message, _ = collect_completion(fake_client(stream), {}, events.append,
                                    lambda: False, show_draft=True)
    assert events == [{"type": "delta", "text": "Checking"}, {"type": "reset"}]
    assert json.loads(message.tool_calls[0].function.arguments) == {"query": "dock"}
    assert message.model_dump()["tool_calls"][0]["id"] == "call_1"


def test_ticket_round_and_unavailable_external_drafts_can_be_buffered():
    events = []
    stream = FakeStream([chunk("Ticket complete"), chunk(finish="stop")])
    message, _ = collect_completion(fake_client(stream), {}, events.append,
                                    lambda: False, show_draft=False)
    assert events == []
    assert message.content == "Ticket complete"


def test_cancel_and_truncation_close_provider_stream():
    events = []
    stream = FakeStream([chunk("Partial")])
    with pytest.raises(RuntimeError, match="before completion"):
        collect_completion(fake_client(stream), {}, events.append,
                           lambda: False, show_draft=True)
    assert stream.closed
    assert events[-1] == {"type": "reset"}
    stream = FakeStream([chunk("Never displayed")])
    with pytest.raises(StreamCancelled):
        collect_completion(fake_client(stream), {}, events.append,
                           lambda: True, show_draft=True)
    assert stream.closed


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(backend, "budget", InMemoryBudget(
        session_requests=5, client_requests=5, application_requests=10,
        input_tokens=8000, cumulative_tokens=250000, concurrent_requests=1,
    ))
    backend.auth._attempts.clear()
    backend.request_windows.clear()
    api = TestClient(backend.app)
    session = api.post("/auth/anonymous").json()
    return api, {"Authorization": "Bearer " + session["access_token"]}, session["session_id"]


def test_stream_route_uses_agent_and_retains_final_sources_and_history(api, monkeypatch):
    http, headers, session_id = api
    monkeypatch.setattr(agent, "requires_corrective_rag", lambda _: False)
    monkeypatch.setattr(agent, "execute_tool", lambda *args, **kwargs: {
        "source_id": "IT-001", "title": "Dock policy", "content": "IT approval required",
    })
    monkeypatch.setattr(backend, "client", fake_client(
        FakeStream([chunk(calls=[tool_part("call_1", "search_it_policy", '{"query":"dock"}')]),
                    chunk(finish="tool_calls"),
                    chunk(usage=SimpleNamespace(total_tokens=90, prompt_tokens=80, completion_tokens=10))]),
        FakeStream([chunk("IT approval "), chunk("required."), chunk(finish="stop"),
                    chunk(usage=SimpleNamespace(total_tokens=110, prompt_tokens=100, completion_tokens=10))]),
    ))
    response = http.post("/chat/stream", headers=headers, json={"question": "May I buy a dock?"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    events = [json.loads(line) for line in response.iter_lines()]
    assert [event["type"] for event in events] == ["status", "delta", "delta", "final"]
    final = events[-1]["data"]
    assert final["response"] == "IT approval required."
    assert final["session_id"] == session_id
    assert final["source_id"] == "IT-001"
    assert final["sources"]
    assert final["request_id"]
    assert backend.sessions[session_id][-1]["content"] == final["response"]
    assert backend.budget._tokens[session_id] == 200
    assert backend.budget._reserved[session_id] == 0
    assert backend.budget._active == 0


def test_stream_route_preserves_auth_and_budget_checks(api, monkeypatch):
    http, headers, _ = api
    assert http.post("/chat/stream", json={"question": "hello"}).status_code == 401
    assert http.post("/chat/stream", headers=headers,
                     json={"question": "hello", "session_id": "another"}).status_code == 403
    monkeypatch.setattr(backend, "client", object())
    reservation = backend.budget.reserve("other", "other", 1)
    try:
        assert http.post("/chat/stream", headers=headers,
                         json={"question": "hello"}).status_code == 429
    finally:
        reservation.finish()


def test_reset_during_stream_does_not_commit_partial_history(api, monkeypatch):
    http, headers, session_id = api
    monkeypatch.setattr(backend, "client", object())

    def reset_during_generation(question, history, *args, stream_event, **kwargs):
        stream_event({"type": "delta", "text": "partial"})
        backend.session_generations[session_id] += 1
        backend.sessions[session_id] = []
        history.append({"role": "assistant", "content": "old"})
        return "old"

    monkeypatch.setattr(backend, "support_chat", reset_during_generation)
    response = http.post("/chat/stream", headers=headers, json={"question": "hello"})
    events = [json.loads(line) for line in response.iter_lines()]
    assert events[-1]["type"] == "error"
    assert backend.sessions[session_id] == []
    assert backend.budget._active == 0
