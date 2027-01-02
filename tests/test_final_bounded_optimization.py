"""Focused evidence-quality and latency regressions for the frozen architecture."""

import time

import src.agent as agent
from src.observability import RequestTrace
from src.routing import ToolBudget, _applicability_score, grade_evidence
from src.validation import validate_response
from src.web import rank_public_evidence

QUESTION = "Does the Dell WD19 support dual displays with a Lenovo ThinkPad T14 Gen 4?"


def test_public_ranking_labels_exact_official_related_and_anecdotal_evidence():
    rows = rank_public_evidence(QUESTION, [
        {
            "title": "WD19TBD and ThinkPad T14 Gen 3 community report",
            "url": "https://www.dell.com/community/wd19tbd",
            "content": "WD19TBD did not work with ThinkPad T14 Gen 3.",
            "source_type": "external",
        },
        {
            "title": "WD19 technical specifications",
            "url": "https://www.dell.com/support/wd19",
            "content": "WD19 technical specifications and display support.",
            "source_type": "external",
        },
    ])
    assert rows[0]["evidence_class"] == "official_model_match"
    assert rows[1]["evidence_class"] == "community_anecdotal"
    assert not rows[1]["release_evidence"]["generation_match"]


def test_unlisted_manufacturers_are_recognized_by_exact_query_hostname():
    rows = rank_public_evidence(
        "Can a CalDigit TS4 connect to a Framework Laptop 13 with two external monitors?",
        [{
            "title": "TS4 technical specifications",
            "url": "https://www.caldigit.com/ts4/",
            "content": "TS4 specifications for Framework Laptop 13 display support.",
            "source_type": "external",
        }],
    )
    assert rows[0]["evidence_class"] == "official_exact"
    assert rows[0]["release_evidence"]["publisher_domain"]


def test_applicability_can_be_established_across_separate_exact_official_pages():
    evidence = [
        {"title": "Dell WD19 specifications", "content": "WD19 dual display specifications.",
         "url": "https://www.dell.com/support/wd19", "source_type": "external"},
        {"title": "ThinkPad T14 Gen 4 specifications", "content": "ThinkPad T14 Gen 4 USB-C display support.",
         "url": "https://support.lenovo.com/t14", "source_type": "external"},
    ]
    assert _applicability_score(QUESTION, evidence) == 1.0
    grade = grade_evidence(QUESTION, evidence)
    assert not grade["missing_technical_identifiers"]


def test_weak_public_compatibility_claim_requires_explicit_uncertainty():
    evidence = [{
        "title": "WD19TBD not compatible with ThinkPad T14",
        "url": "https://www.dell.com/community/wd19tbd",
        "content": "Community report about WD19TBD and ThinkPad T14 Gen 3.",
        "source_type": "external",
    }]
    unsupported = validate_response(QUESTION, "The WD19 supports dual displays with the T14 Gen 4.", evidence)
    assert any(item["code"] == "compatibility_not_established" for item in unsupported["findings"])
    qualified = validate_response(
        QUESTION,
        "I cannot confirm exact compatibility; the community report is anecdotal and concerns a different variant.",
        evidence,
    )
    assert not any(item["code"] == "compatibility_not_established" for item in qualified["findings"])


def test_natural_drive_two_monitors_wording_requires_exact_applicability():
    evidence = [{
        "title": "CalDigit TS4 community report",
        "url": "https://community.example.test/ts4-framework",
        "content": "A community report about a TS4 and a Framework Laptop 13.",
        "source_type": "external",
    }]
    result = validate_response(
        "Can a CalDigit TS4 drive two 4K monitors from a Framework Laptop 13 running Linux?",
        "Yes, the CalDigit TS4 can drive two 4K monitors from the Framework Laptop 13.",
        evidence,
    )
    assert any(item["code"] == "compatibility_not_established" for item in result["findings"])


