"""Web MCP-compatible tools with SSRF and extraction protections."""
import ipaddress
import json
import os
import re
import socket
import sys
import threading
import time
from collections import deque
from datetime import date, datetime
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from .citations import deduplicate_sources
from .security import sanitize_external_query, validate_public_url

_search_lock = threading.Lock()
_search_times = deque()


def _diagnostic(event, **fields):
    """Write sanitized Web MCP diagnostics to stderr, never protocol stdout."""
    payload = {
        "event": event,
        "request_id": os.getenv("IT_SUPPORT_REQUEST_ID", "unknown"),
        **fields,
    }
    print(f"WEB_MCP_DIAGNOSTIC {json.dumps(payload, separators=(',', ':'))}",
          file=sys.stderr, flush=True)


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


_GENERIC_QUERY_HOST_WORDS = {
    "official", "support", "compatibility", "compatible", "technical", "documentation",
    "manual", "page", "product", "specifications", "specification", "laptop", "computer",
    "device", "dock", "docking", "station", "display", "displays", "monitor", "monitors",
    "screen", "screens", "external", "dual", "multiple", "work", "works", "with", "connect",
}


def _hostname_matches_query_brand(url, query):
    """Recognize an unlisted manufacturer by a meaningful query/hostname token."""
    try:
        hostname = (urlparse(str(url)).hostname or "").lower()
    except ValueError:
        return False
    labels = {label for label in hostname.split(".") if len(label) >= 3}
    query_words = {
        word.lower() for word in re.findall(r"\b[A-Za-z][A-Za-z0-9-]{2,}\b", str(query))
    } - _GENERIC_QUERY_HOST_WORDS
    return any(label == word or label.startswith(word) or word.startswith(label)
               for label in labels for word in query_words)


def _matches_domain(url, domains):
    try:
        hostname = (urlparse(url).hostname or "").lower().rstrip(".")
        return any(hostname == domain or hostname.endswith("." + domain) for domain in domains)
    except ValueError:
        return False


def web_search(query: str, max_results: int = 5):
    started = time.perf_counter()
    safe, reason = sanitize_external_query(query)
    if not safe:
        _diagnostic(
            "provider_request_not_attempted",
            credential_present=bool(os.getenv("TAVILY_API_KEY")),
            reason_category="query_blocked",
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )
        return {"blocked": True, "reason": reason, "results": []}
    key = os.getenv("TAVILY_API_KEY")
    if not key:
        _diagnostic(
            "provider_request_not_attempted",
            credential_present=False,
            reason_category="credential_missing",
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )
        return {"unavailable": True, "reason": "TAVILY_API_KEY is not configured", "results": []}
    limit = max(1, int(os.getenv("DEMO_TAVILY_MAX_SEARCHES_PER_MINUTE", "10")))
    now = time.monotonic()
    with _search_lock:
        while _search_times and now - _search_times[0] >= 60:
            _search_times.popleft()
        if len(_search_times) >= limit:
            _diagnostic(
                "provider_request_not_attempted",
                credential_present=True,
                reason_category="local_rate_limit",
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
            )
            return {"rate_limited": True, "reason": "Tavily search allowance exhausted", "results": []}
        _search_times.append(now)
    try:
        from tavily import TavilyClient
        domains = official_domains(safe)
        options = {"include_domains": domains} if domains else {}
        _diagnostic("provider_request_attempted", credential_present=True)
        result = TavilyClient(api_key=key).search(
            query=safe,
            max_results=min(max_results, int(os.getenv("DEMO_TAVILY_MAX_RESULTS", "3"))),
            **options,
        )
        schema_valid = isinstance(result, dict) and isinstance(result.get("results"), list)
        raw_items = result.get("results", []) if isinstance(result, dict) else []
        raw_count = len(raw_items) if isinstance(raw_items, list) else 0
        domain_items = [
            item for item in raw_items
            if isinstance(item, dict)
            and isinstance(item.get("url"), str)
            and _matches_domain(item["url"], domains)
        ] if domains else [item for item in raw_items if isinstance(item, dict)]
        results = []
        for item in domain_items:
            url = item.get("url")
            if not url or not _safe_url(url):
                continue
            results.append({
                "title": item.get("title") or url,
                "url": url,
                "content": item.get("content") or "",
                "source_type": "external",
            })
        _diagnostic(
            "provider_response_processed",
            http_status_code=None,
            response_schema_valid=schema_valid,
            raw_result_count=raw_count,
            domain_filtered_result_count=len(domain_items),
            evidence_filtered_result_count=len(results),
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )
        if not schema_valid:
            return {"unavailable": True, "reason": "InvalidTavilyResponse", "results": []}
        return {"query": safe, "results": results, "source_type": "external",
                **({"unavailable": True, "reason": "No matching public evidence"} if not results else {})}
    except Exception as exc:
        status_code = getattr(exc, "status_code", None)
        if not isinstance(status_code, int):
            response = getattr(exc, "response", None)
            status_code = getattr(response, "status_code", None)
        _diagnostic(
            "provider_request_failed",
            http_status_code=status_code if isinstance(status_code, int) else None,
            exception_category=type(exc).__name__,
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )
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


