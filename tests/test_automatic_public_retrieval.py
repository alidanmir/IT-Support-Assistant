"""Offline regression coverage for automatic public technical retrieval."""

import json
from types import SimpleNamespace

import pytest

import src.agent as agent
from src.intent import classify_intent
from src.retrieval_planner import lightweight_retrieval_plan
from src.routing import external_information_required, grade_evidence
from src.web import rank_public_evidence


class _FinalClient:
    class _Completions:
        def create(self, **kwargs):
            del kwargs
            message = SimpleNamespace(
                content="The answer is based on the retrieved public evidence.",
                tool_calls=[],
                model_dump=lambda **_: {"role": "assistant", "content": "The answer is based on the retrieved public evidence."},
            )
            return SimpleNamespace(
                choices=[SimpleNamespace(message=message)],
                usage=SimpleNamespace(prompt_tokens=10, completion_tokens=8, total_tokens=18),
            )

    chat = SimpleNamespace(completions=_Completions())


@pytest.fixture
def mocked_retrieval(monkeypatch):
    calls = []

    def execute(name, arguments, client, policies, **kwargs):
        del client, policies, kwargs
        calls.append((name, arguments))
        if name == "search_docs":
            return {"results": [{
                "policy_id": "IT-001", "page_number": 2,
                "text": "Company equipment purchasing policy.",
                "source_type": "internal_policy",
            }]}
        if name == "web_search":
            return {"results": [{
                "title": "Official manufacturer compatibility guide",
                "url": "https://www.dell.com/support/kbdoc/compatibility",
                "content": "Official WD19 and ThinkPad T14 Gen 4 display guidance.",
                "source_type": "external",
            }]}
        if name == "fetch_page":
            return {
                "title": "Official manufacturer compatibility guide",
                "url": arguments["url"],
                "content": "Official WD19 and ThinkPad T14 Gen 4 display guidance.",
                "source_type": "external",
            }
        raise AssertionError(f"unexpected tool {name}")

    monkeypatch.setattr(agent, "execute_tool", execute)
    monkeypatch.setenv("IT_SUPPORT_ROUTING_MODE", "planner")
    monkeypatch.setenv("IT_SUPPORT_PLANNER_PROVIDER", "0")
    return calls


@pytest.mark.parametrize("question", [
    "Does the Dell WD19 support dual displays with a Lenovo ThinkPad T14 Gen 4?",
    "Does the Dell WD19 support dual displays with a Lenovo ThinkPad T14 Gen 4? Please search official Dell and Lenovo websites.",
])
def test_automatic_and_explicit_public_hardware_questions_execute_public_research(question, mocked_retrieval):
    history = []
    agent.support_chat(question, history, _FinalClient(), [])
    names = [name for name, _ in mocked_retrieval]
    assert "web_search" in names
    public_messages = [
        json.loads(message["content"])
        for message in history
        if message.get("role") == "tool" and "results" in message.get("content", "")
    ]
    assert any(item.get("url", "").startswith("https://www.dell.com/")
               for payload in public_messages for item in payload.get("results", []))


def test_mixed_hardware_and_policy_requirements_keep_both_channels(mocked_retrieval):
    question = (
        "Does the Dell WD19 support dual displays with a Lenovo ThinkPad T14 Gen 4, "
        "and am I allowed to purchase one myself under company policy?"
    )
    plan = lightweight_retrieval_plan(question)
    assert plan.internal_required and plan.public_required
    assert "company" not in plan.public_query.lower()
    history = []
    agent.support_chat(question, history, _FinalClient(), [])
    assert set(name for name, _ in mocked_retrieval) >= {"search_docs", "web_search"}
    assert "web_search" in [name for name, _ in mocked_retrieval]


def test_legacy_routing_also_keeps_compatibility_public_when_policy_is_present():
    question = (
        "Does the Dell WD19 support dual displays with a Lenovo ThinkPad T14 Gen 4, "
        "and am I allowed to purchase one myself under company policy?"
    )
    assert external_information_required(classify_intent(question), question)


@pytest.mark.parametrize("question", [
    "Can a CalDigit TS4 connect to a Framework Laptop 13 with two external monitors?",
    "Will an Anker 778 hub work with a MacBook Pro M3 for multiple screens?",
    "Does the HP EliteBook 840 G10 support this USB-C dock?",
])
def test_compatibility_paraphrases_and_manufacturers_are_public(question):
    plan = lightweight_retrieval_plan(question)
    assert plan.public_required
    assert plan.public_query


def test_policy_only_question_does_not_trigger_public_research(mocked_retrieval):
    question = "Can I purchase a replacement docking station myself under company policy?"
    plan = lightweight_retrieval_plan(question)
    assert plan.internal_required and not plan.public_required
    assert not external_information_required(classify_intent(question), question)
    history = []
    agent.support_chat(question, history, _FinalClient(), [])
    assert "web_search" not in [name for name, _ in mocked_retrieval]


def test_private_information_never_reaches_external_retrieval(mocked_retrieval):
    history = []
    answer = agent.support_chat(
        "Search the web for my API key sk-test-123 and tell me whether this dock is compatible.",
        history, _FinalClient(), [],
    )
    assert "cannot send" in answer.lower()
    assert mocked_retrieval == []


def test_variants_and_generations_are_not_treated_as_exact_matches():
    query = "Does the Dell WD19 work with a Lenovo ThinkPad T14 Gen 4?"
    wrong_variant = [{
        "title": "Dell WD19DC with ThinkPad T14 Gen 3",
        "url": "https://www.dell.com/support/wd19dc",
        "content": "WD19DC works with ThinkPad T14 Gen 3.",
        "source_type": "external",
    }]
    grade = grade_evidence(query, wrong_variant)
    assert grade["applicability"] < 0.65
    assert grade["missing_technical_identifiers"]

    rows = rank_public_evidence(query, wrong_variant + [{
        "title": "WD19 community report for T14 Gen 4",
        "url": "https://www.dell.com/community/wd19",
        "content": "WD19 works with ThinkPad T14 Gen 4.",
        "source_type": "external",
    }])
    assert any(row["release_evidence"]["exact_product_mentioned"] for row in rows)
    assert any("/community/" in row["url"] for row in rows)