def test_compatibility_search_uses_bounded_secondary_search_for_community_only_results(monkeypatch):
    calls = []

    def execute(name, arguments, client, policies, **kwargs):
        del client, policies, kwargs
        calls.append((name, arguments["query"] if name == "web_search" else arguments))
        if name == "web_search" and len([item for item in calls if item[0] == "web_search"]) == 1:
            return {"results": [{
                "title": "Community WD19TBD report",
                "url": "https://www.dell.com/community/wd19tbd",
                "content": "WD19TBD and ThinkPad T14 Gen 3 report.",
                "source_type": "external",
            }]}
        if name == "web_search":
            return {"results": [{
                "title": "WD19 technical specifications",
                "url": "https://www.dell.com/support/wd19",
                "content": "WD19 technical specifications for display support.",
                "source_type": "external",
            }]}
        assert name == "fetch_page"
        return {"url": arguments["url"], "content": "WD19 official technical specifications.", "title": "WD19"}

    monkeypatch.setattr(agent, "execute_tool", execute)
    state = {"public_results": [], "web_used": False, "external_unavailable": False}
    agent._maybe_append_web_fallback(
        QUESTION, [], None, [], ToolBudget(3), RequestTrace(), None, state,
        public_query="official Dell WD19 Lenovo ThinkPad T14 Gen 4 dual display support",
    )
    assert [name for name, _ in calls] == ["web_search", "web_search", "fetch_page"]
    assert state["public_results"][0]["evidence_class"] == "official_model_match"


def test_mixed_prefetch_overlaps_independent_public_and_internal_calls(monkeypatch):
    calls = []

    def execute(name, arguments, client, policies, **kwargs):
        del client, policies, kwargs
        calls.append(name)
        time.sleep(0.12)
        if name == "search_docs":
            return {"results": [{
                "policy_id": "IT-001", "page_number": 1,
                "text": "Replacement docking stations require IT approval.",
                "source_type": "internal_policy",
            }]}
        return {"results": [{
            "title": "WD19 official specifications",
            "url": "https://www.dell.com/support/wd19",
            "content": "WD19 dual display support with ThinkPad T14 Gen 4.",
            "source_type": "external",
        }]}

    monkeypatch.setattr(agent, "execute_tool", execute)
    state = {
        "grade": None, "public_grade": None, "local_results": [], "public_results": [],
        "public_query": "official Dell WD19 Lenovo ThinkPad T14 Gen 4 dual display support",
        "private_external_blocked": False, "web_used": False, "external_unavailable": False,
    }
    started = time.perf_counter()
    agent._run_corrective_prefetch(
        QUESTION, [{"role": "system", "content": agent.SYSTEM_PROMPT}], None, [],
        ToolBudget(3), RequestTrace(), None, state, public_required=True,
    )
    elapsed = time.perf_counter() - started
    assert set(calls) == {"search_docs", "web_search"}
    assert elapsed < 0.22
    assert state["public_results"]


def test_parallel_prefetch_preserves_third_slot_for_internal_document_read(monkeypatch):
    calls = []

    def execute(name, arguments, client, policies, **kwargs):
        del arguments, client, policies, kwargs
        calls.append(name)
        if name == "search_docs":
            return {"results": [{"policy_id": "IT-001", "page_number": 1, "text": "generic policy"}]}
        if name == "read_document":
            return {"policy_id": "IT-001", "pages": [{"page_number": 2, "content": "dock approval"}]}
        return {"results": [{
            "title": "WD19 official specifications",
            "url": "https://www.dell.com/support/wd19",
            "content": "WD19 display support.",
            "source_type": "external",
        }]}

    monkeypatch.setattr(agent, "execute_tool", execute)
    state = {
        "grade": None, "public_grade": None, "local_results": [], "public_results": [],
        "public_query": QUESTION, "private_external_blocked": False, "web_used": False,
        "external_unavailable": False,
    }
    agent._run_corrective_prefetch(
        QUESTION, [], None, [{"id": "IT-001"}], ToolBudget(3), RequestTrace(), None, state,
        public_required=True,
    )
    assert set(calls) == {"web_search", "search_docs", "read_document"}
