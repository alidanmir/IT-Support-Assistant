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


def test_response_validation_catches_policy_contradiction_and_irrelevant_warning():
    evidence = [{"policy_id": "IT-001", "text": "Do not install unauthorized firmware without IT approval."}]
    contradiction = validate_response(
        "What is the latest WD19 firmware, and does company policy permit installation?",
        "Install the latest WD19 firmware now.", evidence,
    )
    assert contradiction["material_failure"]
    assert any(item["code"] == "policy_contradiction" for item in contradiction["findings"])

    irrelevant = validate_response(
        "Does a Dell WD19 support two independent displays on a MacBook Air M2?",
        "The monitors are compatible. Company policy prohibits unauthorized firmware.", evidence,
    )
    assert any(item["code"] == "irrelevant_policy_warning" for item in irrelevant["findings"])
