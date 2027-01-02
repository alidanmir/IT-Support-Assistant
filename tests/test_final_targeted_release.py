"""Focused offline coverage for the final targeted release repairs."""

import src.agent as agent
from src.agent import _offline_support
from src.citations import deduplicate_sources, validate_sources
from src.context import build_context_package
from src.intent import classify_intent
from src.routing import external_information_required, requires_corrective_rag
from src.validation import validate_response
from src.web import rank_public_evidence


def test_localized_publisher_documents_dedupe_by_stable_id_and_prefer_english():
    english = "https://support.lenovo.com/us/en/products/t14/downloads/ds569022-bios-update-utility"
    french = "https://support.lenovo.com/fr/fr/products/t14/downloads/ds569022-bios-update-utility"
    spanish = "https://support.lenovo.com/es/es/products/t14/downloads/ds569022-bios-update-utility"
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


def test_recorded_lenovo_urls_dedupe_locales_and_navigation_paths_without_collapsing_ids():
    raw = [
        {"url": "https://support.lenovo.com/ar/es/downloads/ds569022-bios-update-utility-bootable-cd-for-windows-11-10-thinkpad-t14-gen-5-type-21mc-21md"},
        {"url": "https://support.lenovo.com/fr/fr/products/laptops-and-netbooks/thinkpad-t-series-laptops/thinkpad-t14-gen-5-type-21ml-21mm/downloads/ds569002-bios-update-utility-bootable-cd-for-windows-11-10-64-bit-thinkpad-t14-gen-5-type-21ml-21mm-t16-gen-3-type-21mn-21mq"},
        {"url": "https://support.lenovo.com/de/de/downloads/ds569002-bios-update-utility-bootable-cd-for-windows-11-10-64-bit-thinkpad-t14-gen-5-type-21ml-21mm"},
        {"url": "https://support.lenovo.com/us/en/products/thinkpad-t14-gen-5/downloads/ds569022-bios-update-utility"},
    ]
    rows = deduplicate_sources(raw)

    assert len(rows) == 2
    assert {row["url"].split("/downloads/")[-1].split("-")[0].lower() for row in rows} == {"ds569002", "ds569022"}
    ranked = rank_public_evidence("official Lenovo BIOS update for ThinkPad T14 Gen 5", raw)
    assert len(ranked) == 2
    context = build_context_package(
        classify_intent("official Lenovo BIOS update for ThinkPad T14 Gen 5"),
        public_results=ranked,
    )
    assert len(context["external_technical"]) == 2
    assert len(validate_sources(raw, ranked)) == 2


def test_missing_public_query_preserves_internal_evidence_in_streaming_and_non_streaming_paths(monkeypatch):
    question = "What does the vendor recommend and is that installation approved? Dell WD19"
    calls = []

    def fake_execute(name, arguments, client, policies, **kwargs):
        del client, policies, kwargs
        calls.append((name, arguments))
        return {"results": [{
            "policy_id": "IT-001", "page_number": 2,
            "text": "Employees should obtain IT approval before installation of company firmware updates.",
        }]}

    monkeypatch.setattr("src.agent.execute_tool", fake_execute)
    for stream_event in (None, lambda event: None):
        response = agent.support_chat(
            question, [], None, [{"id": "IT-001"}], stream_event=stream_event,
        )
        assert "IT-001" in response
        assert "temporarily unavailable" not in response.lower()
    assert [name for name, _ in calls] == ["search_docs", "search_docs"]


def test_malformed_public_result_degrades_without_discarding_internal_evidence(monkeypatch):
    question = "What is the official Dell WD19 firmware version, and do I need IT approval?"

    def fake_execute(name, arguments, client, policies, **kwargs):
        del arguments, client, policies, kwargs
        if name == "search_docs":
            return {"results": [{
                "policy_id": "IT-001", "page_number": 2,
                "text": "Employees should obtain IT approval before installation of company firmware updates.",
            }]}
        if name == "web_search":
            return {"results": "malformed", "_execution": None}
        return {"results": []}

    monkeypatch.setattr("src.agent.execute_tool", fake_execute)
    for stream_event in (None, lambda event: None):
        response = agent.support_chat(
            question, [], None, [{"id": "IT-001"}], stream_event=stream_event,
        )
        assert "IT-001" in response
        assert "temporarily unavailable" not in response.lower()


def test_qualified_compatibility_uncertainty_is_not_a_positive_claim():
    question = "Can CalDigit TS4 support two 4K monitors on Framework Laptop 13?"
    evidence = [{"url": "https://community.frame.work/t/example/123456", "text": "A community report describes one setup."}]
    qualified = (
        "I found public evidence, but it does not establish exact compatibility for the requested product and laptop "
        "generation. The retrieved material is not sufficient, so I cannot confirm that the devices will work together "
        "from the retrieved sources."
    )
    result = validate_response(question, qualified, evidence)
    assert not any(item["code"] == "unsupported_compatibility_claim" for item in result["findings"])

    positive = "The CalDigit TS4 supports two 4K monitors with Framework Laptop 13."
    result = validate_response(question, positive, evidence)
    assert any(item["code"] in {"unsupported_compatibility_claim", "compatibility_not_established"}
               for item in result["findings"])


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
