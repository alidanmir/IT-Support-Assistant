"""Ticket MCP server: local demo ticket operations over stdio."""
from mcp.server.fastmcp import FastMCP

from .tickets import create_dock_ticket, get_ticket

mcp = FastMCP("IT Support Tickets")

@mcp.tool(name="create_dock_ticket")
def create_dock_ticket_tool(laptop_model: str, docking_station_model: str, issue_description: str,
                            troubleshooting_steps: str, user_confirmed: bool = False) -> dict:
    if not user_confirmed:
        return {"error": "Explicit user confirmation is required before ticket creation."}
    return create_dock_ticket(laptop_model, docking_station_model, issue_description, troubleshooting_steps)

@mcp.tool(name="get_ticket")
def get_ticket_tool(ticket_id: str) -> dict:
    return get_ticket(ticket_id)

if __name__ == "__main__":
    mcp.run(transport="stdio")
