"""Ticket MCP server: local demo ticket operations over stdio."""
import json
import os

from mcp.server.fastmcp import FastMCP

from .tickets import create_dock_ticket, get_ticket, verify_ticket_authorization

mcp = FastMCP("IT Support Tickets")

@mcp.tool(name="create_dock_ticket")
def create_dock_ticket_tool(laptop_model: str, docking_station_model: str, issue_description: str,
                            troubleshooting_steps: str, user_confirmed: bool = False,
                            owner_session_id: str | None = None) -> dict:
    if not user_confirmed:
        return {"error": "Explicit user confirmation is required before ticket creation."}
    details = {
        "laptop_model": laptop_model,
        "docking_station_model": docking_station_model,
        "issue_description": issue_description,
        "troubleshooting_steps": troubleshooting_steps,
    }
    try:
        context = json.loads(os.getenv("IT_SUPPORT_TICKET_AUTH", ""))
    except json.JSONDecodeError:
        context = None
    if not verify_ticket_authorization(details, owner_session_id, context):
        return {"error": "Trusted ticket authorization is required before ticket creation."}
    return create_dock_ticket(laptop_model, docking_station_model, issue_description, troubleshooting_steps, owner_session_id)

@mcp.tool(name="get_ticket")
def get_ticket_tool(ticket_id: str, owner_session_id: str | None = None) -> dict:
    return get_ticket(ticket_id, owner_session_id)

if __name__ == "__main__":
    mcp.run(transport="stdio")
