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
