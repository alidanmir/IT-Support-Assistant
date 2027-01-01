import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

# Find the project root from the location of this file.

# __file__ points to tickets.py; going up two folders reaches the project root.
BASE_DIR = Path(__file__).resolve().parent.parent

# Local JSON file used as the demo ticket database.
TICKET_FILE = Path(os.getenv("IT_SUPPORT_TICKET_FILE", BASE_DIR / "data" / "demo_tickets.json"))
_lock = threading.Lock()
_pending_lock = threading.Lock()
_pending_tickets = {}
_consumed_ticket_fingerprints = {}
_TICKET_AUTH_SECRET = os.environ.setdefault("IT_SUPPORT_TICKET_AUTH_SECRET", secrets.token_urlsafe(32))
PENDING_TICKET_TTL_SECONDS = int(os.getenv("IT_SUPPORT_PENDING_TICKET_TTL_SECONDS", "300"))


def _ticket_details(laptop_model, docking_station_model, issue_description, troubleshooting_steps):
    return {
        "laptop_model": laptop_model.strip() if isinstance(laptop_model, str) else laptop_model,
        "docking_station_model": docking_station_model.strip() if isinstance(docking_station_model, str) else docking_station_model,
        "issue_description": issue_description.strip() if isinstance(issue_description, str) else issue_description,
        "troubleshooting_steps": troubleshooting_steps.strip() if isinstance(troubleshooting_steps, str) else troubleshooting_steps,
    }


def ticket_fingerprint(details, owner_session_id):
    payload = {**details, "owner_session_id": owner_session_id}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _valid_details(details):
    return all(isinstance(value, str) and value.strip() for value in details.values())


def user_supplied_ticket_details(details, history):
    """Require every pending field to appear in a user-authored turn."""
    user_text = "\n".join(
        str(message.get("content", ""))
        for message in (history or []) if message.get("role") == "user"
    ).casefold()
    return _valid_details(details) and all(value.casefold() in user_text for value in details.values())


def prepare_pending_ticket(details, owner_session_id, history=None):
    """Create or verify server-owned pending state bound to one session/payload."""
    if not owner_session_id or not _valid_details(details):
        return {"ok": False, "error": "A complete session-owned ticket payload is required."}
    if history is not None and not user_supplied_ticket_details(details, history):
        return {"ok": False, "error": "Ticket fields must come from the user's conversation."}
    fingerprint = ticket_fingerprint(details, owner_session_id)
    now = time.time()
    with _pending_lock:
        consumed_until = _consumed_ticket_fingerprints.get((owner_session_id, fingerprint), 0)
        if consumed_until > now:
            return {"ok": False, "error": "This ticket confirmation was already consumed."}
        if consumed_until:
            _consumed_ticket_fingerprints.pop((owner_session_id, fingerprint), None)
        existing = _pending_tickets.get(owner_session_id)
        if existing and existing["expires_at"] > now and existing["fingerprint"] != fingerprint:
            _pending_tickets.pop(owner_session_id, None)
            return {"ok": False, "error": "The pending ticket changed; confirmation is no longer valid."}
        _pending_tickets[owner_session_id] = {
            "details": dict(details), "fingerprint": fingerprint,
            "expires_at": now + PENDING_TICKET_TTL_SECONDS,
        }
    return {"ok": True, "fingerprint": fingerprint}


def consume_pending_ticket(details, owner_session_id):
    """Atomically consume a matching pending confirmation exactly once."""
    if not owner_session_id:
        return {"ok": False, "error": "A session-owned confirmation is required."}
    fingerprint = ticket_fingerprint(details, owner_session_id)
    with _pending_lock:
        pending = _pending_tickets.get(owner_session_id)
        if not pending or pending["expires_at"] <= time.time():
            _pending_tickets.pop(owner_session_id, None)
            return {"ok": False, "error": "No active ticket confirmation is pending."}
        if pending["fingerprint"] != fingerprint or pending["details"] != details:
            _pending_tickets.pop(owner_session_id, None)
            return {"ok": False, "error": "Ticket details changed; explicit confirmation is required again."}
        _pending_tickets.pop(owner_session_id, None)
        _consumed_ticket_fingerprints[(owner_session_id, fingerprint)] = time.time() + PENDING_TICKET_TTL_SECONDS
    return {"ok": True, "fingerprint": fingerprint}


