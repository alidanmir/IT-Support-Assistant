import hashlib
import json
import re
from types import SimpleNamespace

import pytest

from src.retrieval import _fallback_embedding, build_policy_index


class _FakeEmbeddingResponse:
    def __init__(self, values):
        self.data = [
            SimpleNamespace(index=index, embedding=_fallback_embedding(value))
            for index, value in enumerate(values)
        ]


class _FakeEmbeddings:
    def create(self, *, model, input):
        del model
        values = input if isinstance(input, list) else [input]
        return _FakeEmbeddingResponse(values)


class _FakeMessage:
    def __init__(self, content=None, tool_call=None):
        self.content = content
        self.tool_calls = [tool_call] if tool_call else []

    def model_dump(self, exclude_none=True):
        del exclude_none
        payload = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            payload["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.function.name,
                        "arguments": call.function.arguments,
                    },
                }
                for call in self.tool_calls
            ]
        return {key: value for key, value in payload.items() if value is not None}


class _FakeToolCall:
    def __init__(self, name, arguments):
        self.id = f"call_{hashlib.sha256(name.encode()).hexdigest()[:8]}"
        self.function = SimpleNamespace(name=name, arguments=json.dumps(arguments))


class _FakeChatCompletions:
    def create(self, *, messages, **kwargs):
        del kwargs
        question = next(
            message["content"]
            for message in reversed(messages)
            if message["role"] == "user"
        )
        tool_messages = [message for message in messages if message["role"] == "tool"]
        if not tool_messages:
            lowered = question.lower()
            if "status" in lowered and "demo-" in lowered:
                ticket_id = re.search(r"DEMO-\d+", question, re.IGNORECASE).group(0)
                message = _FakeMessage(
                    tool_call=_FakeToolCall(
                        "get_ticket", {"ticket_id": ticket_id},
                    )
                )
            elif "status" in lowered or "ticket" in lowered and "id" not in lowered:
                message = _FakeMessage("Please provide the ticket ID so I can look it up.")
            else:
                message = _FakeMessage(
                    tool_call=_FakeToolCall("search_it_policy", {"query": question})
                )
        else:
            result = json.loads(tool_messages[-1]["content"])
            if result.get("source_id"):
                message = _FakeMessage(
                    f"Based on {result['source_id']} ({result['title']}):\n\n{result['content']}"
                )
            else:
                message = _FakeMessage(
                    f"Ticket {result.get('ticket_id', 'unknown')} is currently {result.get('status', 'unavailable')}."
                )
        response = SimpleNamespace(choices=[SimpleNamespace(message=message)])
        response.usage = SimpleNamespace(prompt_tokens=0, completion_tokens=0, total_tokens=0)
        return response


class FakeOpenAI:
    def __init__(self):
        self.embeddings = _FakeEmbeddings()
        self.chat = SimpleNamespace(completions=_FakeChatCompletions())


@pytest.fixture
def client():
    return FakeOpenAI()


@pytest.fixture
def policies(client):
    return build_policy_index(client)


def pytest_addoption(parser):
    parser.addoption(
        "--run-live",
        action="store_true",
        default=False,
        help="Run provider-backed tests; requires explicitly configured credentials.",
    )


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-live"):
        return
    skip_live = pytest.mark.skip(reason="live provider tests require --run-live")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip_live)
