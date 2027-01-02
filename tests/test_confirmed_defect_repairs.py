"""Regression coverage for grounded fallback semantics and source identity."""

import json
from types import SimpleNamespace

import src.agent as agent
from src.citations import validate_sources
from src.observability import RequestTrace
from src.routing import grade_evidence
from src.web import rank_public_evidence

QUESTION = "Does the Dell WD19 support dual displays with a Lenovo ThinkPad T14 Gen 4?"


class _NoToolClient:
    def __init__(self, content=None, error=None):
        self.content = content
        self.error = error
        self.calls = 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        del kwargs
        self.calls += 1
        if self.error:
            raise self.error

        content = self.content or "I could not answer without evidence."

        class Message:
            tool_calls = []

            def __init__(self, text):
                self.content = text

            def model_dump(self, exclude_none=True):
                del exclude_none
                return {"role": "assistant", "content": self.content}

        return SimpleNamespace(
            choices=[SimpleNamespace(message=Message(content))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=8, total_tokens=18),
        )


def _weak_public_state(question):
    evidence = [{
        "title": "WD19 community report",
        "url": "https://www.dell.com/community/en/conversations/docks/647f1234567890abcdef123456",
        "content": "A community report about WD19TBD and ThinkPad T14 Gen 3.",
        "source_type": "external",
    }]
    return {
        "public_results": evidence,
        "public_grade": grade_evidence(question, evidence),
        "web_used": True,
        "external_unavailable": False,
    }


def test_successful_generation_followed_by_grounding_rejection_is_not_provider_failure(monkeypatch):
    def fake_prefetch(question, messages, client, policies, budget, trace, owner, state, **kwargs):
        del messages, client, policies, budget, trace, owner, kwargs
        state.update(_weak_public_state(question))

    monkeypatch.setattr(agent, "_maybe_append_web_fallback", fake_prefetch)
    trace = RequestTrace()
    client = _NoToolClient("The Dell WD19 supports dual displays with the ThinkPad T14 Gen 4.")
    response = agent.support_chat(
        QUESTION,
        [],
        client,
        [],
        trace=trace,
    )

    assert "does not establish exact compatibility" in response
    assert "AI response generation is temporarily unavailable" not in response
    assert client.calls == 1
    record = trace.finish("web")
    fallback = next(span for span in record["spans"] if span["name"] == "validation_fallback")
    assert fallback["metadata"]["failing_stage"] == "response_validation"
    assert fallback["metadata"]["fallback_reason"] == "compatibility_not_established"
    assert fallback["metadata"]["request_id"] == trace.request_id


def test_genuine_openai_failure_retains_provider_failure_fallback_and_diagnostic():
    trace = RequestTrace()
    client = _NoToolClient(error=RuntimeError("simulated provider transport failure"))
    response = agent.support_chat(
        "How do I reset my password?",
        [],
        client,
        [],
        trace=trace,
    )

    assert "AI response generation is temporarily unavailable" in response
    assert client.calls == 1
    record = trace.finish("internal")
    fallback = next(span for span in record["spans"] if span["name"] == "generation_fallback")
    assert fallback["metadata"]["failing_stage"] == "response_generation"
    assert fallback["metadata"]["fallback_reason"] == "openai_generation_exception"
    assert fallback["metadata"]["request_id"] == trace.request_id


def test_mixed_internal_public_evidence_does_not_turn_policy_into_compatibility_proof():
    evidence = [
        {"policy_id": "IT-001", "page_number": 2,
         "text": "Unauthorized firmware changes require IT approval."},
        {"title": "WD19 community report",
         "url": "https://www.dell.com/community/en/conversations/docks/647f1234567890abcdef123456",
         "content": "A report about WD19TBD and ThinkPad T14 Gen 3.",
         "source_type": "external"},
    ]
    result = agent.validate_response(
        QUESTION,
        "The WD19 supports dual displays with the T14 Gen 4.",
        evidence,
    )
    assert result["material_failure"]
    assert any(item["code"] == "compatibility_not_established" for item in result["findings"])


def test_equivalent_localized_discussions_are_one_source_with_alternates():
    english = "https://www.dell.com/community/en/conversations/docks/647f1234567890abcdef123456"
    portuguese = "https://www.dell.com/community/pt/conversations/docks/647f1234567890abcdef123456"
    spanish = "https://www.dell.com/community/es/conversations/docks/647f1234567890abcdef123456"
    rows = rank_public_evidence(QUESTION, [
        {"title": "Dell discussion", "url": english, "content": "WD19 report."},
        {"title": "Dell discussion", "url": portuguese, "content": "WD19 report."},
        {"title": "Dell discussion", "url": spanish, "content": "WD19 report."},
    ])

    assert len(rows) == 1
    assert rows[0]["url"] == english
    assert set(rows[0]["alternate_urls"]) == {portuguese, spanish}
    validated = validate_sources(rows + [{"url": portuguese}], rows)
    assert len(validated) == 1
    assert validated[0]["url"] == english


def test_distinct_discussion_identifiers_remain_distinct():
    rows = rank_public_evidence(QUESTION, [
        {"title": "Dell discussion", "url": "https://www.dell.com/community/en/conversations/docks/647f1234567890abcdef123456", "content": "WD19 report."},
        {"title": "Dell discussion", "url": "https://www.dell.com/community/en/conversations/docks/647f1234567890abcdef654321", "content": "WD19 report."},
    ])
    assert len(rows) == 2


def test_privacy_screening_still_blocks_external_transmission(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "execute_tool", lambda *args, **kwargs: calls.append(args) or {})
    response = agent.support_chat(
        "Search the web for my password reset verification code 123456.", [], None, [],
    )
    assert "cannot send" in response.lower()
    assert "123456" not in response
    assert calls == []


def test_ticket_authorization_still_requires_explicit_confirmation():
    result = agent.execute_tool(
        "create_dock_ticket",
        {"laptop_model": "Dell", "docking_station_model": "WD19",
         "issue_description": "monitor blank", "troubleshooting_steps": "restarted",
         "user_confirmed": True},
        None, [], owner_session_id="session-a", confirmation_text=None,
        confirmation_history=[],
    )
    assert "confirmation" in result["error"].lower()


def test_keyboard_validation_fallback_does_not_emit_docking_guidance():
    question = "What basic local checks can I try for a wireless keyboard whose receiver reconnects?"
    messages = [
        {"role": "system", "content": agent.SYSTEM_PROMPT},
        {"role": "user", "content": question},
        {"role": "tool", "content": json.dumps({"results": [{
            "policy_id": "IT-001", "page_number": 2,
            "text": "Employees should report unresolved docking-station issues through the internal IT support portal.",
        }]})},
    ]
    response = agent._offline_support(
        question, [], None, [], messages=messages,
        state={"prefetched": True, "web_used": False, "external_unavailable": False},
        fallback_reason="response_validation_failed",
    )
    assert "docking-station" not in response.lower()
    assert "supporting internal excerpt" in response.lower()
