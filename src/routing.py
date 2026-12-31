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
# A policy term is not itself a request for public technical facts. For mixed
# requests, require a separate technical clause without policy/approval wording.
POLICY_AUTHORITY = re.compile(
    r"\b(?:polic(?:y|ies)|IT-\d{3}|approval|approved|authorization|authorized|unauthori[sz]ed|"
    r"allowed|permitted|permission|bypass|circumvent|buy|purchase|reimburse(?:ment)?|"
    r"procurement|replacement|password reset|vpn access)\b", re.IGNORECASE,
)
PRIVATE_INFRASTRUCTURE = re.compile(
    r"\b(?:internal|company|our)\s+(?:vpn\s+)?(?:server|hostname|address|credentials|password)\b", re.I,
)
PUBLIC_RESEARCH_SIGNAL = re.compile(
    r"\b(?:how|what|which|find|check|search|latest|current|official|version|release notes|"
    r"troubleshoot(?:ing)?|fix|not (?:detecting|working|connecting|recognized)|stopped working|"
    r"disconnect(?:s|ed|ing)?|black (?:screen|monitor)|error)\b", re.I,
)


def _public_clauses(query):
    clauses = re.split(r"[?;.!]\s+|,\s+and\s+|\s+and\s+(?=am I|can I|may I|what is|what does|is it|how do I)", query, flags=re.I)
    return [clause for clause in clauses if not POLICY_AUTHORITY.search(clause)
            and PUBLIC_TECHNICAL_TERMS.search(clause) and PUBLIC_RESEARCH_SIGNAL.search(clause)]


def classify_query_intent(query: str) -> str:
    """Separate policy authority from permission to research public facts."""
    if not isinstance(query, str) or not query.strip():
        return "other"
    if TICKET_ACTION.search(query):
        return "ticket"
    if PRIVATE_INFRASTRUCTURE.search(query):
        return "private"
    if POLICY_AUTHORITY.search(query):
        return "mixed" if _public_clauses(query) else "internal_policy"
    if INTERNAL_TERMS.search(query):
        return "mixed" if _public_clauses(query) else "internal_policy"
    if PUBLIC_TECHNICAL_TERMS.search(query) or FRESHNESS_TERMS.search(query):
        return "public_technical"
    return "other"

def requires_corrective_rag(query: str) -> bool:
    """Identify public technical intent even in mixed technical/policy questions.

    Pure policy, private infrastructure and ticket actions remain local.
    A technical question with independent troubleshooting/current-product signals
    is not suppressed just because it also mentions company policy.
    """
    return classify_query_intent(query) in {"public_technical", "mixed"}

def rewrite_external_query(query: str):
    """Create a short, privacy-safe public research query."""
    safe, reason = sanitize_external_query(query)
    if not safe:
        return None, reason
    intent = classify_query_intent(query)
    if intent not in {"public_technical", "mixed"}:
        return None, "No independent public technical intent"
    # Never transmit the policy part of a mixed request. Check the entire input
    # for sensitive content first, then keep only independently technical clauses.
    if intent == "mixed":
        technical = _public_clauses(query)
        if not technical:
            return None, "No independent public technical clause"
        safe, reason = sanitize_external_query(" ".join(technical))
        if not safe:
            return None, reason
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
