"""Actual MCP stdio client calls, with a local fallback when the optional SDK is absent."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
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


def _diagnostic(event, request_id=None, **fields):
    payload = {
        "event": event,
        "request_id": request_id or os.getenv("IT_SUPPORT_REQUEST_ID", "unknown"),
        **fields,
    }
    print(f"WEB_MCP_DIAGNOSTIC {json.dumps(payload, separators=(',', ':'))}",
          file=sys.stderr, flush=True)


def _result_count(result):
    if isinstance(result, dict) and isinstance(result.get("results"), list):
        return len(result["results"])
    return 0


def _decode(result, request_id=None, diagnostics_enabled=True):
    structured = getattr(result, "structuredContent", None) or getattr(result, "structured_content", None)
    if isinstance(structured, dict):
        if diagnostics_enabled:
            _diagnostic(
                "mcp_response_decoded",
                request_id,
                response_schema_valid=isinstance(structured.get("results", []), list),
                application_received_result_count=_result_count(structured),
            )
        return structured
    for block in getattr(result, "content", []) or []:
        value = getattr(block, "text", None)
        if value:
            try:
                decoded = json.loads(value)
                if diagnostics_enabled:
                    _diagnostic(
                        "mcp_response_decoded",
                        request_id,
                        response_schema_valid=isinstance(decoded, dict),
                        application_received_result_count=_result_count(decoded),
                    )
                return decoded
            except json.JSONDecodeError: pass
    if getattr(result, "isError", False):
        # Some MCP SDK versions expose only the isError flag for a rejected
        # tool call. Preserve a structured result so callers can fail closed.
        if diagnostics_enabled:
            _diagnostic(
                "mcp_response_error",
                request_id,
                response_schema_valid=False,
                application_received_result_count=0,
            )
        return {"error": "MCP tool returned an error"}
    if diagnostics_enabled:
        _diagnostic(
            "mcp_response_invalid",
            request_id,
            response_schema_valid=False,
            application_received_result_count=0,
        )
    raise RuntimeError("MCP response did not contain structured JSON")

async def _call(module: str, name: str, arguments: dict, env_extra=None, request_id=None):
    started = time.perf_counter()
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    async with AsyncExitStack() as stack:
        environment = os.environ.copy()
        environment.update(env_extra or {})
        if request_id:
            environment["IT_SUPPORT_REQUEST_ID"] = request_id
        diagnostics_enabled = module == "src.web_mcp_server"
        if diagnostics_enabled:
            _diagnostic(
                "mcp_subprocess_starting",
                request_id,
                module=module,
                tool=name,
                tavily_credential_inherited=bool(environment.get("TAVILY_API_KEY")),
            )
        params = StdioServerParameters(command=sys.executable, args=["-m", module], cwd=str(ROOT), env=environment)
        read, write = await stack.enter_async_context(stdio_client(params))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        if diagnostics_enabled:
            _diagnostic("mcp_session_initialized", request_id, module=module, tool=name)
        tools = await session.list_tools()
        names = {tool.name for tool in tools.tools}
        if name not in names:
            raise RuntimeError(f"MCP server did not advertise {name}; discovered {sorted(names)}")
        result = await asyncio.wait_for(session.call_tool(name, arguments=arguments), timeout=15)
        decoded = _decode(result, request_id, diagnostics_enabled=diagnostics_enabled)
        if diagnostics_enabled:
            _diagnostic(
                "mcp_call_completed",
                request_id,
                tool=name,
                application_received_result_count=_result_count(decoded),
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
            )
        return decoded


def call_tool_sync(name: str, arguments: dict, fallback, authorization_context=None, request_id=None):
    """Discover and invoke the real MCP tool; fallback is used only without the SDK."""
    try:
        env_extra = {}
        if name == "create_dock_ticket" and authorization_context is not None:
            env_extra["IT_SUPPORT_TICKET_AUTH"] = json.dumps(authorization_context, separators=(",", ":"))
        result = asyncio.run(_call(
            SERVER_MODULES[name], name, arguments, env_extra=env_extra, request_id=request_id,
        ))
        if isinstance(result, dict):
            result.setdefault("_execution", {"mode": "mcp", "status": "completed"})
        return result
    except (ImportError, ModuleNotFoundError):
        _diagnostic("mcp_call_failed", request_id, tool=name, exception_category="MCPUnavailable")
        if name in {"create_dock_ticket", "get_ticket"}:
            return {"error": "Ticket MCP unavailable; invocation failed closed.", "_execution": {"mode": "mcp", "status": "failed", "error_type": "MCPUnavailable"}}
        result = fallback()
        if isinstance(result, dict):
            result.setdefault("_execution", {"mode": "local_fallback", "status": "completed"})
        return result
    except Exception as exc:
        _diagnostic(
            "mcp_call_failed",
            request_id,
            tool=name,
            exception_category=type(exc).__name__,
            fallback_used=name not in {"create_dock_ticket", "get_ticket"},
        )
        if name in {"create_dock_ticket", "get_ticket"}:
            return {"error": "Ticket MCP invocation failed closed.", "_execution": {"mode": "mcp", "status": "failed", "error_type": type(exc).__name__}}
        # A failed MCP subprocess must not take down internal policy/ticket UX.
        result = fallback()
        if isinstance(result, dict):
            result.setdefault("_execution", {"mode": "local_fallback", "status": "completed", "mcp_error_type": type(exc).__name__})
        return result
