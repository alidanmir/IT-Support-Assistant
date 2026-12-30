"""Knowledge MCP server: search_docs and read_document over stdio."""
import os

from mcp.server.fastmcp import FastMCP

from .retrieval import get_embedding_status, read_document, search_docs

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover - optional degraded environment
    OpenAI = None

mcp = FastMCP("IT Support Knowledge")
_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY")) if OpenAI and os.getenv("OPENAI_API_KEY") else None

@mcp.tool(name="search_docs")
def search_docs_tool(query: str, top_k: int = 5) -> dict:
    return {"query": query, "results": search_docs(query, client=_client, limit=max(1, min(top_k, 10))), **get_embedding_status()}

@mcp.tool(name="read_document")
def read_document_tool(document_id: str) -> dict:
    return read_document(document_id)

if __name__ == "__main__":
    mcp.run(transport="stdio")
