import json
import os

import pytest
from dotenv import load_dotenv
from openai import OpenAI

from src.agent import support_chat
from src.retrieval import build_policy_index, search_it_policy

pytestmark = pytest.mark.live


def _live_client():
    load_dotenv()
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        pytest.skip("OPENAI_API_KEY is required for opt-in live tests")
    return OpenAI(api_key=api_key, default_headers={"Accept-Encoding": "identity"})


def _tool_names(history):
    return [
        call["function"]["name"]
        for message in history
        for call in message.get("tool_calls", [])
    ]


def test_live_policy_retrieval():
    client = _live_client()
    policies = build_policy_index(client)
    result = search_it_policy(client, policies, "Can I buy a replacement docking station myself?")
    assert result["source_id"] == "IT-001"


def test_live_agent_policy_and_ticket_lookup():
    client = _live_client()
    policies = build_policy_index(client)

    policy_history = []
    support_chat("Can I buy a replacement docking station myself?", policy_history, client, policies)
    assert "search_it_policy" in _tool_names(policy_history)
    assert any(
        json.loads(message["content"]).get("source_id") == "IT-001"
        for message in policy_history
        if message.get("role") == "tool"
    )

    ticket_history = []
    response = support_chat("What is the status of ticket DEMO-0007?", ticket_history, client, policies)
    assert "get_ticket" in _tool_names(ticket_history)
    assert "open" in response.lower()
