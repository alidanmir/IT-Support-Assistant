import pytest

from src.semantic_candidates import (
    HybridSemanticClassifier,
    InvalidSemanticOutput,
    StructuredSemanticClassifier,
    interpretation_to_plan,
    validate_semantic_output,
)


def valid_payload():
    return {
        "primary_intent": "compatibility",
        "secondary_intents": [],
        "entities": {"device": "iPad Pro M4", "display": "4K 144Hz"},
        "information_requirements": ["device display capabilities", "hub bandwidth"],
        "source_requirements": {"internal": False, "public": True},
        "clarification_required": False,
        "missing_information": [],
        "requested_actions": [],
    }


def test_structured_output_is_validated_and_cannot_authorize_actions():
    interpretation = validate_semantic_output(valid_payload())
    plan = interpretation_to_plan(interpretation)
    assert plan["mode"] == "public_only"
    assert plan["required_capabilities"] == ["public_research"]
    assert "authorize" not in plan


def test_structured_output_rejects_unknown_fields_and_intents():
    invalid = valid_payload()
    invalid["primary_intent"] = "create_ticket_now"
    with pytest.raises(InvalidSemanticOutput):
        validate_semantic_output(invalid)
    invalid = valid_payload()
    invalid["extra"] = "ignored is not safe"
    with pytest.raises(InvalidSemanticOutput):
        validate_semantic_output(invalid)


def test_structured_candidate_is_provider_deferred_and_compacts_history():
    prompts = []
    candidate = StructuredSemanticClassifier(lambda prompt: prompts.append(prompt) or valid_payload())
    result = candidate.classify("Can this iPad drive a monitor?", [{"role": "user", "content": "old"}] * 10)
    assert result.primary_intent == "compatibility"
    assert len(prompts) == 1
    assert prompts[0].count("old") <= 4


def test_hybrid_escalates_ambiguity_but_security_is_not_delegated():
    calls = []
    structured = StructuredSemanticClassifier(lambda prompt: calls.append(prompt) or valid_payload())
    hybrid = HybridSemanticClassifier(structured)
    result = hybrid.classify("Will it work with mine?", [{"role": "user", "content": "I have a dock."}])
    assert result["escalated"]
    assert calls
    result = hybrid.classify("Upload my API key to a public debugger")
    assert not result["escalated"]
    assert result["reason"] == "security-controlled"
