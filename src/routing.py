"""Deterministic corrective-RAG grading and routing guards."""
import re
from datetime import UTC, datetime

from src.intent import IntentResult, classify_intent, transform_external_query
from src.security import sanitize_external_query


def freshness_score(documents, query, now=None, current_info_days=30, general_info_days=365):
    if not documents: return 0.0
    now = now or datetime.now(UTC)
    threshold = current_info_days if re.search(r"\b(current|latest|recent|today|now|updates?|updated|release|firmware version)\b", query, re.IGNORECASE) else general_info_days
    scores = []
    for doc in documents:
        value = doc.get("last_updated")
        if not value or value == "unknown": scores.append(0.2); continue
        try:
            date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if date.tzinfo is None: date = date.replace(tzinfo=UTC)
            age = max(0, (now - date.astimezone(UTC)).total_seconds() / 86400)
            scores.append(1.0 if age <= threshold else 0.65 if age <= threshold * 2 else 0.35 if age <= threshold * 4 else 0.1)
        except (ValueError, TypeError): scores.append(0.2)
    return round(max(scores), 3)

_STOP_WORDS = set("a an the my our i we you it is are was were how can could should do does did to of in on for and or with after before not this that what which me fix help".split())

def _terms(value):
    return set(re.findall(r"[a-z0-9]+", str(value).lower())) - _STOP_WORDS


def _source_authority(item, query=""):
    source_type = str(item.get("source_type", "")).lower()
    url = str(item.get("url", "")).lower()
    if source_type in {"internal_policy", "internal_document"}:
        return 1.0, "internal"
    if "/community/" in url or "forum" in url or "reddit" in url:
        return 0.25, "community"
    if "publisher_page" in str(item.get("evidence_origin", "")).lower():
        return 1.0, "publisher_page"
    if any(domain in url for domain in ("dell.com", "microsoft.com", "apple.com", "lenovo.com", "hp.com")):
        return 0.65, "publisher_excerpt"
    if _hostname_matches_query_brand(url, query):
        return 0.65, "publisher_excerpt"
    if url:
        return 0.35, "external_page"
    if source_type == "synthetic_demo":
        return 0.45, "synthetic_demo"
    return 0.2, "search_excerpt"


def _hostname_matches_query_brand(url, query):
    """Recognize a likely manufacturer-owned host without a vendor allowlist."""
    from urllib.parse import urlparse

    host = (urlparse(str(url)).hostname or "").lower()
    labels = {label for label in host.split(".") if len(label) >= 3}
    generic = {
        "www", "support", "help", "docs", "community", "forum", "download",
        "official", "store", "shop", "product", "products", "service",
    }
    query_words = {
        word.lower() for word in re.findall(r"\b[A-Za-z][A-Za-z0-9-]{2,}\b", str(query))
    } - generic
    return bool(labels & query_words)


def _applicability_score(query, results):
    identifiers = _specific_identifiers(query)
    if not identifiers or not requires_corrective_rag(query):
        return 1.0
    found_union = set()
    for item in results:
        text = str(item.get("title", "")) + " " + str(item.get("text") or item.get("content") or "")
        found = _specific_identifiers(text)
        found_union.update(found)
    if identifiers <= found_union:
        return 1.0
    return 0.35 if identifiers & found_union else 0.0

# Distinct device/version/platform identifiers matter even when generic
# troubleshooting guidance is relevant and recently updated.
_TECH_IDENTIFIERS = re.compile(
    r"\b(?:[a-z]{1,12}[- ]?\d{2,}[a-z0-9-]*|"
    r"(?:gen(?:eration)?|mk|series)\s*\d+|windows\s+\d+|macos|linux|dell|lenovo|hp|microsoft)\b",
    re.IGNORECASE,
)
_GENERIC_IDENTIFIERS = {"dell", "lenovo", "hp", "microsoft", "windows", "macos", "linux"}


