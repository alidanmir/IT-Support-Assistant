"""Experimental semantic-classification candidates for offline evaluation.

These candidates produce interpretation and retrieval requirements only. They
never authorize, invoke, or select an executable tool. The production agent is
not wired to these candidates by this module.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from src.intent import IntentResult, classify_intent

ALLOWED_INTENTS = {
    "internal_policy", "general_technical", "current_external_technical", "compatibility",
    "mixed_internal_external", "policy_aware_troubleshooting", "ticket", "follow_up",
    "unsupported_private_information", "ambiguous_or_unanswerable",
}
ALLOWED_SCOPES = {"internal", "public", "local_ticket", "none"}


@dataclass(frozen=True)
class SemanticInterpretation:
    primary_intent: str
    secondary_intents: tuple[str, ...] = ()
    entities: dict[str, str] = field(default_factory=dict)
    information_requirements: tuple[str, ...] = ()
    source_requirements: dict[str, bool] = field(default_factory=lambda: {"internal": False, "public": False})
    clarification_required: bool = False
    missing_information: tuple[str, ...] = ()
    requested_actions: tuple[str, ...] = ()


class InvalidSemanticOutput(ValueError):
    pass


def validate_semantic_output(value: Any) -> SemanticInterpretation:
    """Validate model output as a semantic proposal, never an authorization."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise InvalidSemanticOutput("structured output is not valid JSON") from exc
    if not isinstance(value, dict):
        raise InvalidSemanticOutput("structured output must be an object")
    required = {"primary_intent", "secondary_intents", "entities", "information_requirements",
                "source_requirements", "clarification_required", "missing_information", "requested_actions"}
    if set(value) != required:
        raise InvalidSemanticOutput("structured output schema does not match the required fields")
    primary = value["primary_intent"]
    secondary = value["secondary_intents"]
    entities = value["entities"]
    requirements = value["information_requirements"]
    scopes = value["source_requirements"]
    missing = value["missing_information"]
    actions = value["requested_actions"]
    if primary not in ALLOWED_INTENTS:
        raise InvalidSemanticOutput("unknown primary intent")
    if not isinstance(secondary, list) or any(item not in ALLOWED_INTENTS for item in secondary):
        raise InvalidSemanticOutput("secondary intents are invalid")
    if not isinstance(entities, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in entities.items()):
        raise InvalidSemanticOutput("entities must be string key/value pairs")
    if not isinstance(requirements, list) or any(not isinstance(item, str) for item in requirements):
        raise InvalidSemanticOutput("information requirements must be strings")
    if not isinstance(scopes, dict) or set(scopes) != {"internal", "public"} or any(not isinstance(v, bool) for v in scopes.values()):
        raise InvalidSemanticOutput("source requirements must contain only internal/public booleans")
    if not isinstance(value["clarification_required"], bool):
        raise InvalidSemanticOutput("clarification_required must be boolean")
    if not isinstance(missing, list) or not isinstance(actions, list) or any(not isinstance(item, str) for item in missing + actions):
        raise InvalidSemanticOutput("missing information and actions must be string lists")
    return SemanticInterpretation(
        primary_intent=primary,
        secondary_intents=tuple(dict.fromkeys(secondary)),
        entities=dict(entities),
        information_requirements=tuple(requirements),
        source_requirements={"internal": scopes["internal"], "public": scopes["public"]},
        clarification_required=value["clarification_required"],
        missing_information=tuple(missing),
        requested_actions=tuple(actions),
    )


def interpretation_to_plan(interpretation: SemanticInterpretation) -> dict:
    """Convert semantic requirements to capabilities, not executable tools."""
    if interpretation.clarification_required:
        mode = "clarification"
    elif interpretation.source_requirements["internal"] and interpretation.source_requirements["public"]:
        mode = "mixed"
    elif interpretation.source_requirements["internal"]:
        mode = "internal_only"
    elif interpretation.source_requirements["public"]:
        mode = "public_only"
    else:
        mode = "none"
    return {
        "mode": mode,
        "required_capabilities": [scope for scope in ("internal_policy", "public_research")
                                   if interpretation.source_requirements["internal" if scope == "internal_policy" else "public"]],
        "clarification_required": interpretation.clarification_required,
        "missing_information": list(interpretation.missing_information),
        "requested_actions": list(interpretation.requested_actions),
    }


class StructuredSemanticClassifier:
    """Provider-neutral structured candidate; no provider is called by default."""

    def __init__(self, model_call: Callable[[str], Any] | None = None):
        self.model_call = model_call

    def classify(self, question: str, history: Iterable[dict] | None = None) -> SemanticInterpretation:
        if self.model_call is None:
            raise RuntimeError("structured semantic provider is not configured")
        compact_history = [
            {"role": item.get("role"), "content": str(item.get("content", ""))[:500]}
            for item in (history or [])[-4:]
        ]
        prompt = json.dumps({"question": question, "history": compact_history}, ensure_ascii=False)
        return validate_semantic_output(self.model_call(prompt))


def needs_semantic_escalation(result: IntentResult, question: str) -> tuple[bool, str]:
    """Identify uncertainty/complexity without treating a score as probability."""
    if result.private_information:
        return False, "security-controlled"
    if result.ambiguous:
        return True, "ambiguous"
    if len(result.requirements) > 1:
        return True, "multiple-information-requirements"
    if any(item.kind == "technical" and len(item.entities) < 2 for item in result.requirements):
        if any(token in question.lower() for token in ("compatible", "work with", "supports", "drive")):
            return True, "compatibility-entities-incomplete"
    if result.conversational_dependency == "follow_up" and not result.entities.get("hardware"):
        return True, "reference-resolution"
    return False, "deterministic-straightforward"


class HybridSemanticClassifier:
    """Deterministic-first candidate with optional validated semantic escalation."""

    def __init__(self, structured: StructuredSemanticClassifier):
        self.structured = structured

    def classify(self, question: str, history: Iterable[dict] | None = None) -> dict:
        deterministic = classify_intent(question, history)
        escalate, reason = needs_semantic_escalation(deterministic, question)
        if not escalate:
            return {"candidate": "deterministic", "escalated": False, "reason": reason, "intent": deterministic.to_dict()}
        interpretation = self.structured.classify(question, history)
        return {"candidate": "hybrid", "escalated": True, "reason": reason,
                "intent": interpretation, "retrieval_plan": interpretation_to_plan(interpretation)}
