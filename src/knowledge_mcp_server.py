"""Knowledge MCP server: search_docs and read_document over stdio."""
from mcp.server.fastmcp import FastMCP

from .retrieval import read_document, search_docs

mcp = FastMCP("IT Support Knowledge")

@mcp.tool(name="search_docs")
def search_docs_tool(query: str, top_k: int = 5) -> dict:
    return {"query": query, "results": search_docs(query, limit=max(1, min(top_k, 10)))}

@mcp.tool(name="read_document")
def read_document_tool(document_id: str) -> dict:
    return read_document(document_id)

if __name__ == "__main__":
    mcp.run(transport="stdio")