def _specific_identifiers(value):
    return {
        re.sub(r"[-\s]+", "", match.group().lower())
        for match in _TECH_IDENTIFIERS.finditer(value)
        if match.group().lower() not in _GENERIC_IDENTIFIERS
    }

def grade_evidence(query, results, now=None):
    terms = _terms(query)
    texts = [_terms(item.get("text") or item.get("content") or "") for item in results]
    covered = set().union(*texts) if texts else set()
    overlaps = [len(terms & words) for words in texts]
    maximum = max(overlaps, default=0)
    relevance = maximum / max(1, len(terms))
    completeness = len(terms & covered) / max(1, len(terms))
    # An unrelated fresh policy must not make stale technical documentation
    # appear current. Assess the strongest matching evidence only.
    supporting = [item for item, overlap in zip(results, overlaps) if overlap and overlap == maximum]
    freshness = freshness_score(supporting, query, now=now)
    # A generic PDF cannot establish model/OS-specific update guidance.
    # Do not let repetition or page count stand in for technical coverage.
    public_query = requires_corrective_rag(query)
    identifiers = _specific_identifiers(query)
    evidence_text = " ".join(str(item.get("text") or item.get("content") or "") for item in results)
    evidence_ids = _specific_identifiers(evidence_text)
    missing_identifiers = public_query and bool(identifiers - evidence_ids)
    if missing_identifiers:
        completeness = min(completeness, 0.5)
    authority_rows = [_source_authority(item, query) for item in supporting or results]
    authority = max((score for score, _ in authority_rows), default=0.0)
    source_class = next((label for score, label in authority_rows if score == authority), "none")
    applicability = _applicability_score(query, results)
    release_versions = {
        str(item.get("release_evidence", {}).get("version"))
        for item in results if item.get("release_evidence", {}).get("version")
    }
    consistency = 0.65 if len(release_versions) > 1 else 1.0
    needs_web = relevance < .60 or completeness < .65 or freshness < .65
    if public_query and (authority < .45 or applicability < .65):
        needs_web = True
    return {"relevance": round(relevance, 3), "completeness": round(completeness, 3), "freshness": freshness,
            "needs_web": needs_web, "needs_full_document": bool(results) and completeness < .65,
            "missing_technical_identifiers": missing_identifiers,
            "authority": round(authority, 3), "applicability": round(applicability, 3),
            "consistency": round(consistency, 3), "source_class": source_class}

def should_use_web(grade, has_local_results):
    return not has_local_results or grade.get("needs_web", False) or grade.get("relevance", 0) < .60 or grade.get("completeness", 0) < .65 or grade.get("freshness", 0) < .65


def external_information_required(intent: IntentResult, query: str, history=None) -> bool:
    """Decide whether public evidence is required after intent classification.

    This is deliberately separate from classification. It requires an explicit
    public technical requirement, or a named-device vendor/current request;
    ambiguity, private-data requests, local ticket actions, and policy-only
    questions stay out of external retrieval.
    """
    if intent.primary in {"unsupported_private_information", "ambiguous_or_unanswerable", "ticket"}:
        return False
    if intent.conversational_dependency == "follow_up" and not any(
        item.source_scope == "public" for item in intent.requirements
    ):
        return False
    public_requirement = any(item.source_scope == "public" for item in intent.requirements)
    if not public_requirement:
        return False
    policy_only = bool(re.search(
        r"\b(?:company|internal)\s+policy\b|\bunder\s+(?:company|internal)\s+policy\b|"
        r"\bwithout\s+IT\s+approval\b|\bwhat\s+does\s+(?:the|our)\s+policy\b",
        query, re.I,
    ))
    external_cue = bool(re.search(
        r"\b(?:vendor|official|public|online|web|research|current|latest|newest|release)\b",
        query, re.I,
    ))
    compatibility_signal = bool(re.search(
        r"\b(?:compatib(?:ility|le)|work(?:s)?\s+with|connect(?:s|ed|ing)?(?:\s+to)?|"
        r"support(?:s)?\s+(?:two|dual|multiple|(?:an?\s+)?(?:external\s+)?(?:display(?:s)?|monitor(?:s)?|screen(?:s)?)))\b",
        query, re.I,
    ))
    # A compatibility requirement is independently public even when the same
    # sentence also asks for internal authorization and never says "web" or
    # "vendor". Policy evidence cannot satisfy a device-compatibility claim.
    return not policy_only or external_cue or (public_requirement and compatibility_signal)


