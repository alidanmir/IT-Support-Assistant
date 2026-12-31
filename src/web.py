"""Web MCP-compatible tools with SSRF and extraction protections."""
import os
import socket
import threading
import time
from collections import deque

import httpx
from bs4 import BeautifulSoup

from .security import sanitize_external_query, validate_public_url

_search_lock = threading.Lock()
_search_times = deque()


def _safe_resolve(host):
    try:
        return all(not (a[0] == socket.AF_INET and (a[4][0].startswith(("10.", "127.", "192.168.")))) for a in socket.getaddrinfo(host, None))
    except socket.gaierror:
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
        result = TavilyClient(api_key=key).search(
            query=safe,
            max_results=min(max_results, int(os.getenv("DEMO_TAVILY_MAX_RESULTS", "3"))),
        )
        return {"query": safe, "results": [{"title": r.get("title"), "url": r.get("url"), "content": r.get("content")} for r in result.get("results", [])]}
    except Exception as exc:
        return {"unavailable": True, "reason": type(exc).__name__, "results": []}

def fetch_page(url: str):
    if not validate_public_url(url) or not _safe_resolve(url.split("/")[2].split(":")[0]):
        return {"error": "URL is not permitted."}
    try:
        with httpx.Client(timeout=10, follow_redirects=False) as client:
            response = client.get(url)
            if 300 <= response.status_code < 400:
                target = response.headers.get("location", "")
                if not validate_public_url(target):
                    return {"error": "Redirect target is not permitted."}
                response = client.get(target)
            response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        for tag in soup(["script", "style", "noscript"]): tag.decompose()
        return {"title": soup.title.get_text(strip=True) if soup.title else url, "url": url, "content": soup.get_text(" ", strip=True)[:20000]}
    except Exception as exc:
        return {"error": f"Unable to retrieve page: {type(exc).__name__}"}
