"""Web MCP server: safe Tavily search and public-page extraction over stdio."""
from mcp.server.fastmcp import FastMCP

from .web import fetch_page, web_search

mcp = FastMCP("IT Support Web")

@mcp.tool(name="web_search")
def web_search_tool(query: str, max_results: int = 5) -> dict:
    return web_search(query, max_results=max_results)

@mcp.tool(name="fetch_page")
def fetch_page_tool(url: str) -> dict:
    return fetch_page(url)

if __name__ == "__main__":
    mcp.run(transport="stdio")
