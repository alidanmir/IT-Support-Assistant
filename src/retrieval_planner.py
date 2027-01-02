"""Minimal retrieval planning without mandatory intent classification.

The planner describes information needs only. It cannot authorize tools,
disclose data, create tickets, or override the deterministic security gate.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Iterable

from src.security import is_private_disclosure_request, sanitize_external_query


@dataclass(frozen=True)
class PlannerRequirement:
    kind: str
    query: str
    source_scope: str


@dataclass(frozen=True)
class RetrievalPlan:
    internal_required: bool = False
    public_required: bool = False
    clarification_required: bool = False
    missing_information: tuple[str, ...] = ()
    internal_query: str | None = None
    public_query: str | None = None
    blocked: bool = False
    block_reason: str | None = None

    @property
    def requirements(self) -> tuple[PlannerRequirement, ...]:
        requirements = []
        if self.internal_required and self.internal_query:
            requirements.append(PlannerRequirement("internal_policy", self.internal_query, "internal"))
        if self.public_required and self.public_query:
            requirements.append(PlannerRequirement("public_research", self.public_query, "public"))
        return tuple(requirements)


class InvalidRetrievalPlan(ValueError):
    pass


def validate_retrieval_plan(value: Any) -> RetrievalPlan:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise InvalidRetrievalPlan("planner output is not valid JSON") from exc
    required = {
        "internal_required", "public_required", "clarification_required",
        "missing_information", "internal_query", "public_query",
    }
    if not isinstance(value, dict) or set(value) != required:
        raise InvalidRetrievalPlan("planner output does not match the minimal schema")
    if any(not isinstance(value[key], bool) for key in ("internal_required", "public_required", "clarification_required")):
        raise InvalidRetrievalPlan("planner booleans are invalid")
    if not isinstance(value["missing_information"], list) or any(not isinstance(item, str) for item in value["missing_information"]):
        raise InvalidRetrievalPlan("missing_information must be a string list")
    if value["internal_query"] is not None and not isinstance(value["internal_query"], str):
        raise InvalidRetrievalPlan("internal_query must be a string or null")
    if value["public_query"] is not None and not isinstance(value["public_query"], str):
        raise InvalidRetrievalPlan("public_query must be a string or null")
    if value["public_required"] and not value["public_query"]:
        raise InvalidRetrievalPlan("public retrieval requires a public query")
    if value["internal_required"] and not value["internal_query"]:
        raise InvalidRetrievalPlan("internal retrieval requires an internal query")
    return RetrievalPlan(
        internal_required=value["internal_required"],
        public_required=value["public_required"],
        clarification_required=value["clarification_required"],
        missing_information=tuple(dict.fromkeys(value["missing_information"])),
        internal_query=value["internal_query"],
        public_query=value["public_query"],
    )


_INTERNAL_CUES = re.compile(
    r"\b(?:company|internal|our|employee|policy|approval|approved|authorized|authorization|"
    r"allowed|permitted|buy|purchase|replacement|procurement|reimburse(?:ment)?|managed|endpoint|password reset|vpn access|safe checks?)\b",
    re.I,
)
_PUBLIC_CUES = re.compile(
    r"\b(?:latest|current|recent|newest|official(?:ly)?|vendor|public|online|web|research|"
    r"firmware|driver|bios|release notes?|compatib(?:ility|le)|technical documentation)\b",
    re.I,
)
_RECOMMENDATION_CUE = re.compile(r"\brecommend\w*\b", re.I)
_TECHNICAL_CUES = re.compile(
    r"\b(?:display(?:s)?|monitor(?:s)?|screen(?:s)?|dock(?:ing)?|usb[- ]?c|windows|macos|linux|python|terraform|network|error|"
    r"troubleshoot(?:ing)?|not working|not detect(?:ed|ing)|disconnect(?:ed|s|ing)?|"
    r"black screen|hardware|software|adapter|device|secure boot|firmware|driver|bios|"
    r"documentation|free-threaded|release notes?|rfc)\b",
    re.I,
)
_COMPATIBILITY_CUES = re.compile(
    r"\b(?:compatible|compatibility|work(?:s)? with|support(?:s)?|drive|"
    r"connect(?:s|ed|ing)?(?: to)?|pair(?:s|ed|ing)?(?: with)?|use(?:s|d)?(?: with)?)\b",
    re.I,
)
_HARDWARE_CUES = re.compile(
    r"\b(?:hardware|device|laptop|notebook|computer|dock(?:ing)? station|dock|"
    r"monitor(?:s)?|display(?:s)?|screen(?:s)?|adapter|hub|phone|tablet|"
    r"[a-z]{1,12}[- ]?\d{2,}[a-z0-9-]*)\b",
    re.I,
)
_TICKET_CUES = re.compile(r"\b(?:ticket|support request|DEMO-\d{4,})\b", re.I)
_AMBIGUOUS_CUES = re.compile(r"^(?:is it supported|will that be enough|can i use it|what about that|does it work)\??$", re.I)


def _history_has_referent(history: Iterable[dict] | None) -> bool:
    return any(message.get("role") in {"user", "assistant"} and message.get("content") for message in (history or []))


def _public_query(question: str) -> str | None:
    safe, _ = sanitize_external_query(question)
    if not safe:
        return None
    clauses = re.split(
        r"[?;.!]\s+|,\s+and\s+|\s+and\s+(?=am I|can I|may I|what is our|what does|is it|does policy)",
        safe,
        flags=re.I,
    )
    selected = [
        clause for clause in clauses
        if (_COMPATIBILITY_CUES.search(clause) and _HARDWARE_CUES.search(clause))
        or (_PUBLIC_CUES.search(clause) and (_TECHNICAL_CUES.search(clause) or _HARDWARE_CUES.search(clause)))
    ]
    if selected:
        safe = " ".join(selected)
    scrubbed = re.sub(
        r"\b(?:company|internal|private|employee|our|my|policy|approval|authorized|authorization)\b",
        "", safe, flags=re.I,
    )
    scrubbed = re.sub(r"\s+", " ", scrubbed).strip()
    return f"official {scrubbed}" if scrubbed and "official" not in scrubbed.lower() else scrubbed or None


def lightweight_retrieval_plan(question: str, history: Iterable[dict] | None = None) -> RetrievalPlan:
    """Plan source needs from the question without assigning an intent label."""
    text = str(question or "").strip()
    if is_private_disclosure_request(text):
        return RetrievalPlan(blocked=True, block_reason="private-information request")
    safe, reason = sanitize_external_query(text)
    if not safe and (_PUBLIC_CUES.search(text) or _TECHNICAL_CUES.search(text)):
        return RetrievalPlan(blocked=True, block_reason=reason or "external query rejected")
    if not text:
        return RetrievalPlan(clarification_required=True, missing_information=("question",))
    if _TICKET_CUES.search(text) and not _PUBLIC_CUES.search(text):
        return RetrievalPlan()
    if _AMBIGUOUS_CUES.match(text) or (len(text.split()) <= 4 and not _history_has_referent(history)):
        return RetrievalPlan(clarification_required=True, missing_information=("referent or exact question",))
    compatibility_missing = _COMPATIBILITY_CUES.search(text) and not re.search(
        r"\b(?:model|laptop|computer|device|dock|adapter|monitor|display|[A-Z][A-Za-z]+\s*\d{2,})\b", text,
    )
    if compatibility_missing:
        return RetrievalPlan(clarification_required=True, missing_information=("exact product or model",))
    internal = bool(_INTERNAL_CUES.search(text))
    technical = bool(_TECHNICAL_CUES.search(text))
    compatibility = bool(_COMPATIBILITY_CUES.search(text))
    named_hardware = bool(_HARDWARE_CUES.search(text))
    public = bool(_PUBLIC_CUES.search(text) and (technical or named_hardware))
    # Recommendation wording is public only when it is not a company-policy
    # request. This preserves local authorization questions while recognizing
    # natural manufacturer phrasing such as "What does Dell recommend?".
    public = public or bool(
        _RECOMMENDATION_CUE.search(text)
        and not _INTERNAL_CUES.search(text)
        and (technical or named_hardware)
    )
    # A hardware/software compatibility question is independently public even
    # when the user says only "support", "connect" or "work with". Product
    # names and natural-language plural forms must not be required to match a
    # single vendor-specific keyword.
    public = public or bool(compatibility and (technical or named_hardware))
    if _INTERNAL_CUES.search(text) and not _PUBLIC_CUES.search(text) and not _COMPATIBILITY_CUES.search(text):
        public = False
    return RetrievalPlan(
        internal_required=internal,
        public_required=public,
        internal_query=text if internal else None,
        public_query=_public_query(text) if public else None,
    )


class OpenAIRetrievalPlanner:
    """One optional structured planning call; never an execution authority."""

    SYSTEM_PROMPT = """Plan information retrieval for an enterprise IT support assistant.