def create_ticket_authorization(details, owner_session_id):
    """Create a short-lived trusted context for the ticket MCP subprocess."""
    if not owner_session_id or not _valid_details(details):
        return None
    nonce = secrets.token_urlsafe(18)
    fingerprint = ticket_fingerprint(details, owner_session_id)
    message = f"create_dock_ticket|{owner_session_id}|{fingerprint}|{nonce}"
    signature = hmac.new(_TICKET_AUTH_SECRET.encode(), message.encode(), hashlib.sha256).hexdigest()
    return {"owner_session_id": owner_session_id, "fingerprint": fingerprint, "nonce": nonce, "signature": signature}


def verify_ticket_authorization(details, owner_session_id, context):
    if not isinstance(context, dict) or context.get("owner_session_id") != owner_session_id:
        return False
    fingerprint = ticket_fingerprint(details, owner_session_id)
    if context.get("fingerprint") != fingerprint or not context.get("nonce") or not context.get("signature"):
        return False
    message = f"create_dock_ticket|{owner_session_id}|{fingerprint}|{context['nonce']}"
    expected = hmac.new(_TICKET_AUTH_SECRET.encode(), message.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(str(context["signature"]), expected)


# Read the saved tickets

def load_tickets():
    """
    Read all existing demo tickets from the JSON file.

    Returns:
        A list of ticket dictionaries.

    If the file does not exist yet, return an empty list.
    """

    if TICKET_FILE.exists():

        # read_text() returns text, and json.loads() turns it into Python data.
        return json.loads(
            TICKET_FILE.read_text(encoding="utf-8")
        )

    return []


# Create a new ticket

def create_dock_ticket(
    laptop_model,
    docking_station_model,
    issue_description,
    troubleshooting_steps,
    owner_session_id=None,
):
    """
    Create a new local demo support ticket.

    The AI agent will eventually call this function after it has
    collected all four required pieces of information from the user.
    """

    # Put the required ticket details together.
    details = {
        "laptop_model": laptop_model,
        "docking_station_model": docking_station_model,
        "issue_description": issue_description,
        "troubleshooting_steps": troubleshooting_steps
    }

    # Reject missing, empty, or non-text values.
    for field, value in details.items():

        if not isinstance(value, str) or not value.strip():
            return {
                "error": f"Please provide {field}."
            }

    with _lock:
        saved_tickets = load_tickets()
        fingerprint_input = {**details, "owner_session_id": owner_session_id or "public-demo"}
        fingerprint = hashlib.sha256(json.dumps(fingerprint_input, sort_keys=True).encode()).hexdigest()
        for existing in saved_tickets:
            existing_owner = existing.get("owner_session_id") or "public-demo"
            if (existing.get("request_fingerprint") == fingerprint
                    and existing_owner == (owner_session_id or "public-demo")):
                return {key: value for key, value in {**existing, "duplicate": True}.items() if key != "owner_session_id"}

    # Use the highest existing ticket number to create the next ID.
    # Example: "DEMO-0007" -> "0007" -> 7, so the next number is 8.
        next_number = max(
        (
            int(ticket["ticket_id"].split("-")[1])
            for ticket in saved_tickets
        ),
        default=0
        ) + 1

    # Build the new ticket record.
        ticket = {
        "ticket_id": f"DEMO-{next_number:04d}",
        "status": "open",
            **details, "request_fingerprint": fingerprint,
            "owner_session_id": owner_session_id,
        }

    # Add it to the current ticket list.
        saved_tickets.append(ticket)

    # Save the updated list back to demo_tickets.json.
        TICKET_FILE.write_text(json.dumps(saved_tickets, indent=2), encoding="utf-8")

    # Return the ticket so the agent can show the new ID and status.
    return {key: value for key, value in ticket.items() if key != "owner_session_id"}


# Look up a ticket

def get_ticket(ticket_id, owner_session_id=None):
    """
    Find a saved ticket using its ticket ID.
    """

    # Reload the file so the lookup uses the latest saved data.
    tickets = load_tickets()

    # Normalize IDs such as " demo-0007 " to "DEMO-0007".
    if not isinstance(ticket_id, str) or not re.fullmatch(r"DEMO-\d{4,}", ticket_id.strip().upper()):
        return {"error": "Invalid ticket identifier."}
    normalized_id = ticket_id.strip().upper()

    # Check each saved ticket for the requested ID.
    for ticket in tickets:

        if ticket["ticket_id"] == normalized_id:
            owner = ticket.get("owner_session_id")
            if owner and owner != owner_session_id:
                return {"error": f"Ticket {normalized_id} was not found."}
            return {key: value for key, value in ticket.items() if key != "owner_session_id"}

    # If nothing matches, return an error.
    return {
        "error": f"Ticket {normalized_id} was not found."
    }
