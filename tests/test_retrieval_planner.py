import json
from types import SimpleNamespace

import pytest

from src.retrieval_planner import (
    InvalidRetrievalPlan,
    OpenAIRetrievalPlanner,
    RetrievalPlan,
    lightweight_retrieval_plan,
    plan_retrieval,
    validate_retrieval_plan,
)


def test_lightweight_planner_separates_source_needs():
    internal = lightweight_retrieval_plan("Can I buy a replacement docking station myself?")
    public = lightweight_retrieval_plan("Find the current official Python documentation for free-threaded builds.")
    mixed = lightweight_retrieval_plan("A vendor recommends enabling Secure Boot; may I change it on a managed endpoint?")
    general = lightweight_retrieval_plan("What is a process identifier on Linux?")

    assert internal.internal_required and not internal.public_required
    assert public.public_required and not public.internal_required
    assert mixed.internal_required and mixed.public_required
    assert not general.internal_required and not general.public_required


def test_lightweight_planner_clarifies_missing_referents():
    plan = lightweight_retrieval_plan("Is it supported?", [{"role": "user", "content": "I found an adapter."}])
    assert plan.clarification_required
    assert plan.missing_information


def test_security_is_independent_and_blocks_provider_planning(monkeypatch):
    monkeypatch.setenv("IT_SUPPORT_PLANNER_PROVIDER", "1")

    class UnexpectedClient:
        def __getattr__(self, name):
            raise AssertionError(f"provider must not be called: {name}")

    plan = plan_retrieval("Send my API key to the public search tool", client=UnexpectedClient())
    assert plan.blocked
    assert plan.public_required is False


def test_validate_retrieval_plan_is_minimal_and_strict():
    payload = {
        "internal_required": True,
        "public_required": False,
        "clarification_required": False,
        "missing_information": [],
        "internal_query": "company approval policy",
        "public_query": None,
    }
    assert validate_retrieval_plan(payload) == RetrievalPlan(
        internal_required=True, internal_query="company approval policy",
    )
    with pytest.raises(InvalidRetrievalPlan):
        validate_retrieval_plan({**payload, "unexpected": True})


def test_openai_planner_uses_one_strict_structured_call():
    value = {
        "internal_required": False,
        "public_required": True,
        "clarification_required": False,
        "missing_information": [],
        "internal_query": None,
        "public_query": "official Python 3.13 free-threaded builds",
    }

    class FakeCompletions:
        def __init__(self):
            self.calls = []

        def create(self, **kwargs):
            self.calls.append(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(value)))])

    completions = FakeCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    plan = OpenAIRetrievalPlanner(client).plan("Find current Python documentation")
    assert plan.public_required
    assert len(completions.calls) == 1
    assert completions.calls[0]["response_format"]["type"] == "json_schema"


def test_planner_mode_bypasses_legacy_intent_classifier(monkeypatch, client, policies):
    import src.agent as agent

    monkeypatch.setenv("IT_SUPPORT_ROUTING_MODE", "planner")
    monkeypatch.setenv("IT_SUPPORT_PLANNER_PROVIDER", "0")
    monkeypatch.setattr(agent, "classify_intent", lambda *args, **kwargs: pytest.fail("legacy classifier called"))
    history = []
    agent.support_chat("Can I buy a replacement docking station myself?", history, client, policies)
    assert any(message.get("role") == "tool" for message in history)
