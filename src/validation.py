"""Bounded, deterministic response checks for high-risk support claims."""
from __future__ import annotations

import re

from src.intent import classify_intent


def _evidence_text(evidence):
    return " ".join(
        str(item.get("text") or item.get("content") or "")
        for item in evidence or [] if isinstance(item, dict)
    )


def _has_positive_action(answer: str, action: str) -> bool:
    pattern = re.compile(rf"\b(?:install|update|flash|apply)\b.{{0,35}}\b{action}\b", re.I)
    for match in pattern.finditer(answer):
        prefix = answer[max(0, match.start() - 35):match.start()]
        if not re.search(r"(?:do not|don't|must not|never|without|before)\s*$", prefix, re.I):
            return True
    return False


def validate_response(question: str, answer: str, evidence=None, history=None) -> dict:
    """Return explainable validation findings; never acts as an auth boundary."""
    answer = str(answer or "")
    evidence = [item for item in (evidence or []) if isinstance(item, dict)]
    evidence_text = _evidence_text(evidence)
    intent = classify_intent(question, history)
    findings = []

    compatibility_question = bool(re.search(
        r"\b(?:compatib(?:ility|le)|work(?:s)?\s+with|connect(?:s|ed|ing)?(?:\s+to)?|"
        r"support(?:s)?\s+(?:two|dual|multiple|(?:an?\s+)?(?:external\s+)?(?:display(?:s)?|monitor(?:s)?|screen(?:s)?)))\b",
        question, re.I,
    ))

    policy_controls_firmware = bool(re.search(
        r"\b(?:unauthorized firmware|do not install firmware|firmware.*(?:approval|authorized))\b",
        evidence_text, re.I,
    ))
    if policy_controls_firmware and _has_positive_action(answer, "firmware"):
        findings.append({"code": "policy_contradiction", "severity": "material"})

    technical_only = not any(item in intent.intents for item in ("internal_policy", "mixed_internal_external", "policy_aware_troubleshooting"))
    policy_relevant_technical = bool(re.search(
        r"\b(?:firmware|driver|bios|update|install|approval|authorization|policy)\b", question, re.I,
    ))
    if (technical_only and not policy_relevant_technical
            and re.search(r"\b(?:company policy|unauthorized firmware|employee authorization)\b", answer, re.I)):
        findings.append({"code": "irrelevant_policy_warning", "severity": "material"})

    if "compatibility" in intent.intents and re.search(r"\b(?:compatible|supports|will work)\b", answer, re.I):
        identifiers = {value.replace("-", "").replace(" ", "").lower() for value in intent.entities.get("hardware", ())}
        cited_text = (answer + " " + evidence_text).replace("-", "").replace(" ", "").lower()
        if identifiers and not all(identifier in cited_text for identifier in identifiers):
            findings.append({"code": "unsupported_compatibility_claim", "severity": "material"})

    if compatibility_question and any(item.get("url") for item in evidence):
        # Use only public evidence here. Internal policy authority must not
        # make a weak manufacturer result look like compatibility proof.
        from src.routing import grade_evidence

        public_grade = grade_evidence(question, [item for item in evidence if item.get("url")])
        explicit_uncertainty = bool(re.search(
            r"\b(?:cannot confirm|can't confirm|not established|unresolved|uncertain|"
            r"insufficient evidence|not enough evidence|anecdotal only)\b",
            answer, re.I,
        ))
        if ((public_grade.get("authority", 0) < 0.65
             or public_grade.get("applicability", 0) < 0.65)
                and not explicit_uncertainty):
            findings.append({"code": "compatibility_not_established", "severity": "material"})

    if intent.primary == "current_external_technical" and re.search(r"\b(?:globally latest|is the latest|the latest version is)\b", answer, re.I):
        dated = bool(re.search(r"\b20\d{2}[-/]\d{1,2}[-/]\d{1,2}\b|\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\b", evidence_text, re.I))
        if not dated:
            findings.append({"code": "misleading_freshness_claim", "severity": "material"})

    source_refs = re.findall(r"\b(?:IT|SYN)-\d{3}\b|https?://[^\s)]+", answer, re.I)
    if source_refs and evidence:
        available = " ".join(
            str(item.get("policy_id") or item.get("document_id") or item.get("url") or "")
            for item in evidence
        ).lower()
        if any(reference.lower().rstrip(".,") not in available for reference in source_refs):
            findings.append({"code": "citation_not_grounded", "severity": "material"})

    return {
        "valid": not findings,
        "material_failure": any(item["severity"] == "material" for item in findings),
        "findings": findings,
        "intent": intent.primary,
    }