FRESHNESS_TERMS = re.compile(r"\b(latest|current|recent|newest|today|now|up[- ]to[- ]date|202[0-9]|firmware version|release)\b", re.IGNORECASE)
PUBLIC_TECHNICAL_TERMS = re.compile(
    r"\b(firmware|drivers?|bios|dock(?:ing)? station|wd19|dell|lenovo|hp|microsoft|"
    r"macos|windows|linux|release notes|compatib(?:ility|le)|official)\b",
    re.IGNORECASE,
)
INTERNAL_TERMS = re.compile(
    r"\b(company|internal|our|employee|policy|approval|approved|vpn access|password reset|"
    r"ticket|procurement|reimbursement)\b",
    re.IGNORECASE,
)


TECHNICAL_INTENT = re.compile(
    r"\b(firmware|drivers?|bios|release notes|compatib(?:ility|le)|update[ds]?|troubleshoot(?:ing)?|fix|"
    r"not (?:detecting|working|connecting|recognized)|stopped working|disconnect(?:s|ed|ing)?|"
    r"black (?:screen|monitor)|error|latest|current|official)\b", re.IGNORECASE,
)
TICKET_ACTION = re.compile(
    r"\b(?:status (?:of|for)|look up|lookup|check|track)\b.{0,35}\bticket\b|"
    r"\b(?:create|submit|open|confirm)\b.{0,30}\bticket\b|\bDEMO-\d+\b",
    re.IGNORECASE,
)
POLICY_ONLY = re.compile(
    r"\b(?:buy|purchase|reimburse(?:ment)?|procurement|replacement|approval|approved|allowed|"
    r"permitted|policy|password reset|vpn access)\b", re.IGNORECASE,
)

def requires_corrective_rag(query: str) -> bool:
    """Identify public technical intent even in mixed technical/policy questions.

    Pure policy, private infrastructure and ticket actions remain local.
    A technical question with independent troubleshooting/current-product signals
    is not suppressed just because it also mentions company policy.
    """
    if not isinstance(query, str) or not query.strip() or TICKET_ACTION.search(query):
        return False
    classified = classify_intent(query)
    if classified.primary in {"ticket", "ticket_creation", "ticket_lookup",
                              "ticket_confirmation", "unsupported_private_information",
                              "ambiguous_or_unanswerable"}:
        return False
    if re.search(r"\b(?:internal|company|our)\s+(?:vpn\s+)?(?:server|hostname|address|credentials|password)\b", query, re.I):
        return False
    if external_information_required(classified, query):
        return True
    # Authorization or policy wording is not itself a public research request.
    # A mixed question remains eligible when it independently asks for current
    # product information or describes a technical symptom.
    policy_intent = bool(re.search(
        r"\b(?:company policy|internal policy|policy|approval|allowed|permitted|authorization)\b",
        query, re.I,
    ))
    independent_technical = bool(re.search(
        r"\b(?:latest|newest|release notes|firmware version|compatibility|"
        r"troubleshoot(?:ing)?|how (?:can|do|to) (?:i )?fix|not (?:detecting|working|connecting|recognized)|"
        r"stopped working|black (?:screen|monitor)|error)\b", query, re.I,
    ))
    if policy_intent and not independent_technical:
        return False
    # A follow-up that only reports completed or unattempted checks isn't a
    # request for research. The agent can continue the existing ticket flow.
    if re.search(r"\b(?:already|haven't|have not|i tried|i restarted)\b", query, re.I) and not independent_technical:
        return False
    public = any(requirement.source_scope == "public" for requirement in classified.requirements)
    technical = bool(TECHNICAL_INTENT.search(query))
    # Freshness language alone in an internal-policy question is not a
    # request for current public technical guidance.
    if INTERNAL_TERMS.search(query) or POLICY_ONLY.search(query):
        specific = bool(re.search(r"\b(firmware|drivers?|bios|release notes|compatib(?:ility|le)|"
                                  r"update[ds]?|troubleshoot(?:ing)?|fix|not detecting|not working|"
                                  r"stopped working|disconnect(?:s|ed|ing)?|black (?:screen|monitor)|error)\b", query, re.I))
        return public and specific
    if public and technical:
        return True
    return bool(public or FRESHNESS_TERMS.search(query))

