import asyncio
import importlib.util

import pytest

from src.mcp_runtime import _call

pytestmark = pytest.mark.skipif(importlib.util.find_spec("mcp") is None, reason="MCP SDK is optional in the base demo environment")


def test_mcp_stdio_tools_are_discovered_and_invoked():
    async def run():
        checks = [
            ("src.knowledge_mcp_server", "search_docs", {"query": "VPN"}),
            ("src.knowledge_mcp_server", "read_document", {"document_id": "IT-001"}),
            ("src.web_mcp_server", "web_search", {"query": "password 123456"}),
            ("src.web_mcp_server", "fetch_page", {"url": "http://127.0.0.1/"}),
            ("src.ticket_mcp_server", "create_dock_ticket", {"laptop_model": "Dell", "docking_station_model": "WD19", "issue_description": "test", "troubleshooting_steps": "none", "user_confirmed": False}),
            ("src.ticket_mcp_server", "get_ticket", {"ticket_id": "DEMO-0007"}),
        ]
        results = [await _call(module, tool, args) for module, tool, args in checks]
        assert len(results) == 6
        assert "results" in results[0]
        assert results[2].get("blocked") or results[2].get("unavailable")
        assert "error" in results[3]
        assert "error" in results[4]
        assert results[5]["ticket_id"] == "DEMO-0007"

    asyncio.run(run())
