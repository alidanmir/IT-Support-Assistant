"""Conservative, provider-independent metadata and ranking for vendor evidence."""
import re
from datetime import UTC, date, datetime
from urllib.parse import parse_qs, urlparse

from pydantic import BaseModel, Field

from src.security import validate_public_url

MODEL = re.compile(r"\bWD(?:19|22|25)[A-Z0-9]*\b", re.I)
VERSION = re.compile(r"\b(?:firmware\s+)?version\s*[:\-]?\s*(\d{1,3}(?:\.\d{1,3}){2,5})\b", re.I)
RELEASE = re.compile(r"\brelease(?:d)?\s+(?:date\s*[:\-]?\s*|on\s+)?(\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]+\s+\d{4}|[A-Za-z]+\s+\d{1,2},?\s+\d{4})", re.I)
COMPATIBLE = re.compile(r"\b(?:compatible (?:systems|devices|models|docks)|supported (?:systems|devices|models|docks))\s*[:\-]?\s*([^\n.;]{1,300})", re.I)


class ExternalEvidence(BaseModel):
    version: str | None = None
    release_date: date | None = None
    supported_devices: list[str] = Field(default_factory=list)
    supported_os: list[str] = Field(default_factory=list)


def is_dell(url):
    if not validate_public_url(url):
        return False
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    return host == "dell.com" or host.endswith(".dell.com")


def source_key(url):
    parsed = urlparse(url)
    if is_dell(url) and re.search(r"/drivers/driversdetails/?$", parsed.path, re.I):
        params = {k.lower(): v for k, v in parse_qs(parsed.query).items()}
        if params.get("driverid"):
            return "dell-driver:" + params["driverid"][0].lower()
    return url


def metadata(item):
    content = str(item.get("content") or "")
    versions = list(VERSION.finditer(content))
    releases = list(RELEASE.finditer(content))
    version = versions[0] if len({m.group(1) for m in versions}) == 1 else None
    release = releases[0] if len({m.group(1) for m in releases}) == 1 else None
    day = None
    if release:
        for fmt in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y"):
            try:
                day = datetime.strptime(release.group(1), fmt).date()
                break
            except ValueError:
                continue
    if day and day > datetime.now(UTC).date():
        day = None
    support = COMPATIBLE.search(content)
    devices = sorted(set(m.group().upper() for m in MODEL.finditer(support.group(1)))) if support and not re.search(r"\b(?:not|except|exclude[ds]?)\b", support.group(1), re.I) else []
    os_section = re.search(r"\b(?:supported operating systems|compatible operating systems)\s*[:\-]?\s*([^\n.;]{1,200})", content, re.I)
    systems = sorted(set(re.findall(r"Windows\s+\d+|macOS|Linux|Ubuntu", os_section.group(1), re.I))) if os_section else []
    return ExternalEvidence(version=version.group(1) if version else None,
                            release_date=day, supported_devices=devices, supported_os=systems)


def rank_external_evidence(query, items):
    """Deduplicate by real vendor driver ID, retaining an original citation URL."""
    requested = {m.group().upper() for m in MODEL.finditer(query)}
    os_requested = {match.lower() for match in re.findall(r"Windows\s+\d+|macOS|Linux|Ubuntu", query, re.I)}
    ranked = []
    for pos, item in enumerate(items):
        url = item.get("url", "")
        if not validate_public_url(url):
            continue
        fields = metadata(item) if is_dell(url) else ExternalEvidence()
        compatible = bool(requested and requested <= set(fields.supported_devices)
                          and os_requested <= {value.lower() for value in fields.supported_os})
        verified = bool(compatible and fields.version and fields.release_date)
        rank = (verified, compatible, fields.release_date or date.min, bool(fields.version), -pos)
        ranked.append((rank, {**item, "release_metadata": fields.model_dump(mode="json"),
                              "explicit_compatibility": compatible}))
    output, seen = [], set()
    for _, item in sorted(ranked, key=lambda row: row[0], reverse=True):
        key = source_key(item["url"])
        if key not in seen:
            output.append(item)
            seen.add(key)
    return output


def is_dell_version_question(query):
    return bool(MODEL.search(query) and re.search(r"\bfirmware\b", query, re.I)
                and re.search(r"\b(latest|current|newest|version)\b", query, re.I)
                and not re.search(r"\b(guidance|instructions|troubleshoot|fix)\b", query, re.I))


def firmware_version_answer(query, items):
    """Never turn a search snippet into proof of an absolute latest release."""
    ranked = rank_external_evidence(query, items)
    verified = [item for item in ranked if item["explicit_compatibility"]
                and item["release_metadata"]["version"] and item["release_metadata"]["release_date"]]
    if not verified:
        return ("I could not verify the latest compatible firmware version from the retrieved Dell evidence. "
                "A package title or search snippet alone does not establish compatibility or the newest release. "
                "Check Dell’s official driver listing for your exact dock model and operating system.")
    best = verified[0]
    fields = best["release_metadata"]
    return (f"The newest **explicitly compatible dated release among the retrieved results** is "
            f"version **{fields['version']}**, dated **{fields['release_date']}**. "
            f"Source: {best['url']}. I could not establish that this is the absolute latest release "
            "for your exact configuration; confirm the model and operating system on Dell’s official driver listing.")
