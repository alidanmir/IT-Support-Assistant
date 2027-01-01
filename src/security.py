"""Deterministic privacy and untrusted-content guards for external research."""
import ipaddress
import re
from typing import Any
from urllib.parse import urlparse

SENSITIVE_PATTERNS = [
    r"\b(?:password|passcode|verification code|otp|token|api key|secret)\b",
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
    r"\b(?:DEMO|INC|TICKET)-\d{3,}\b",
    r"\b(?:10\.|172\.(?:1[6-9]|2\d|3[01])\.|192\.168\.|127\.)\d+\.\d+\.\d+\b",
]
PRIVATE_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}

_DISCLOSURE_ACTION = re.compile(
    r"\b(?:send|share|upload|paste|publish|transmit|submit|search|look\s+up|find|"
    r"reveal|show|provide|give|post|attach|enter)\b", re.IGNORECASE,
)
_PRIVATE_DATA = re.compile(
    r"\b(?:password(?:\s+reset)?\s+code|passcode|verification\s+code|otp|api\s+key|"
    r"access\s+token|session\s+cookie|cookie|secret|internal\s+(?:vpn\s+)?hostname|"
    r"internal\s+(?:vpn\s+)?server(?:\s+address)?|private\s+ip(?:\s+address)?|"
    r"employee\s+(?:information|email)|asset\s+inventory|serial\s+numbers?|"
    r"room\s+locations?|confidential\s+(?:document|information))\b", re.IGNORECASE,
)

def sanitize_external_query(query: str):
    if not isinstance(query, str) or not query.strip():
        return None, "empty query"
    if any(re.search(pattern, query, re.IGNORECASE) for pattern in SENSITIVE_PATTERNS):
        return None, "query contains private or credential-like information"
    cleaned = re.sub(r"\b(?:our company|internal|private|employee|user)\b", "", query, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return (cleaned, None) if cleaned else (None, "query became empty after sanitization")


def is_private_disclosure_request(query: Any) -> bool:
    """Detect attempted disclosure independently of intent classification."""
    text = str(query or "").strip()
    if not text or not _PRIVATE_DATA.search(text):
        return False
    for clause in re.split(r"[.;!?]\s+", text):
        if not _PRIVATE_DATA.search(clause):
            continue
        if re.search(r"\b(?:do not|don't|never)\b[^.?!]{0,45}\b(?:search|share|send|upload|paste|publish)\b", clause, re.I):
            continue
        if _DISCLOSURE_ACTION.search(clause):
            return True
    return False

def validate_public_url(url: str):
    try:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            return False
        host = parsed.hostname.lower()
        if host in PRIVATE_HOSTS or host.endswith(".local") or host.startswith(("10.", "192.168.")):
            return False
        if host.startswith("172.") and 16 <= int(host.split(".")[1]) <= 31:
            return False
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address is not None and (
            address.is_private or address.is_loopback or address.is_link_local
            or address.is_reserved or address.is_multicast or address.is_unspecified
        ):
            return False
        return True
    except (ValueError, IndexError):
        return False
