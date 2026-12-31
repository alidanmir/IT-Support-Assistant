import re
from urllib.parse import urlsplit, urlunsplit


def _canonical_url(url):
    if not url:
        return None
    try:
        parts = urlsplit(url)
        return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, parts.query, ""))
    except ValueError:
        return None


def _document_key(item):
    return (item.get("document_id"), item.get("source_filename"), item.get("page_number"))


def validate_sources(sources, retrieved):
    """Keep only deduplicated sources retrieved during the current turn."""
    allowed_documents = {
        _document_key(item): item
        for item in retrieved or []
        if item.get("document_id") or item.get("source_filename")
    }
    allowed_urls = {_canonical_url(item.get("url")) for item in retrieved or []}
    valid = []
    seen = set()
    for source in sources or []:
        url = _canonical_url(source.get("url"))
        document_key = _document_key(source)
        is_valid = (url and url in allowed_urls) or document_key in allowed_documents
        if not is_valid:
            continue
        key = url or document_key
        if key in seen:
            continue
        seen.add(key)
        # Page, title and section metadata must come from the retrieved document.
        verified = allowed_documents.get(document_key) if not url else None
        valid.append({**(verified or source), "citation_valid": True})
    return valid


# Accept Oxford commas, ranges, and independent citations. A single parser is
# used for filtering and validating prose against the actual retrieved pages.
_POLICY_PAGES = re.compile(
    r"\b(IT-\d{3})\s*[,;·:]?\s*pages?\s+"
    r"(\d+(?:(?:\s*[-–—]\s*|\s*,\s*(?:and\s+)?|\s+and\s+)\d+)*)",
    re.I,
)


def _page_numbers(value):
    pages = set()
    for part in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", value, flags=re.I):
        numbers = [int(n) for n in re.findall(r"\d+", part)]
        if len(numbers) == 1 and 0 < numbers[0] <= 100:
            pages.add(numbers[0])
        elif len(numbers) == 2 and 0 < numbers[0] <= numbers[1] <= 100:
            pages.update(range(numbers[0], numbers[1] + 1))
    return pages


def cited_policy_pages(answer):
    return {(m.group(1).upper(), page) for m in _POLICY_PAGES.finditer(answer)
            for page in _page_numbers(m.group(2))}


def reconcile_policy_citations(answer, sources):
    """Remove unsupported page references; never invent a substitute source."""
    valid = {(str(item.get("policy_id") or item.get("document_id")).upper(),
              item.get("page_number")) for item in sources}
    def replace(match):
        policy = match.group(1).upper()
        requested = _page_numbers(match.group(2))
        found = sorted(page for page in requested if (policy, page) in valid)
        if set(found) == requested and found:
            return match.group(0)
        # A missing page is not evidence. Keep the limitation visible rather
        # than silently presenting the remaining pages as verification.
        missing = requested - set(found)
        if not found:
            return f"{policy}, page citation not verified"
        label = "page" if len(found) == 1 else "pages"
        return f"{policy}, {label} {', '.join(map(str, found))}" + (
            "; additional page citation not verified" if missing else ""
        )
    return _POLICY_PAGES.sub(replace, answer)
