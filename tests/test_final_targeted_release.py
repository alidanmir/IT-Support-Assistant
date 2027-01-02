"""Focused offline coverage for the final targeted release repairs."""

from src.agent import _offline_support
from src.citations import deduplicate_sources
from src.intent import classify_intent
from src.routing import external_information_required, requires_corrective_rag


def test_localized_publisher_documents_dedupe_by_stable_id_and_prefer_english():
    english = "https://support.lenovo.com/us/en/products/t14/parts/DS569022"
    french = "https://support.lenovo.com/fr/fr/products/t14/parts/DS569022"
    spanish = "https://support.lenovo.com/es/es/products/t14/parts/DS569022"
    rows = deduplicate_sources([{"url": french}, {"url": spanish}, {"url": english}])

    assert len(rows) == 1
    assert rows[0]["url"] == english
    assert set(rows[0]["alternate_urls"]) == {french, spanish}


def test_distinct_publisher_document_revisions_remain_distinct():
    rows = deduplicate_sources([
        {"url": "https://support.lenovo.com/us/en/products/t14/parts/DS569022?revision=1"},
        {"url": "https://support.lenovo.com/us/en/products/t14/parts/DS569022?revision=2"},
        {"url": "https://support.lenovo.com/us/en/products/t14/parts/DS569023"},
    ])

    assert len(rows) == 3


def test_authorization_only_firmware_question_stays_internal():
    question = "May I install a Dell WD19 firmware update on my company laptop?"
    intent = classify_intent(question)

    assert not external_information_required(intent, question)
    assert not requires_corrective_rag(question)
    assert all(item.source_scope != "public" for item in intent.requirements)


def test_current_vendor_request_and_mixed_request_still_require_public_evidence():
    public = "What is the latest Dell WD19 firmware version?"
    mixed = "What does Lenovo recommend for T14 Gen 5 BIOS, and do I need IT approval?"
    compatibility = "Can CalDigit TS4 support two 4K monitors on Framework Laptop 13?"

    assert external_information_required(classify_intent(public), public)
    assert external_information_required(classify_intent(mixed), mixed)
    assert external_information_required(classify_intent(compatibility), compatibility)
    assert requires_corrective_rag(compatibility)


def test_compatibility_fallback_has_one_uncertainty_statement_and_keeps_policy_excerpt():
    question = "Can CalDigit TS4 support two 4K monitors on Framework Laptop 13, and do I need IT approval for company equipment?"
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": question},
        {"role": "tool", "content": '{"results": [{"policy_id": "IT-001", "page_number": 2, "text": "Employees should obtain IT approval before changing company equipment for work."}]}'},
    ]
    response = _offline_support(
        question, [], None, [], messages=messages,
        state={
            "prefetched": True,
            "web_used": True,
            "external_unavailable": False,
            "public_results": [{"evidence_class": "community_anecdotal", "url": "https://example.com/community/1"}],
            "public_grade": {"authority": 0.25, "applicability": 0.35},
        },
        fallback_reason="compatibility_not_established",
    )

    assert response.count("does not establish exact compatibility") == 1
    assert "I found public material" not in response
    assert "IT-001, page 2" in response
