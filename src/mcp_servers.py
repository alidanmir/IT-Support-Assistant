"""The three logical MCP server surfaces used by the support agent.

Functions are intentionally plain Python so the app remains deployable without
requiring a subprocess per request; they map one-to-one to FastMCP tools.
"""
from .retrieval import read_document, search_docs
from .tickets import create_dock_ticket, get_ticket
from .web import fetch_page, web_search

KNOWLEDGE_TOOLS = {"search_docs": search_docs, "read_document": read_document}
WEB_TOOLS = {"web_search": web_search, "fetch_page": fetch_page}
TICKET_TOOLS = {"create_dock_ticket": create_dock_ticket, "get_ticket": get_ticket}

def list_mcp_tools():
    return {"knowledge": sorted(KNOWLEDGE_TOOLS), "web": sorted(WEB_TOOLS), "ticket": sorted(TICKET_TOOLS)}
