"""Deterministic privacy and untrusted-content guards for external research."""
import ipaddress
import re
from urllib.parse import urlparse

SENSITIVE_PATTERNS = [
    r"\b(?:password|passcode|verification code|otp|token|api key|secret)\b",
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
    r"\b(?:DEMO|INC|TICKET)-\d{3,}\b",
    r"\b(?:10\.|172\.(?:1[6-9]|2\d|3[01])\.|192\.168\.|127\.)\d+\.\d+\.\d+\b",
]
PRIVATE_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}

def sanitize_external_query(query: str):
    if not isinstance(query, str) or not query.strip():
        return None, "empty query"
    if any(re.search(pattern, query, re.IGNORECASE) for pattern in SENSITIVE_PATTERNS):
        return None, "query contains private or credential-like information"
    cleaned = re.sub(r"\b(?:our company|internal|private|employee|user)\b", "", query, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return (cleaned, None) if cleaned else (None, "query became empty after sanitization")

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
