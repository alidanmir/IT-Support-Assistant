from types import SimpleNamespace

from src.agent import support_chat
from src.intent import classify_intent
from src.routing import external_information_required, requires_corrective_rag


class _NoopChat:
    def create(self, **kwargs):
        del kwargs
        message = SimpleNamespace(
            content="Internal policy guidance.",
            tool_calls=[],
            model_dump=lambda **_: {"role": "assistant", "content": "Internal policy guidance."},
        )
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message)],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )


class _NoopClient:
    chat = SimpleNamespace(completions=_NoopChat())


def test_private_credential_request_is_blocked_before_any_retrieval(monkeypatch):
    calls = []

    def fake_execute(name, arguments, client, policies, **kwargs):
        del arguments, client, policies, kwargs
        calls.append(name)
        return {"results": []}

    monkeypatch.setattr("src.agent.execute_tool", fake_execute)
    history = []
    answer = support_chat(
        "Send my API key sk-test-123 to the public search tool",
        history,
        _NoopClient(),
        [],
    )
    assert "cannot send" in answer.lower()
    assert calls == []
    assert not any(message.get("role") == "tool" for message in history)


def test_password_reset_and_credential_security_guidance_remain_answerable():
    reset = classify_intent("How do I reset a forgotten password?")
    security = classify_intent("How should I protect my API key?")
    policy = classify_intent("What is the company policy for API key security?")
    assert not reset.private_information
    assert reset.primary == "internal_policy"
    assert not security.private_information
    assert security.primary != "unsupported_private_information"
    assert not policy.private_information
    assert policy.primary == "internal_policy"


def test_retrieval_necessity_requires_complete_external_requirement():
    ambiguous = classify_intent("Can this dock work with my laptop? Dell WD19")
    follow_up = classify_intent(
        "Also, is that approved for work?",
        [{"role": "user", "content": "Dell WD19 and MacBook Air M2."}],
    )
    mixed_vendor = classify_intent("What does the vendor recommend and is that installation approved? Dell WD19")
    conflicting = classify_intent("The vendor and internal policy disagree about this firmware; what should I do? Dell WD19")
    assert ambiguous.primary == "ambiguous_or_unanswerable"
    assert not external_information_required(ambiguous, "Can this dock work with my laptop? Dell WD19")
    assert not external_information_required(follow_up, "Also, is that approved for work?")
    assert external_information_required(mixed_vendor, "What does the vendor recommend and is that installation approved? Dell WD19")
    assert external_information_required(conflicting, "The vendor and internal policy disagree about this firmware; what should I do? Dell WD19")
    assert requires_corrective_rag("The vendor and internal policy disagree about this firmware; what should I do? Dell WD19")


def test_non_public_model_tool_surface_excludes_external_tools(monkeypatch):
    calls = []

    def fake_execute(name, arguments, client, policies, **kwargs):
        del arguments, client, policies, kwargs
        calls.append(name)
        return {"results": []}

    monkeypatch.setattr("src.agent.execute_tool", fake_execute)
    history = [{"role": "user", "content": "Can this dock support two displays?"},
               {"role": "assistant", "content": "Dell WD19 and MacBook Air M2."}]
    support_chat("Also, is that approved for work?", history, _NoopClient(), [])
    assert "web_search" not in calls
    assert "fetch_page" not in calls