def _release_evidence(item, query):
    """Extract labeled publisher metadata, not arbitrary version-like numbers."""
    text = str(item.get("content") or "")
    version = re.search(r"\bversion\s*[:#]?\s*(?:v\s*)?(\d+(?:\.\d+){1,5})\b", text, re.I)
    released = re.search(
        r"\brelease(?:d)?\s+date\s*:?\s*(\d{4}-\d{2}-\d{2}|"
        r"\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})",
        text, re.I,
    )
    published = None
    if released:
        value = released.group(1).replace(",", "")
        for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y"):
            try:
                parsed = datetime.strptime(value, fmt).date()
                if parsed <= date.today():
                    published = parsed.isoformat()
                break
            except ValueError:
                continue
    # Exact product tokens prevent WD19TB or WD22 from standing in for WD19.
    identifier_pattern = r"\b(?:[A-Za-z]{1,12}\d+[A-Za-z0-9]*|(?:gen(?:eration)?|mk|series)\s*\d+)\b"
    model_ids = {
        re.sub(r"[-\s]+", "", value)
        for value in re.findall(identifier_pattern, query.lower())
    }
    source_ids = {
        re.sub(r"[-\s]+", "", value)
        for value in re.findall(
            identifier_pattern,
            (str(item.get("title", "")) + " " + text).lower(),
        )
    }
    query_models = {value for value in model_ids if not value.startswith(("gen", "mk", "series"))}
    source_models = {value for value in source_ids if not value.startswith(("gen", "mk", "series"))}
    query_generations = {value for value in model_ids if value.startswith(("gen", "mk", "series"))}
    source_generations = {value for value in source_ids if value.startswith(("gen", "mk", "series"))}
    variant_conflict = any(
        source != query_model and source.startswith(query_model)
        for query_model in query_models for source in source_models
    )
    generation_conflict = bool(query_generations and source_generations - query_generations)
    model_match = bool(query_models & source_models) and not (variant_conflict or generation_conflict)
    generation_match = not query_generations or bool(query_generations & source_generations)
    return {"version": version.group(1) if version else None, "release_date": published,
            "exact_product_mentioned": bool(model_ids) and model_ids <= source_ids,
            "model_match": model_match,
            "generation_match": generation_match,
            "variant_conflict": variant_conflict,
            "publisher_domain": (
                _matches_domain(item.get("url", ""), official_domains(query))
                or _hostname_matches_query_brand(item.get("url", ""), query)
            )}


def rank_public_evidence(query, results):
    """Prioritize exact-product, official, dated evidence; retain provenance.

    Release metadata is a ranking signal, not proof of global latest release
    or compatibility with an unspecified operating system.
    """
    rows = []
    for item in deduplicate_sources(results):
        if not isinstance(item, dict) or not item.get("url"):
            continue
        row = {**item}
        evidence = _release_evidence(row, query)
        row["release_evidence"] = evidence
        row.setdefault("evidence_origin", "search_excerpt")
        community = bool(re.search(r"/community/", row["url"], re.I))
        if community:
            row["evidence_class"] = "community_anecdotal"
        elif evidence["publisher_domain"] and evidence["exact_product_mentioned"]:
            row["evidence_class"] = "official_exact"
        elif evidence["publisher_domain"] and evidence["model_match"]:
            row["evidence_class"] = "official_model_match"
        elif evidence["publisher_domain"]:
            row["evidence_class"] = "official_related"
        else:
            row["evidence_class"] = "external"
        # Exact-model applicability is the first ordering signal. An official
        # page for WD19DC must not outrank an exact WD19 result merely because
        # both came from the same manufacturer; community evidence remains
        # lower authority and is only anecdotal.
        key = (not community, evidence["exact_product_mentioned"],
               evidence["model_match"], evidence["publisher_domain"],
               bool(evidence["version"] and evidence["release_date"]),
               evidence["release_date"] or "")
        rows.append((key, row))
    return [row for _, row in sorted(rows, key=lambda pair: pair[0], reverse=True)]


def is_release_version_query(query):
    """Recognize a current firmware/driver/BIOS version lookup."""
    return all(re.search(pattern, query, re.I) for pattern in (
        r"\b(?:latest|newest|current)\b",
        r"\bversion\b",
        r"\b(?:firmware|drivers?|bios)\b",
    ))


def newest_release_candidate(results):
    """Return the newest dated, exact-model publisher result, if available."""
    eligible = [item for item in results
                if all(item.get("release_evidence", {}).get(key) for key in
                       ("publisher_domain", "exact_product_mentioned", "version", "release_date"))]
    return max(eligible, key=lambda item: (item["release_evidence"]["release_date"],
                                          item.get("evidence_origin") == "publisher_page"), default=None)


def release_needs_fresher_search(results, today=None):
    """A year-old candidate is a reason to search again, not proof it is obsolete."""
    today = today or date.today()
    candidate = newest_release_candidate(results)
    if not candidate:
        return True
    published = date.fromisoformat(candidate["release_evidence"]["release_date"])
    return (today - published).days > 365


def release_lookup_answer(results):
    """Report only the verified metadata; search results cannot prove global latest."""
    candidate = newest_release_candidate(results)
    if not candidate:
        return ("I found public release information, but could not identify a dated version "
                "for the exact product from its publisher. Check the official driver listing "
                "for your exact model and operating system; I cannot confirm the latest version.")
    evidence = candidate["release_evidence"]
    origin = ("publisher page" if candidate.get("evidence_origin") == "publisher_page"
              else "publisher search excerpt")
    return (
        f"The newest version I found in the retrieved {origin} evidence is "
        f"**{evidence['version']}**, dated **{evidence['release_date']}**.\n\n"
        f"Source: {candidate['url']}\n\n"
        "This establishes a candidate release, not that it is the latest overall or compatible "
        "with your exact dock variant and operating system. Check the publisher's current "
        "driver listing before installing."
    )
