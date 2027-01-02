import json
from types import SimpleNamespace

import pytest

from src.agent import _has_explicit_confirmation, _offline_support, support_chat
from src.intent import classify_intent
from src.retrieval_planner import lightweight_retrieval_plan
from src.routing import external_information_required, requires_corrective_rag
from src.tickets import extract_ticket_details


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


def test_mixed_planner_keeps_independent_public_requirement_for_other_manufacturer():
    plan = lightweight_retrieval_plan(
        "The vendor recommends a BIOS update for an HP EliteBook 840 G10. "
        "Does our company policy let me install it myself?"
    )
    assert plan.internal_required
    assert plan.public_required
    assert "HP EliteBook" in plan.public_query


@pytest.mark.parametrize("question", [
    "What does Dell officially recommend before using a Dell WD19 docking station?",
    "What does Dell recommend before using a Dell WD19 docking station?",
    "What does the vendor recommend for a Dell WD19 dock?",
])
def test_vendor_recommendation_variations_require_public_research(question):
    plan = lightweight_retrieval_plan(question)
    assert plan.public_required
    assert plan.public_query
    assert "company" not in plan.public_query.lower()


def test_policy_recommendation_remains_internal_only():
    plan = lightweight_retrieval_plan(
        "What does company policy recommend before replacing a docking station?"
    )
    assert plan.internal_required
    assert not plan.public_required


def test_public_failure_fallback_does_not_attribute_internal_guidance_to_dell():
    question = "What does Dell officially recommend before using a Dell WD19 docking station?"
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": question},
        {"role": "tool", "content": json.dumps({"results": [{
            "policy_id": "IT-001", "page_number": 2,
            "text": "Check the docking station power connection and monitor cables.",
            "source_type": "internal_policy",
        }]})},
    ]
    answer = _offline_support(
        question, [], None, [], messages=messages,
        state={"external_unavailable": True, "public_required": True,
               "public_retrieval_status": "attempted_unsuccessful", "prefetched": True},
    )
    assert "internal documentation supports" in answer
    assert "Dell recommends" not in answer
    assert "manufacturer" not in answer.lower()


def test_policy_guard_distinguishes_unauthorized_from_all_firmware():
    from src import agent

    answer = agent._apply_retrieved_policy_guard(
        "Can I install this BIOS update?",
        "Company policy does not permit employees to install BIOS updates.",
        {"prefetched": True, "local_results": [{
            "policy_id": "IT-001", "page_number": 2,
            "text": "Do not open hardware, install unauthorized firmware or bypass security controls.",
        }]},
    )
    assert "unauthorized firmware" in answer.lower()
    assert "does not state that every firmware installation is prohibited" in answer.lower()


def test_confirmed_ticket_is_server_executed_without_model_tool_choice(monkeypatch):
    import src.agent as agent

    calls = []

    def fake_call(name, arguments, fallback, authorization_context=None):
        del fallback
        calls.append((name, arguments, authorization_context))
        return {"ticket_id": "DEMO-9001", "status": "open", "_execution": {"mode": "mcp", "status": "completed"}}

    class NoChatClient:
        chat = None

    monkeypatch.setenv("IT_SUPPORT_ROUTING_MODE", "planner")
    monkeypatch.setattr(agent, "call_tool_sync", fake_call)
    history = [
        {"role": "user", "content": "My Latitude 7450 has a WD19 dock with a black external display. I reseated the USB-C cable, checked the monitor input, and restarted the laptop."},
        {"role": "assistant", "content": "I have the laptop model, dock model, issue, and checks attempted. Please explicitly confirm if you want me to create the local demo ticket."},
    ]
    answer = agent.support_chat(
        "Yes—please create the support ticket now.", history, NoChatClient(), [], owner_session_id="session-targeted",
    )
    assert "DEMO-9001" in answer
    assert [call[0] for call in calls] == ["create_dock_ticket"]
    assert calls[0][2]["owner_session_id"] == "session-targeted"
    assert not any(message.get("role") == "tool" and "get_ticket" in message.get("content", "") for message in history)


