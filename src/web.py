"""Web MCP-compatible tools with SSRF and extraction protections."""
import ipaddress
import os
import re
import socket
import threading
import time
from collections import deque
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from .external_evidence import rank_external_evidence
from .security import sanitize_external_query, validate_public_url

_search_lock = threading.Lock()
_search_times = deque()


def _safe_resolve(host):
    try:
        addresses = socket.getaddrinfo(host, None)
        if not addresses:
            return False
        for family, _, _, _, sockaddr in addresses:
            address = sockaddr[0]
            try:
                parsed = ipaddress.ip_address(address)
            except ValueError:
                return False
            if parsed.is_private or parsed.is_loopback or parsed.is_link_local or parsed.is_reserved or parsed.is_multicast or parsed.is_unspecified:
                return False
        return True
    except (socket.gaierror, ValueError, OSError):
        return False


def _safe_url(url):
    parsed = urlparse(url)
    return validate_public_url(url) and bool(parsed.hostname) and _safe_resolve(parsed.hostname)

def official_domains(query: str):
    """Recognized vendor/platform questions use publisher-controlled domains."""
    vendors = (
        (r"\b(?:dell|wd19[a-z]*)\b", "dell.com"),
        (r"\b(?:windows|microsoft)\b", "microsoft.com"),
        (r"\b(?:lenovo|thinkpad)\b", "lenovo.com"),
        (r"\b(?:hp|elitebook|probook)\b", "hp.com"),
        (r"\b(?:apple|macos|macbook)\b", "apple.com"),
    )
    return [domain for pattern, domain in vendors if re.search(pattern, query, re.I)]


def _matches_domain(url, domains):
    try:
        hostname = (urlparse(url).hostname or "").lower().rstrip(".")
        return any(hostname == domain or hostname.endswith("." + domain) for domain in domains)
    except ValueError:
        return False


def web_search(query: str, max_results: int = 5):
    safe, reason = sanitize_external_query(query)
    if not safe:
        return {"blocked": True, "reason": reason, "results": []}
    key = os.getenv("TAVILY_API_KEY")
    if not key:
        return {"unavailable": True, "reason": "TAVILY_API_KEY is not configured", "results": []}
    limit = max(1, int(os.getenv("DEMO_TAVILY_MAX_SEARCHES_PER_MINUTE", "10")))
    now = time.monotonic()
    with _search_lock:
        while _search_times and now - _search_times[0] >= 60:
            _search_times.popleft()
        if len(_search_times) >= limit:
            return {"rate_limited": True, "reason": "Tavily search allowance exhausted", "results": []}
        _search_times.append(now)
    try:
        from tavily import TavilyClient
        domains = official_domains(safe)
        options = {"include_domains": domains} if domains else {}
        result = TavilyClient(api_key=key).search(
            query=safe,
            max_results=min(max_results, int(os.getenv("DEMO_TAVILY_MAX_RESULTS", "3"))),
            **options,
        )
        results = []
        for item in result.get("results", []):
            url = item.get("url")
            if not url or not _safe_url(url) or (domains and not _matches_domain(url, domains)):
                continue
            results.append({
                "title": item.get("title") or url,
                "url": url,
                "content": item.get("content") or "",
                "source_type": "external",
            })
        results = rank_external_evidence(safe, results)
        return {"query": safe, "results": results, "source_type": "external",
                **({"unavailable": True, "reason": "No matching public evidence"} if not results else {})}
    except Exception as exc:
        return {"unavailable": True, "reason": type(exc).__name__, "results": []}

def fetch_page(url: str):
    if not _safe_url(url):
        return {"error": "URL is not permitted."}
    try:
        with httpx.Client(timeout=10, follow_redirects=False) as client:
            current_url = url
            for _ in range(3):
                response = client.get(current_url)
                if not 300 <= response.status_code < 400:
                    break
                target = response.headers.get("location", "")
                target = urljoin(current_url, target)
                if not _safe_url(target):
                    return {"error": "Redirect target is not permitted."}
                current_url = target
            response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        for tag in soup(["script", "style", "noscript"]): tag.decompose()
        return {"title": soup.title.get_text(strip=True) if soup.title else current_url, "url": current_url, "content": soup.get_text(" ", strip=True)[:20000], "source_type": "external"}
    except Exception as exc:
        return {"error": f"Unable to retrieve page: {type(exc).__name__}"}
