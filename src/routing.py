"""Deterministic corrective-RAG grading and routing guards."""
import re
from datetime import UTC, datetime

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

# Distinct device/version/platform identifiers matter even when generic
# troubleshooting guidance is relevant and recently updated.
_TECH_IDENTIFIERS = re.compile(
    r"\b(?:[a-z]{1,8}[- ]?\d{2,}[a-z0-9-]*|windows\s+\d+|macos|linux|dell|lenovo|hp|microsoft)\b",
    re.IGNORECASE,
)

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
    identifiers = {re.sub(r"[-\s]+", "", match.group().lower()) for match in _TECH_IDENTIFIERS.finditer(query)}
    evidence_text = " ".join(str(item.get("text") or item.get("content") or "") for item in results)
    evidence_ids = {re.sub(r"[-\s]+", "", match.group().lower()) for match in _TECH_IDENTIFIERS.finditer(evidence_text)}
    missing_identifiers = public_query and bool(identifiers - evidence_ids)
    if missing_identifiers:
        completeness = min(completeness, 0.5)
    needs_web = relevance < .60 or completeness < .65 or freshness < .65
    return {"relevance": round(relevance, 3), "completeness": round(completeness, 3), "freshness": freshness,
            "needs_web": needs_web, "needs_full_document": bool(results) and completeness < .65,
            "missing_technical_identifiers": missing_identifiers}

def should_use_web(grade, has_local_results):
    return not has_local_results or grade.get("needs_web", False) or grade.get("relevance", 0) < .60 or grade.get("completeness", 0) < .65 or grade.get("freshness", 0) < .65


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
    if re.search(r"\b(?:internal|company|our)\s+(?:vpn\s+)?(?:server|hostname|address|credentials|password)\b", query, re.I):
        return False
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
    public = bool(PUBLIC_TECHNICAL_TERMS.search(query))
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
    safe, reason = sanitize_external_query(query)
    if not safe:
        return None, reason
    # Never transmit the policy part of a mixed request. Check the entire input
    # for sensitive content first, then keep only independently technical clauses.
    if INTERNAL_TERMS.search(query) or POLICY_ONLY.search(query):
        clauses = re.split(r"[?;.!]\s+|,\s+and\s+|\s+and\s+(?=am I|can I|may I|what is our|what does|is it)", safe, flags=re.I)
        technical = [clause for clause in clauses if PUBLIC_TECHNICAL_TERMS.search(clause) and TECHNICAL_INTENT.search(clause)]
        if technical:
            safe = " ".join(technical)
        safe = re.sub(r"\b(?:company|internal|private|employee|my|our)\b", "", safe, flags=re.I)
        safe = re.sub(r"\s+", " ", safe).strip()
    # Keep the public query focused and make the source requirement explicit.
    safe = re.sub(r"\b(latest|current|recent|newest)\b", "latest", safe, flags=re.IGNORECASE)
    if "official" not in safe.lower():
        safe = f"official {safe}"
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