Return only the minimal JSON object with exactly these fields:
internal_required, public_required, clarification_required, missing_information,
internal_query, public_query.

Set internal_required only when company policy or internal process is materially
needed. Set public_required only when current or external technical evidence is
actually needed. A technical entity alone is not a public-research requirement.
Set clarification_required when an essential product, referent or question is
missing. Queries must be privacy-safe. This plan cannot authorize tools, ticket
actions, disclosure, or policy exceptions; deterministic application controls
remain authoritative.
"""

    RESPONSE_SCHEMA = {
        "type": "object",
        "additionalProperties": False,
        "required": ["internal_required", "public_required", "clarification_required", "missing_information", "internal_query", "public_query"],
        "properties": {
            "internal_required": {"type": "boolean"},
            "public_required": {"type": "boolean"},
            "clarification_required": {"type": "boolean"},
            "missing_information": {"type": "array", "items": {"type": "string"}},
            "internal_query": {"type": ["string", "null"]},
            "public_query": {"type": ["string", "null"]},
        },
    }

    def __init__(self, client):
        self.client = client

    def plan(self, question: str, history: Iterable[dict] | None = None) -> RetrievalPlan:
        payload = json.dumps({
            "question": question,
            "history": [{"role": item.get("role"), "content": str(item.get("content", ""))[:400]} for item in (history or [])[-4:]],
        }, ensure_ascii=False)
        response = self.client.chat.completions.create(
            model=os.getenv("IT_SUPPORT_PLANNER_MODEL", "gpt-4.1-mini"),
            messages=[{"role": "system", "content": self.SYSTEM_PROMPT}, {"role": "user", "content": payload}],
            response_format={"type": "json_schema", "json_schema": {"name": "retrieval_plan", "strict": True, "schema": self.RESPONSE_SCHEMA}},
            max_tokens=220,
        )
        return validate_retrieval_plan(response.choices[0].message.content or "")


def plan_retrieval(question: str, history: Iterable[dict] | None = None, client=None) -> RetrievalPlan:
    """Use the optional provider planner, with a deterministic safe fallback."""
    baseline = lightweight_retrieval_plan(question, history)
    if baseline.blocked or not client or os.getenv("IT_SUPPORT_PLANNER_PROVIDER", "0").lower() not in {"1", "true", "yes"}:
        return baseline
    try:
        proposed = OpenAIRetrievalPlanner(client).plan(question, history)
        if baseline.blocked:
            return baseline
        return proposed
    except Exception:
        return baseline