def rewrite_external_query(query: str):
    """Create a short, privacy-safe public research query."""
    safe, reason = transform_external_query(query)
    if not safe:
        # Preserve the existing sanitizer's explicit reason for callers and
        # tracing; no transformed query may bypass this check.
        _, sanitize_reason = sanitize_external_query(query)
        return None, sanitize_reason or reason
    # Never transmit the policy part of a mixed request. Check the entire input
    # for sensitive content first, then keep only independently technical clauses.
    # transform_external_query has already removed the policy requirement;
    # retain a final deterministic scrub for defense in depth.
    safe = re.sub(r"\b(?:company|internal|private|employee|my|our)\b", "", safe, flags=re.I)
    safe = re.sub(r"\s+", " ", safe).strip()
    # Keep the public query focused and make the source requirement explicit.
    safe = re.sub(r"\b(latest|current|recent|newest)\b", "latest", safe, flags=re.IGNORECASE)
    if "official" not in safe.lower():
        safe = f"official {safe}"
    if re.search(
        r"\b(?:compatib(?:ility|le)|work(?:s)?\s+with|connect(?:s|ed|ing)?(?:\s+to)?|"
        r"support(?:s)?\s+(?:two|dual|multiple|(?:an?\s+)?(?:external\s+)?(?:display(?:s)?|monitor(?:s)?|screen(?:s)?)))\b",
        safe, re.I,
    ):
        safe = f"{safe} product specifications compatibility technical documentation"
    return safe, None

class ToolBudget:
    def __init__(self, maximum=3): self.maximum, self.calls = maximum, []
    def consume(self, name):
        if len(self.calls) >= self.maximum: raise RuntimeError("knowledge MCP tool-call budget exhausted")
        self.calls.append(name)


def ticket_collection_turn(question, history):
    """Only suppress research during a pending ticket-detail/consent exchange.

    An independent question remains eligible for corrective retrieval. Older
    completed tickets do not make every subsequent message a ticket turn.
    """
    if TICKET_ACTION.search(question):
        return True
    if "?" in question or re.search(r"\b(?:how|what|why|which|can|should|could)\b", question[:35], re.I):
        return False
    turns = [m for m in history if m.get("role") in {"user", "assistant"} and m.get("content")]
    if not turns or turns[-1]["role"] != "assistant":
        return False
    previous = str(turns[-1]["content"])
    if re.search(r"Ticket record:|\b(?:ticket .* (?:created|is currently|duplicate)|ticket ID is DEMO-)\b", previous, re.I):
        return False
    active = any(TICKET_ACTION.search(str(m["content"])) for m in turns[-6:] if m["role"] == "user")
    asking = bool(re.search(r"\b(?:confirm|provide|tell me|share|need|what|which|please)\b", previous, re.I))
    details = bool(re.search(r"\b(?:ticket|laptop|docking station|troubleshooting|model|issue)\b", previous, re.I))
    return active and asking and details
