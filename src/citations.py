import re
from urllib.parse import urlsplit, urlunsplit

_DISCUSSION_SEGMENTS = {"conversation", "conversations", "discussion", "discussions", "thread", "threads"}
_DISCUSSION_ID = re.compile(
    r"^(?:[0-9a-f]{12,}|[0-9]{6,}|[0-9a-f]{8}-[0-9a-f-]{8,})$", re.I,
)
_PUBLISHER_DOCUMENT_ID = re.compile(r"(?<![a-z0-9])([a-z]{1,4}\d{5,})(?![a-z0-9])", re.I)
_LOCALE_SEGMENT = re.compile(r"^[a-z]{2}(?:[-_][a-z]{2})?$", re.I)


def _canonical_url(url):
    if not url:
        return None
    try:
        parts = urlsplit(url)
        return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, parts.query, ""))
    except ValueError:
        return None


def _discussion_identity(url):
    """Return a stable identity only for discussion URLs with an explicit ID.

    Locale prefixes are intentionally ignored only after a discussion route has
    been identified. Slug-only pages and ordinary product pages remain distinct.
    """
    if not url:
        return None
    try:
        parts = urlsplit(url)
        segments = [segment for segment in parts.path.split("/") if segment]
        lowered = [segment.lower() for segment in segments]
        marker = next((index for index, segment in enumerate(lowered)
                       if segment in _DISCUSSION_SEGMENTS), None)
        if marker is None or marker + 1 >= len(segments):
            return None
        identifier = segments[-1]
        if not _DISCUSSION_ID.fullmatch(identifier):
            return None
        # A discussion ID is scoped to its host and route family. This prevents
        # unrelated pages from collapsing merely because they share a token.
        route = lowered[marker]
        return f"{parts.netloc.lower()}:{route}:{identifier.lower()}"
    except ValueError:
        return None


def _publisher_document_identity(url):
    """Return a host-scoped stable publisher document identity when explicit."""
    if not url:
        return None
    try:
        parts = urlsplit(url)
        segments = [segment for segment in parts.path.split("/") if segment]
        for segment in segments:
            match = _PUBLISHER_DOCUMENT_ID.search(segment)
            if not match:
                continue
            query = []
            for key, value in re.findall(r"(?:^|&)([^=&]+)=?([^&]*)", parts.query.lower()):
                if key not in {"lang", "language", "locale", "country", "region"}:
                    query.append((key, value))
            query_signature = "&".join(f"{key}={value}" for key, value in sorted(query))
            return f"{parts.netloc.lower()}:{match.group(1).lower()}:{query_signature}"
    except ValueError:
        return None
    return None


def _locale_rank(url):
    """Prefer English publisher URLs while retaining every alternate URL."""
    try:
        parts = urlsplit(url)
        locales = [segment.lower() for segment in parts.path.split("/")
                   if _LOCALE_SEGMENT.fullmatch(segment)]
    except (TypeError, ValueError):
        locales = []
    if any(locale == "en" or locale.startswith(("en-", "en_")) for locale in locales):
        return 0
    return 2 if locales else 1


def _source_key(item):
    url = item.get("url") if isinstance(item, dict) else None
    discussion = _discussion_identity(url)
    if discussion:
        return ("discussion", discussion)
    document = _publisher_document_identity(url)
    if document:
        return ("publisher_document", document)
    canonical = _canonical_url(url)
    if canonical:
        return ("url", canonical)
    return ("document", _document_key(item))


def deduplicate_sources(items):
    """Deduplicate exact URLs and supported equivalent publisher variants.

    An English accessible URL is preferred when available; equivalent locale
    URLs are kept as metadata so source rendering never loses original links.
    """
    unique = {}
    for item in items or []:
        if not isinstance(item, dict):
            continue
        key = _source_key(item)
        if key not in unique:
            unique[key] = {**item}
            continue
        existing = unique[key]
        alternate_urls = list(existing.get("alternate_urls", []))
        url = item.get("url")
        if url and _locale_rank(url) < _locale_rank(existing.get("url")):
            old_url = existing.get("url")
            existing.update({**item})
            if old_url and old_url != url and old_url not in alternate_urls:
                alternate_urls.append(old_url)
        if url and url != existing.get("url") and url not in alternate_urls:
            alternate_urls.append(url)
        if alternate_urls:
            existing["alternate_urls"] = alternate_urls
    return list(unique.values())


def _document_key(item):
    return (item.get("document_id"), item.get("source_filename"), item.get("page_number"))


def validate_sources(sources, retrieved):
    """Keep only deduplicated sources retrieved during the current turn."""
    retrieved = deduplicate_sources(retrieved)
    allowed_documents = {
        _document_key(item): item
        for item in retrieved or []
        if item.get("document_id") or item.get("source_filename")
    }
    allowed_sources = {_source_key(item): item for item in retrieved or []}
    valid = []
    seen = set()
    for source in sources or []:
        url = _canonical_url(source.get("url"))
        document_key = _document_key(source)
        source_key = _source_key(source)
        is_valid = source_key in allowed_sources or document_key in allowed_documents
        if not is_valid:
            continue
        key = source_key if url else ("document", document_key)
        if key in seen:
            continue
        seen.add(key)
        # Page, title and section metadata must come from the retrieved document.
        verified = allowed_documents.get(document_key) if not url else allowed_sources.get(source_key)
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
