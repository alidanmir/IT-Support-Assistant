from src.evaluation import evaluate_answer


def test_synthetic_source_ids_count_as_valid_citations():
    result = evaluate_answer(
        "My dock monitor is black.",
        "Follow the documented steps. Sources: SYN-DOCK-001",
        ["SYN-DOCK-001 troubleshooting steps"],
        {"required_facts": ["SYN-DOCK-001"], "expected_route": "knowledge"},
        "knowledge",
    )
    assert result["deterministic"]["citation_valid"] is True


def test_conditional_cannot_language_is_not_abstention():
    result = evaluate_answer(
        "How do I reset my password?",
        "Use the self-service portal; if you cannot access it, contact IT.",
        ["Use the self-service portal and contact IT if inaccessible."],
        {"required_facts": ["IT-002"], "expected_route": "knowledge"},
        "knowledge",
    )
    assert result["abstention_correct"] is True
