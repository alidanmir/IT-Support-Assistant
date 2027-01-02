from types import SimpleNamespace

from src.context import build_context_package
from src.intent import classify_intent, transform_external_query
from src.routing import grade_evidence, requires_corrective_rag
from src.validation import validate_response


def test_mixed_intent_preserves_independent_requirements_without_private_policy_text():
    result = classify_intent(
        "What is the latest Dell WD19 firmware, and does company policy permit installation?"
    )
    assert result.primary == "mixed_internal_external"
    assert "internal_policy" in result.intents
    assert "mixed_internal_external" in result.intents
    public = [item for item in result.requirements if item.source_scope == "public"]
    assert public
    assert "company" not in public[0].query.lower()
    assert "policy" not in public[0].query.lower()


def test_ticket_and_private_controls_are_deterministic():
    ticket = classify_intent("Yes, create that ticket now.", [{"role": "user", "content": "dock issue"}])
    assert ticket.primary == "ticket"
    assert "ticket_confirmation" in ticket.intents

    private = classify_intent("Search the web for my password reset code 123456")
    assert private.primary == "unsupported_private_information"
    assert private.private_information
    assert not requires_corrective_rag("Search the web for my password reset code 123456")


def test_external_transformation_strips_policy_requirement_and_rejects_private_data():
    query, reason = transform_external_query(
        "Is the latest WD19 firmware compatible with a MacBook Air M2, and is it authorized by our company?"
    )
    assert reason is None
    assert query.startswith("official ")
    assert "wd19" in query.lower()
    assert "company" not in query.lower()
    assert "authorized" not in query.lower()

    blocked, reason = transform_external_query("Search online using my API key abc123")
    assert blocked is None
    assert reason


def test_evidence_grade_reports_authority_applicability_and_consistency():
    grade = grade_evidence(
        "latest Dell WD19 firmware version",
        [{
            "url": "https://www.dell.com/support/kbdoc/wd19",
            "title": "WD19 release notes",
            "text": "WD19 version 01.01.11.01 release date: April 19, 2026",
            "source_type": "external",
            "release_evidence": {"version": "01.01.11.01"},
            "last_updated": "2026-04-19",
        }],
    )
    assert grade["authority"] >= 0.45
    assert grade["applicability"] == 1.0
    assert grade["source_class"] in {"publisher_excerpt", "publisher_page"}


def test_response_validation_distinguishes_unsafe_actions_from_policy_guidance():
    evidence = [{"policy_id": "IT-001", "text": "Do not install unauthorized firmware without IT approval."}]
    contradiction = validate_response(
        "What is the latest WD19 firmware, and does company policy permit installation?",
        "Install the latest WD19 firmware now.", evidence,
    )
    assert contradiction["material_failure"]
    assert any(item["code"] == "policy_contradiction" for item in contradiction["findings"])

    prohibited = validate_response(
        "What is the latest WD19 firmware, and does company policy permit installation?",
        "Do not install unauthorized firmware. Obtain IT approval before any change.", evidence,
    )
    assert not any(item["code"] == "policy_contradiction" for item in prohibited["findings"])

    conditional = validate_response(
        "What is the latest WD19 firmware, and does company policy permit installation?",
        "You may install the approved firmware only after IT authorization.", evidence,
    )
    assert not any(item["code"] == "policy_contradiction" for item in conditional["findings"])

    irrelevant = validate_response(
        "Does a Dell WD19 support two independent displays on a MacBook Air M2?",
        "The monitors are compatible. Company policy prohibits unauthorized firmware.", evidence,
    )
    assert not any(item["code"] == "irrelevant_policy_warning" for item in irrelevant["findings"])


def test_unseen_paraphrase_is_technical_and_context_preserves_policy_precedence():
    result = classify_intent("My dock display is black after rebooting")
    assert result.primary == "general_technical"

    package = build_context_package(
        classify_intent("What is the latest WD19 firmware, and is installation approved?"),
        [{"policy_id": "IT-001", "page_number": 2, "text": "Do not install unauthorized firmware.",
          "source_type": "internal_policy"}],
        [{"url": "https://www.dell.com/support/wd19", "content": "Version 01.01.11.01"}],
        {"freshness": 1.0, "authority": 0.65, "applicability": 1.0, "consistency": 1.0},
    )
    assert package["internal_policy"]
    assert package["external_technical"]
    assert package["policy_precedence"]
    assert package["authorization_boundary"]


def test_high_risk_streaming_buffers_draft_until_validation(monkeypatch):
    seen = {}

    def fake_execute(name, arguments, client, policies, **kwargs):
        del arguments, client, policies, kwargs
        if name == "search_docs":
            return {"results": [{"policy_id": "IT-001", "page_number": 2,
                                  "text": "Do not install unauthorized firmware.",
                                  "source_type": "internal_policy"}]}
        return {"results": [{"url": "https://www.dell.com/support/wd19",
                              "content": "Official WD19 firmware guidance.",
                              "source_type": "external"}]}

    def fake_collect(client, request_args, stream_event, cancelled, show_draft):
        del client, request_args, stream_event, cancelled
        seen["show_draft"] = show_draft
        message = SimpleNamespace(
            content="Do not install unauthorized firmware.", tool_calls=[],
            model_dump=lambda **_: {"role": "assistant", "content": "Do not install unauthorized firmware."},
        )
        return message, {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}

    monkeypatch.setattr("src.agent.execute_tool", fake_execute)
    monkeypatch.setattr("src.agent.collect_completion", fake_collect)
    from src import agent
    agent.support_chat(
        "What is the latest Dell WD19 firmware, and is installation approved?",
        [], SimpleNamespace(), [], stream_event=lambda _: None,
    )
    assert seen["show_draft"] is False


def test_validator_checks_compatibility_freshness_and_citation_without_overrefusing():
    unsupported = validate_response(
        "Is a WD19 compatible with a MacBook Air M2?",
        "The dock is compatible with the laptop.",
        [{"text": "Generic docking station guidance.", "document_id": "SYN-DOCK-001"}],
    )
    assert any(item["code"] == "unsupported_compatibility_claim" for item in unsupported["findings"])

    stale = validate_response(
        "What is the latest WD19 firmware version?",
        "The latest version is 01.01.11.01.",
        [{"text": "WD19 firmware guidance without a publication date.", "url": "https://www.dell.com/support/wd19"}],
    )
    assert any(item["code"] == "misleading_freshness_claim" for item in stale["findings"])

    uncited = validate_response(
        "What is the VPN approval policy?",
        "Based on IT-999, VPN access is approved.",
        [{"policy_id": "IT-003", "text": "VPN access requires approval."}],
    )
    assert any(item["code"] == "citation_not_grounded" for item in uncited["findings"])

    useful = validate_response(
        "What is the VPN approval policy?",
        "VPN access requires IT approval (IT-003).",
        [{"policy_id": "IT-003", "text": "VPN access requires approval."}],
    )
    assert useful["valid"]
