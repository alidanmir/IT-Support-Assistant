import src.agent as agent
from src.observability import RequestTrace
from src.routing import ToolBudget, rewrite_external_query


def test_independent_public_requirement_is_not_suppressed_by_internal_evidence(monkeypatch):
    calls = []
    question = (
        "According to the internal equipment policy, is a Dell WD19 dock approved "
        "for standard laptops, and what does Dell publicly document about dual-display support for the WD19?"
    )

    def fake_execute(name, arguments, client, policies, **kwargs):
        del client, policies, kwargs
        calls.append((name, arguments))
        if name == "search_docs":
            return {
                "results": [{
                    "policy_id": "IT-001",
                    "page_number": 2,
                    "text": "Approved equipment and safe dock checks for standard laptops and monitors.",
                    "source_type": "internal_policy",
                }],
                "_execution": {"mode": "mcp", "status": "completed"},
            }
        if name == "web_search":
            return {
                "query": arguments["query"],
                "results": [{
                    "title": "Dell WD19 dual display support",
                    "url": "https://www.dell.com/support/wd19",
                    "content": "Dell WD19 dual display support information.",
                    "source_type": "external",
                }],
                "_execution": {"mode": "mcp", "status": "completed"},
            }
        raise AssertionError(f"unexpected tool {name}")

    monkeypatch.setattr(agent, "execute_tool", fake_execute)
    state = {
        "grade": None,
        "local_results": [],
        "public_results": [],
        "public_query": "official Dell WD19 dual display support",
        "private_external_blocked": False,
        "web_used": False,
        "external_unavailable": False,
    }
    messages = [{"role": "system", "content": agent.SYSTEM_PROMPT}, {"role": "user", "content": question}]

    public_query, reason = rewrite_external_query(state["public_query"])
    assert public_query is not None, reason

    agent._run_corrective_prefetch(
        question, messages, None, [], ToolBudget(3), RequestTrace(), None, state,
        public_required=True,
    )

    assert set(name for name, _ in calls) == {"search_docs", "web_search"}
    assert len(state["public_results"]) == 1
    assert not state["external_unavailable"]
