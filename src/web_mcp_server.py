"""Web MCP server: safe Tavily search and public-page extraction over stdio."""
import json
import os
import sys

from mcp.server.fastmcp import FastMCP

from .web import fetch_page, web_search

mcp = FastMCP("IT Support Web")

@mcp.tool(name="web_search")
def web_search_tool(query: str, max_results: int = 5) -> dict:
    result = web_search(query, max_results=max_results)
    print(
        "WEB_MCP_DIAGNOSTIC " + json.dumps({
            "event": "mcp_tool_result_pre_serialization",
            "request_id": os.getenv("IT_SUPPORT_REQUEST_ID", "unknown"),
            "response_schema_valid": isinstance(result, dict) and isinstance(result.get("results"), list),
            "serialized_mcp_result_count": len(result.get("results", [])) if isinstance(result, dict) and isinstance(result.get("results"), list) else 0,
        }, separators=(",", ":")),
        file=sys.stderr,
        flush=True,
    )
    return result

@mcp.tool(name="fetch_page")
def fetch_page_tool(url: str) -> dict:
    return fetch_page(url)

if __name__ == "__main__":
    print(
        "WEB_MCP_DIAGNOSTIC " + json.dumps({
            "event": "mcp_subprocess_initialized",
            "request_id": os.getenv("IT_SUPPORT_REQUEST_ID", "unknown"),
            "tavily_credential_present": bool(os.getenv("TAVILY_API_KEY")),
        }, separators=(",", ":")),
        file=sys.stderr,
        flush=True,
    )
    mcp.run(transport="stdio")
