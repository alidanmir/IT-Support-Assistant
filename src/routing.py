"""Deterministic corrective-RAG grading and routing guards."""
import re
from datetime import UTC, datetime

from src.security import sanitize_external_query


def freshness_score(documents, query, now=None, current_info_days=30, general_info_days=365):
    if not documents: return 0.0
    now = now or datetime.now(UTC)
    threshold = current_info_days if re.search(r"\b(current|latest|recent|today|now)\b", query, re.IGNORECASE) else general_info_days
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

def grade_evidence(query, results, now=None):
    terms = set(re.findall(r"[a-z0-9]+", query.lower()))
    relevance = max((len(terms & set(re.findall(r"[a-z0-9]+", str(r.get('text', '')).lower()))) / max(1, len(terms)) for r in results), default=0.0)
    completeness = min(1.0, len(results) / 3) if results else 0.0
    freshness = freshness_score(results, query, now=now)
    return {"relevance": round(relevance, 3), "completeness": round(completeness, 3), "freshness": freshness,
            "needs_web": relevance < .60 or completeness < .65 or freshness < .65,
            "needs_full_document": bool(results) and completeness < .65}

def should_use_web(grade, has_local_results):
    return not has_local_results or grade.get("needs_web", False) or grade.get("relevance", 0) < .60 or grade.get("completeness", 0) < .65 or grade.get("freshness", 0) < .65


FRESHNESS_TERMS = re.compile(r"\b(latest|current|recent|newest|today|now|up[- ]to[- ]date|202[0-9]|firmware version|release)\b", re.IGNORECASE)
PUBLIC_TECHNICAL_TERMS = re.compile(
    r"\b(firmware|driver|bios|dock(?:ing)? station|wd19|dell|lenovo|hp|microsoft|"
    r"macos|windows|linux|release notes|compatib(?:ility|le)|official)\b",
    re.IGNORECASE,
)
INTERNAL_TERMS = re.compile(
    r"\b(company|internal|our|employee|policy|approval|approved|vpn access|password reset|"
    r"ticket|procurement|reimbursement)\b",
    re.IGNORECASE,
)


def requires_corrective_rag(query: str) -> bool:
    """Return true for questions that need backend-enforced public research.

    Ordinary company-policy questions stay on the existing policy path. Public
    technical and freshness-sensitive questions are routed through local
    evidence grading before the model gets a chance to answer.
    """
    if not isinstance(query, str) or not query.strip() or INTERNAL_TERMS.search(query):
        return False
    if not FRESHNESS_TERMS.search(query) and re.search(
        r"\b(can i|may i|buy|purchase|replacement|reimburse|company policy|approved)\b",
        query,
        re.IGNORECASE,
    ):
        return False
    return bool(FRESHNESS_TERMS.search(query) or PUBLIC_TECHNICAL_TERMS.search(query))


def rewrite_external_query(query: str):
    """Create a short, privacy-safe public research query."""
    safe, reason = sanitize_external_query(query)
    if not safe:
        return None, reason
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
