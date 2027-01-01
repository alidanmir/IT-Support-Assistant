"""Actual MCP stdio client calls, with a local fallback when the optional SDK is absent."""
from __future__ import annotations

import asyncio
import json
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER_MODULES = {
    "search_docs": "src.knowledge_mcp_server",
    "read_document": "src.knowledge_mcp_server",
    "web_search": "src.web_mcp_server",
    "fetch_page": "src.web_mcp_server",
    "create_dock_ticket": "src.ticket_mcp_server",
    "get_ticket": "src.ticket_mcp_server",
}

def _decode(result):
    structured = getattr(result, "structuredContent", None) or getattr(result, "structured_content", None)
    if isinstance(structured, dict):
        return structured
    for block in getattr(result, "content", []) or []:
        value = getattr(block, "text", None)
        if value:
            try: return json.loads(value)
            except json.JSONDecodeError: pass
    if getattr(result, "isError", False):
        # Some MCP SDK versions expose only the isError flag for a rejected
        # tool call. Preserve a structured result so callers can fail closed.
        return {"error": "MCP tool returned an error"}
    raise RuntimeError("MCP response did not contain structured JSON")

async def _call(module: str, name: str, arguments: dict, env_extra=None):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    async with AsyncExitStack() as stack:
        environment = os.environ.copy()
        environment.update(env_extra or {})
        params = StdioServerParameters(command=sys.executable, args=["-m", module], cwd=str(ROOT), env=environment)
        read, write = await stack.enter_async_context(stdio_client(params))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        tools = await session.list_tools()
        names = {tool.name for tool in tools.tools}
        if name not in names:
            raise RuntimeError(f"MCP server did not advertise {name}; discovered {sorted(names)}")
        result = await asyncio.wait_for(session.call_tool(name, arguments=arguments), timeout=15)
        return _decode(result)

def call_tool_sync(name: str, arguments: dict, fallback, authorization_context=None):
    """Discover and invoke the real MCP tool; fallback is used only without the SDK."""
    try:
        env_extra = {}
        if name == "create_dock_ticket" and authorization_context is not None:
            env_extra["IT_SUPPORT_TICKET_AUTH"] = json.dumps(authorization_context, separators=(",", ":"))
        result = asyncio.run(_call(SERVER_MODULES[name], name, arguments, env_extra=env_extra))
        if isinstance(result, dict):
            result.setdefault("_execution", {"mode": "mcp", "status": "completed"})
        return result
    except (ImportError, ModuleNotFoundError):
        if name in {"create_dock_ticket", "get_ticket"}:
            return {"error": "Ticket MCP unavailable; invocation failed closed.", "_execution": {"mode": "mcp", "status": "failed", "error_type": "MCPUnavailable"}}
        result = fallback()
        if isinstance(result, dict):
            result.setdefault("_execution", {"mode": "local_fallback", "status": "completed"})
        return result
    except Exception as exc:
        if name in {"create_dock_ticket", "get_ticket"}:
            return {"error": "Ticket MCP invocation failed closed.", "_execution": {"mode": "mcp", "status": "failed", "error_type": type(exc).__name__}}
        # A failed MCP subprocess must not take down internal policy/ticket UX.
        result = fallback()
        if isinstance(result, dict):
            result.setdefault("_execution", {"mode": "local_fallback", "status": "completed", "mcp_error_type": type(exc).__name__})
        return result
