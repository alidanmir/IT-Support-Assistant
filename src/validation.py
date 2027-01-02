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
    action_pattern = re.compile(rf"\b(?:install|update|flash|apply)\b.{{0,35}}\b{action}\b", re.I)
    for match in action_pattern.finditer(answer):
        sentence_start = max(answer.rfind(".", 0, match.start()), answer.rfind("!", 0, match.start()), answer.rfind("?", 0, match.start())) + 1
        sentence_end = min((position for position in (
            answer.find(".", match.end()), answer.find("!", match.end()), answer.find("?", match.end()),
        ) if position >= 0), default=len(answer))
        sentence = answer[sentence_start:sentence_end]
        prefix = answer[sentence_start:match.start()]
        if not re.search(r"\b(?:you|users?|employees?)\s+(?:can|may|should|must|need to|are allowed to)\s+"
                         r"(?:go ahead and|proceed to|feel free to)?$|^(?:please\s+)?",
                         prefix.strip(), re.I):
            continue
        if re.search(r"\b(?:do not|don't|must not|never|cannot|can't|may not|not allowed|not permitted|"
                     r"prohibit\w*|without\s+(?:applicable\s+)?(?:it\s+)?(?:approval|authorization)|"
                     r"(?:only\s+)?(?:after|if|once|with)\s+.*?(?:approval|authorization)|"
                     r"approval\s+(?:is\s+)?required|authorized|approved|requires?\s+(?:it\s+)?"
                     r"(?:approval|authorization))\b", sentence, re.I):
            continue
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

    compatibility_claim = re.search(
        r"\b(?:compatible|supports?|will\s+work\s+(?:with|on)|works?\s+with|can\s+(?:drive|connect|support))\b",
        answer, re.I,
    )
    compatibility_question = compatibility_question or "compatibility" in intent.intents
    if "compatibility" in intent.intents and compatibility_claim:
        identifiers = {value.replace("-", "").replace(" ", "").lower() for value in intent.entities.get("hardware", ())}
        cited_text = (answer + " " + evidence_text).replace("-", "").replace(" ", "").lower()
        if identifiers and not all(identifier in cited_text for identifier in identifiers):
            findings.append({"code": "unsupported_compatibility_claim", "severity": "material"})

    if compatibility_question and compatibility_claim:
        # Use only public evidence here. Internal policy authority must not
        # make a weak manufacturer result look like compatibility proof.
        from src.routing import grade_evidence

        public_evidence = [item for item in evidence if item.get("url")]
        public_grade = grade_evidence(question, public_evidence) if public_evidence else {}
        explicit_uncertainty = bool(re.search(
            r"\b(?:cannot confirm|can't confirm|not established|unresolved|uncertain|"
            r"insufficient evidence|not enough evidence|anecdotal only)\b",
            answer, re.I,
        ))
        weak_public_evidence = (
            not public_evidence
            or public_grade.get("authority", 0) < 0.65
            or public_grade.get("applicability", 0) < 0.65
            or public_grade.get("missing_technical_identifiers", False)
        )
        if weak_public_evidence and not explicit_uncertainty:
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
