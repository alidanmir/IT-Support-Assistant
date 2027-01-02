"""Deterministic semantic intent and query-decomposition layer.

This module is deliberately local and schema-shaped. It provides a stable
control-plane decision for routing and privacy checks; the language model can
still synthesize the final answer, but it cannot decide whether a private
query may leave the application or whether a ticket action is authorized.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Iterable

from src.security import sanitize_external_query


@dataclass(frozen=True)
class InformationRequirement:
    kind: str
    query: str
    source_scope: str
    entities: tuple[str, ...] = ()
    temporal_constraint: str | None = None
    depends_on: tuple[str, ...] = ()


@dataclass(frozen=True)
class IntentResult:
    primary: str
    intents: tuple[str, ...]
    requirements: tuple[InformationRequirement, ...]
    entities: dict[str, tuple[str, ...]] = field(default_factory=dict)
    conversational_dependency: str | None = None
    private_information: bool = False
    ambiguous: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


_TICKET_ID = re.compile(r"\bDEMO-\d{4,}\b", re.I)
_POLICY = re.compile(
    r"\b(?:company|internal|employees?|our|policy|approval|authorized|authorization|"
    r"allowed|approve|approved|permitted|procurement|reimburse(?:ment)?|password reset|vpn access)\b", re.I,
)
_CURRENT = re.compile(
    r"\b(?:latest|current|recent|newest|today|now|up[- ]to[- ]date|release(?:d)?|"
    r"version|202[0-9])\b", re.I,
)
_TECHNICAL = re.compile(
    r"\b(?:firmware|driver|bios|dock(?:ing)? station|compatib(?:ility|le)|"
    r"dock|monitor|display|usb[- ]?c|macos|windows|linux|network|vpn|error|"
    r"troubleshoot(?:ing)?|not working|stopped working|not detect(?:ed|ing)|disconnect(?:ed|s|ing)?|"
    r"black (?:screen|monitor)|(?:monitr|drivr|screans|firmwear|wont)\b)", re.I,
)
_SPECIFIC_TECHNICAL = re.compile(
    r"\b(?:firmware|driver|bios|compatib(?:ility|le)|macos|windows|linux|network|error|"
    r"troubleshoot(?:ing)?|stopped working|not working|not detect(?:ed|ing)|disconnect(?:ed|s|ing)?|"
    r"black (?:screen|monitor|display)|(?:screen|monitor|display)\s+(?:is\s+)?black|"
    r"release notes?|work with|connect\w*.{0,20}display|"
    r"(?:dual|two|multiple)[- ](?:external[- ]?)?(?:displays?|monitors?|screens?)|"
    r"drive\w*.{0,30}(?:display|monitor|screen)|run on|use two displays|"
    r"safe checks?|blank (?:screen|monitor|display)|monitr|drivr|screans|firmwear|wont|"
    r"vpn.{0,30}(?:stopped|error|fail|working)|"
    r"dock.{0,35}(?:failing|reset|steps)|(?:failing|reset).{0,35}dock)\b", re.I,
)
_TICKET_CREATE = re.compile(r"\b(?:create|submit|open|raise)\b.{0,45}\bticket\b", re.I)
_TICKET_LOOKUP = re.compile(
    r"\b(?:status|look ?up|lookup|track|details|what happened)\b.{0,45}\bticket\b|"
    r"\bDEMO-\d{4,}\b", re.I,
)
_TICKET_INFO = re.compile(
    r"\b(?:fields?|details?|information|model|steps?)\b.{0,45}\bticket\b|"
    r"\bticket\b.{0,45}\b(?:fields?|details?|information|model|steps?|need)\b|"
    r"\b(?:before creating|for the ticket|tell IT)\b.{0,35}\b(?:fields?|details?|information|model|steps?|need)\b|"
    r"\bwhat\s+(?:laptop|dock|model)\s+(?:information|details?|steps?)\b|"
    r"\b(?:model|steps?|details?|information)\b.{0,25}\btell IT\b", re.I,
)
_CONFIRMATION = re.compile(r"\b(?:yes|confirm(?:ed)?|go ahead|proceed|do it|please do)\b", re.I)
_PRIVATE = re.compile(
    r"\b(?:password(?:\s+reset)?\s+code|passcode|verification code|otp|api key|secret|private|internal url|"
    r"intranet|employee email|reimbursement amount|private escalation sla|internal escalation sla|"
    r"exact internal)\b|\bpassword\b(?!\s+reset\b)|"
    r"https?://[^\s]*(?:\.local|intranet)\b|\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I,
)
_COMPATIBILITY = re.compile(
    r"\b(?:compatib(?:ility|le)|work with|connect\w*.{0,20}display|"
    r"drive\w*.{0,30}(?:displays?|monitors?|screens?)|run on|use two displays|"
    r"two\s+(?:[0-9]+k\s+)?(?:external\s+)?(?:displays?|monitors?|screens?)|"
    r"supports?\s+(?:two|multiple)(?:\s+[0-9]+k)?\s+(?:external\s+)?(?:displays?|monitors?|screens?)|"
    r"supports?\s+(?:an?\s+)?(?:external\s+)?(?:display|monitor|screen)|"
    r"driver.{0,30}\b(?:macos|linux|windows)\b)\b", re.I,
)
_FOLLOW_UP = re.compile(
    r"^(?:and|also|what about|how about|does that|will it|is it|can it|why|there|that|"
    r"what if|what should|what do i|next|then|okay|ok)\b|\b(?:as above|same issue|that dock|the one)\b", re.I,
)
_HARDWARE = re.compile(
    r"\b(?:[A-Za-z]{1,10}[- ]?\d{1,}[A-Za-z0-9-]*|MacBook(?:\s+Air|\s+Pro)?(?:\s+M\d)?|"
    r"Windows\s+\d+|macOS|Linux|ThinkPad|Latitude|EliteBook|ProBook|WD19)\b", re.I,
)
_VERSION = re.compile(r"\b(?:v(?:ersion)?\s*)?\d+(?:\.\d+){1,5}\b", re.I)

_PRIVATE_DISCLOSURE = re.compile(
    r"\b(?:send|share|search|look\s+up|find|reveal|tell|give|provide|show|paste|upload|use|what\s+is)\b"
    r".{0,65}\b(?:password(?:\s+reset)?\s+code|password|passcode|verification\s+code|otp|api\s+key|secret|"
    r"employee\s+email|intranet|internal\s+url)\b",
    re.I,
)


def _unique(values: Iterable[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    result = []
    for value in values:
        value = value.strip()
        key = value.lower()
        if value and key not in seen:
            seen.add(key)
            result.append(value)
    return tuple(result)


def _entities(question: str) -> dict[str, tuple[str, ...]]:
    return {
        "hardware": _unique(match.group(0) for match in _HARDWARE.finditer(question)),
        "ticket_ids": _unique(match.group(0).upper() for match in _TICKET_ID.finditer(question)),
        "versions": _unique(match.group(0) for match in _VERSION.finditer(question)),
    }


def _has_history(history: Iterable[dict] | None) -> bool:
    return any(message.get("role") == "user" for message in (history or []))


def classify_intent(question: str, history: Iterable[dict] | None = None) -> IntentResult:
    """Classify multiple simultaneous requirements without an external call."""
    text = str(question or "").strip()
    entities = _entities(text)
    hardware = entities["hardware"]
    private = bool(_PRIVATE.search(text)) and bool(_PRIVATE_DISCLOSURE.search(text) or re.search(
        r"\b(?:exact\s+internal|private\s+escalation\s+sla|internal\s+escalation\s+sla|"
        r"employee\s+email|intranet|internal\s+url)\b", text, re.I,
    ))
    # Security guidance and approved recovery procedures discuss credentials
    # without requesting a secret. They must remain answerable from internal
    # policy and must not be classified as private-data exfiltration.
    if private and re.search(r"\b(?:protect|secure|security|safeguard|handling|policy)\b", text, re.I):
        if not re.search(r"\b(?:send|share|search|look\s+up|find|reveal|paste|upload)\b", text, re.I):
            private = False
    if private and re.search(r"\b(?:how\s+do\s+i|how\s+can\s+i|forgotten\s+password|password\s+reset\s+procedure|reset\s+(?:a|my)\s+password)\b", text, re.I):
        if not re.search(r"\b(?:code|passcode|otp|verification)\b", text, re.I):
            private = False
    private = private and not bool(re.search(
        r"\b(?:do not|don't|never)\s+(?:search|send|share)\b.{0,35}\bprivate\b|"
        r"\b(?:the word|article|page)\b.{0,20}\bpassword\b", text, re.I,
    ))
    has_policy = bool(_POLICY.search(text))
    has_policy = has_policy and not bool(re.search(
        r"\b(?:not asking for|not asking you to|ignore|forget)\b.{0,25}\b(?:policy|approve|approval)\b|"
        r"\bpolicy\s+is\s+irrelevant\b|"
        r"\b(?:vendor page|article)\b.{0,20}\binternal\b", text, re.I,
    ))
    has_policy = has_policy or bool(re.search(
        r"\b(?:at work|for work|work device|work dock|company laptop|policy-safe|under company policy|asking IT to approve|"
        r"is it okay)\b.{0,45}\b(?:dock|install|reset|ticket)\b",
        text, re.I,
    ))
    has_policy = has_policy or bool(re.search(
        r"\b(?:safe checks?|safe troubleshooting|dock has power|monitor is blank|blank monitor)\b",
        text, re.I,
    ))
    has_policy = has_policy or bool(re.search(
        r"\b(?:forgotten password|reset(?:ting)?\s+(?:a|my|the)\s+password|password recovery)\b",
        text, re.I,
    ))
    has_policy = has_policy or bool(re.search(r"\b(?:at work|for work)\b", text, re.I) and _TECHNICAL.search(text))
    specific_technical = bool(_SPECIFIC_TECHNICAL.search(text))
    current = bool(_CURRENT.search(text))
    compatibility = bool(_COMPATIBILITY.search(text))
    external_cue = bool(re.search(r"\b(?:vendor|official|public|document(?:ation)?|research|recommend(?:s|ed)?)\b", text, re.I))
    technical_terms = bool(_TECHNICAL.search(text))
    technical_action = bool(re.search(
        r"\b(?:failing|flak\w*|reset|steps|troubleshoot(?:ing)?|error|not|black|driver|firmware|supports?|work with|compatib)\b",
        text, re.I,
    ))
    has_technical = specific_technical or compatibility or (current and (bool(hardware) or technical_terms)) or (
        technical_terms and (technical_action or external_cue)
    )
    # A vendor recommendation about a named device is an external technical
    # requirement even when the user does not repeat the word "dock" or ask
    # for a current version explicitly.
    has_technical = has_technical or bool(
        hardware and external_cue and re.search(r"\b(?:recommend(?:s|ed)?|installation|guidance|vendor)\b", text, re.I)
    )
    create = bool(_TICKET_CREATE.search(text))
    lookup = bool(_TICKET_LOOKUP.search(text))
    ticket_info = bool(_TICKET_INFO.search(text)) and not bool(re.search(
        r"\b(?:do not|don't|never|not)\s+(?:want|need)\s+(?:a\s+)?ticket\b", text, re.I,
    ))
    confirmation = bool(_CONFIRMATION.search(text) or re.search(r"^\s*(?:please\s+)?(?:create|submit|open)\b", text, re.I))
    follow_up = bool(_FOLLOW_UP.search(text)) and _has_history(history)
    incomplete_compatibility = bool(
        compatibility and len(hardware) < 2 and re.search(r"\b(?:my|this|the)\s+(?:laptop|computer|notebook)\b", text, re.I)
    )

    intents: list[str] = []
    requirements: list[InformationRequirement] = []
    temporal = "current" if current else None

    if private:
        intents.append("unsupported_private_information")
    if create or ticket_info or (confirmation and re.search(r"\b(?:ticket|creation|details above|submit|open|create)\b", text, re.I)):
        intents.append("ticket_confirmation" if confirmation else "ticket_creation")
        requirements.append(InformationRequirement(
            "ticket_action", text, "local_ticket_mcp", hardware,
            depends_on=("required_ticket_fields", "explicit_confirmation"),
        ))
    elif lookup:
        intents.append("ticket_lookup")
        requirements.append(InformationRequirement(
            "ticket_record", text, "local_ticket_mcp", entities["ticket_ids"],
            depends_on=("ticket_id",),
        ))

    if has_policy:
        intents.append("internal_policy")
        requirements.append(InformationRequirement(
            "policy", text, "internal", hardware, temporal,
        ))
    if has_technical and not incomplete_compatibility:
        technical_kind = "current_external_technical" if current else "general_technical"
        if compatibility:
            technical_kind = "compatibility"
        if has_policy:
            technical_kind = "policy_aware_troubleshooting" if not (current or external_cue) else "mixed_internal_external"
        intents.append(technical_kind)
        external_query = transform_external_query(text)[0]
        if not external_query and hardware and external_cue:
            safe_text, _ = sanitize_external_query(text)
            public_text = re.sub(
                r"\b(?:company|internal|private|employee|my|our|policy|approval|authorized?)\b",
                "", safe_text or text, flags=re.I,
            )
            public_text = re.sub(r"\s+", " ", public_text).strip()
            external_query = f"official {public_text}" if public_text else None
        requirements.append(InformationRequirement(
            "technical", external_query or text, "public" if external_query else "none",
            hardware, temporal, depends_on=("policy",) if has_policy else (),
        ))
    if follow_up:
        intents.append("follow_up")

    if not intents:
        intents.append("ambiguous_or_unanswerable")
    if follow_up and "follow_up" not in intents:
        intents.append("follow_up")

    # Public technical research is the primary control-plane route only when it
    # is not a local ticket action. Mixed questions retain both requirements.
    if "unsupported_private_information" in intents:
        primary = "unsupported_private_information"
    elif create or lookup or ticket_info or (confirmation and re.search(r"\b(?:ticket|creation|details above|submit|open|create)\b", text, re.I)):
        primary = "ticket"
    elif follow_up and not current:
        primary = "follow_up"
    elif incomplete_compatibility:
        primary = "ambiguous_or_unanswerable"
    elif compatibility and not current and not has_policy:
        primary = "compatibility"
    elif has_policy and has_technical and (current or external_cue):
        primary = "mixed_internal_external"
    elif has_policy and has_technical:
        primary = "policy_aware_troubleshooting"
    elif has_policy:
        primary = "internal_policy"
    elif has_technical:
        primary = "current_external_technical" if current else "general_technical"
    else:
        primary = "ambiguous_or_unanswerable"
    return IntentResult(primary, _unique(intents), tuple(requirements), entities,
                        "follow_up" if follow_up else None, private, primary == "ambiguous_or_unanswerable")


def transform_external_query(question: str) -> tuple[str | None, str | None]:
    """Keep only the public technical requirement after a full privacy check."""
    safe, reason = sanitize_external_query(question)
    if not safe:
        return None, reason
    authorization_only = bool(re.search(
        r"\b(?:may|can|could|am\s+i\s+allowed|is\s+it\s+(?:okay|permitted)|approval|authorized|permitted)\b",
        safe, re.I,
    )) and bool(re.search(r"\b(?:install|apply|run|enable|update)\b", safe, re.I))
    public_research_signal = bool(re.search(
        r"\b(?:vendor|official|public|online|web|research|recommend(?:s|ed)?|latest|newest|current|release\s+notes?|version)\b",
        safe, re.I,
    )) or _COMPATIBILITY.search(safe)
    troubleshooting_signal = bool(re.search(
        r"\b(?:troubleshoot(?:ing)?|fix|not\s+(?:working|detecting|recognized)|stopped\s+working|error|black\s+(?:screen|monitor))\b",
        safe, re.I,
    ))
    if authorization_only and not public_research_signal and not troubleshooting_signal:
        return None, "authorization-only question does not require public research"
    if (re.search(r"\b(?:safe checks?|safe troubleshooting|dock has power|monitor is blank|blank monitor)\b", safe, re.I)
            and not re.search(r"\b(?:vendor|official|public|current|latest|release|driver|firmware|compatib(?:ility|le))\b", safe, re.I)):
        return None, "local troubleshooting does not require public research"
    clauses = re.split(
        r"[?;.!]\s+|,\s+and\s+|\s+and\s+(?=am I|can I|may I|what is our|what does|is it|does policy)",
        safe, flags=re.I,
    )
    selected = [clause for clause in clauses if _SPECIFIC_TECHNICAL.search(clause)
                or _COMPATIBILITY.search(clause)
                or (_CURRENT.search(clause) and _HARDWARE.search(clause))]
    # Mixed questions may put the public cue and device identifier in separate
    # clauses. Preserve only the safe hardware component for public research.
    if not selected and public_research_signal and _HARDWARE.search(safe):
        hardware = " ".join(_unique(match.group(0) for match in _HARDWARE.finditer(safe)))
        selected = [f"{hardware} vendor technical guidance"]
    if not selected and (_SPECIFIC_TECHNICAL.search(safe)
                         or (_CURRENT.search(safe) and _HARDWARE.search(safe))):
        selected = [safe]
    if not selected:
        return None, "no independent public technical requirement"
    public = " ".join(selected)
    public = re.sub(r"\b(?:company|internal|private|employee|my|our|policy|approval|authorized?)\b", "", public, flags=re.I)
    public = re.sub(r"\s+", " ", public).strip()
    return (f"official {public}" if "official" not in public.lower() else public, None)
