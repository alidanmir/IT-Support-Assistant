def validate_sources(sources, retrieved):
    """Keep only sources whose identifying fields were retrieved this turn."""
    allowed = {(r.get("document_id"), r.get("source_filename"), r.get("url")) for r in retrieved}
    valid = []
    for source in sources or []:
        key = (source.get("document_id"), source.get("source_filename"), source.get("url"))
        if key in allowed:
            valid.append({**source, "citation_valid": True})
    return valid