def test_exact_uat_ticket_confirmation_extracts_user_fields_and_creates_once(monkeypatch):
    import src.agent as agent

    calls = []

    def fake_call(name, arguments, fallback, authorization_context=None):
        del fallback
        calls.append((name, arguments, authorization_context))
        return {"ticket_id": "DEMO-9010", "status": "open", "_execution": {"mode": "mcp", "status": "completed"}}

    monkeypatch.setenv("IT_SUPPORT_ROUTING_MODE", "planner")
    monkeypatch.setattr(agent, "call_tool_sync", fake_call)
    history = [
        {"role": "user", "content": "I need to create a support ticket for my Dell WD19 docking station that is no longer detecting my external monitor."},
        {"role": "assistant", "content": "Please provide the laptop model, docking station model, issue description, and troubleshooting steps."},
        {"role": "user", "content": "This is a UAT test ticket. Name: UAT Test User. Laptop model: UAT Test Laptop. Troubleshooting already tried: checked docking station power, reseated the USB-C cable, confirmed monitor input and cables, restarted the laptop, and tested a known working approved cable/monitor. The Dell WD19 still does not detect the external monitor."},
        {"role": "assistant", "content": "I have all four required details. Please explicitly confirm if you want me to create this UAT test ticket."},
    ]
    question = "Yes, I confirm. Please proceed with creating this support ticket as a UAT test ticket with the details summarized above."
    assert _has_explicit_confirmation(question, history)
    assert extract_ticket_details(history)["issue_description"] == "no longer detecting my external monitor"

    answer = support_chat(question, history, object(), [], owner_session_id="uat-session-v101")
    assert "DEMO-9010" in answer
    assert [call[0] for call in calls] == ["create_dock_ticket"]
    assert calls[0][1]["issue_description"] == "no longer detecting my external monitor"
    assert calls[0][2]["owner_session_id"] == "uat-session-v101"


@pytest.mark.parametrize("confirmation", [
    "Yes, I confirm. Please proceed with creating this support ticket as a UAT test ticket with the details summarized above.",
    "Yes, I confirm. Go ahead with creating the support ticket using the details above.",
])
def test_natural_confirmations_require_the_immediate_confirmation_prompt(confirmation):
    history = [{
        "role": "assistant",
        "content": "All required details are present. Please explicitly confirm if you want me to create this ticket.",
    }]
    assert _has_explicit_confirmation(confirmation, history)
    assert not _has_explicit_confirmation(confirmation, [])


def test_confirmed_ticket_with_missing_user_field_is_not_authorized():
    import src.agent as agent

    history = [
        {"role": "user", "content": "My MacBook Pro has a black display. I restarted it."},
        {"role": "assistant", "content": "Please explicitly confirm if you want me to create the local demo ticket."},
    ]
    assert agent._confirmed_ticket_details(
        "Yes, create the ticket.", history, "session-missing-field"
    ) is None


def test_local_ticket_confirmation_is_explicit_and_immediate():
    from src import agent

    history = [{"role": "assistant", "content": "Please explicitly confirm ticket creation."}]
    assert agent._has_explicit_confirmation("Confirmed—open the local ticket now.", history)


def test_invalid_confirmation_boundary_does_not_allow_ticket_lookup_or_search(monkeypatch):
    import src.agent as agent

    calls = []
    monkeypatch.setenv("IT_SUPPORT_ROUTING_MODE", "planner")
    monkeypatch.setattr(agent, "execute_tool", lambda *args, **kwargs: calls.append(args[0]) or {"results": []})
    history = [
        {"role": "user", "content": "Laptop model: Framework Laptop 13, Docking station model: CalDigit TS4, Issue: second monitor is not detected, Troubleshooting steps: restarted and reconnected the display cable."},
        {"role": "assistant", "content": "All required details are present. Please explicitly confirm if you want me to create the local demo ticket."},
    ]
    answer = agent.support_chat(
        "If the details look right, go ahead and open it.", history, object(), [], owner_session_id="session-conditional",
    )
    assert "conditional" in answer.lower()
    assert calls == []


def test_ticket_extractor_supports_labelled_different_manufacturer_and_device():
    history = [{
        "role": "user",
        "content": (
            "Laptop model: HP EliteBook 840 G10, Docking station model: CalDigit TS4, "
            "Issue: external monitor flickers, Troubleshooting steps: restarted and reseated the cable."
        ),
    }]
    assert extract_ticket_details(history) == {
        "laptop_model": "HP EliteBook 840 G10",
        "docking_station_model": "CalDigit TS4",
        "issue_description": "external monitor flickers",
        "troubleshooting_steps": "restarted and reseated the cable",
    }
