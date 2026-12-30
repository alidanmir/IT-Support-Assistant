"""Deterministic corrective-RAG grading and routing guards."""
import re
from datetime import UTC, datetime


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

class ToolBudget:
    def __init__(self, maximum=3): self.maximum, self.calls = maximum, []
    def consume(self, name):
        if len(self.calls) >= self.maximum: raise RuntimeError("knowledge MCP tool-call budget exhausted")
        self.calls.append(name)
