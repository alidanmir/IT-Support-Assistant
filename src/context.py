"""Bound model context without deleting current-turn provenance or tool call pairs."""
import json
from collections import OrderedDict

from src.demo_limits import DemoLimitExceeded, estimate_tokens, truncate_tokens


def build_context_package(intent, local_results=None, public_results=None, grade=None, public_grade=None):
    """Create a bounded, provenance-preserving evidence package.

    Internal policy is a separate, higher-precedence channel. Public evidence
    cannot replace it; missing or conflicting evidence is represented explicitly
    so generation can qualify claims instead of silently filling gaps.
    """
    def rank(items, terms, *, external=False):
        unique = OrderedDict()
        for item in items or []:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or item.get("content") or "")
            key = (item.get("url"), item.get("document_id"), item.get("page_number"))
            if not any(key) or key == (None, None, None):
                key = ("text", text)
            overlap = sum(1 for term in terms if term in text.lower())
            score = overlap
            if item.get("policy_id"):
                score += 2
            if item.get("url"):
                score += 2 if external else 0
            if item.get("source_type") == "external":
                score += 1
            if external:
                score += {"official_exact": 5, "official_model_match": 4,
                          "official_related": 1, "community_anecdotal": -2}.get(
                              item.get("evidence_class"), 0
                          )
            previous = unique.get(key)
            if previous is None or score > previous[0] or (score == previous[0] and len(text) > len(str(previous[1].get("text") or previous[1].get("content") or ""))):
                unique[key] = (score, item)
        return [item for _, item in sorted(unique.values(), key=lambda value: (-value[0], str(value[1].get("url") or value[1].get("document_id") or "")))]

    requirement_text = " ".join(getattr(item, "query", "") for item in getattr(intent, "requirements", ()))
    terms = {term for term in requirement_text.lower().split() if len(term) > 2}
    requirements = [
        {"kind": getattr(item, "kind", "unknown"),
         "source_scope": getattr(item, "source_scope", "unknown"),
         "query": getattr(item, "query", "")}
        for item in getattr(intent, "requirements", ())
    ]

    internal = rank([item for item in (local_results or [])
                     if item.get("source_type") in {"internal_policy", "internal_document"}
                     or item.get("policy_id")], terms)[:6]
    external = rank([item for item in (public_results or []) if item.get("url")], terms, external=True)[:5]
    versions = {item.get("release_evidence", {}).get("version") for item in external
                if item.get("release_evidence", {}).get("version")}
    conflicts = ["multiple release versions were retrieved"] if len(versions) > 1 else []
    uncertainty = []
    if grade:
        for field in ("freshness", "authority", "applicability", "consistency"):
            if grade.get(field, 1) < 0.65:
                uncertainty.append(f"{field} is below the evidence threshold")
        if (grade.get("applicability", 1) < 0.65
                and any(
                    item.source_scope == "public"
                    for item in getattr(intent, "requirements", ())
                )):
            uncertainty.append(
                "exact product or generation compatibility is not established by the retrieved evidence"
            )
    if public_grade:
        for field in ("authority", "applicability", "consistency"):
            if public_grade.get(field, 1) < 0.65:
                uncertainty.append(f"public evidence {field} is below the evidence threshold")
        if public_grade.get("source_class") == "community":
            uncertainty.append("public evidence is community-reported and anecdotal")
        if public_grade.get("applicability", 1) < 0.65:
            uncertainty.append("no exact official source establishes the requested compatibility")
    if not external and any(item.source_scope == "public" for item in getattr(intent, "requirements", ())):
        uncertainty.append("public technical evidence is unavailable")
    return {
        "user_intent": getattr(intent, "primary", "unknown"),
        "requirements": [item["kind"] for item in requirements],
        "independent_requirements": requirements,
        "internal_policy": internal,
        "external_technical": external,
        "policy_precedence": "internal policy governs employee authorization",
        "conflicts": conflicts,
        "unknowns": uncertainty,
        "authorization_boundary": "public documentation cannot authorize employee actions",
    }


def prompt_tokens(messages, tools):
    # Count serialized messages and tool definitions, with protocol headroom.
    return estimate_tokens(json.dumps({"messages": messages, "tools": tools}, ensure_ascii=False)) + 128


def _turns(history):
    turns = []
    for message in history:
        if message.get("role") == "user":
            turns.append([])
        if turns and message.get("role") in {"user", "assistant"} and not message.get("tool_calls"):
            if isinstance(message.get("content"), str) and message["content"]:
                turns[-1].append({"role": message["role"], "content": message["content"]})
    return turns


def trim_history(history, *, token_limit, max_messages=40):
    """Choose the newest whole conversational turns; old retrieval is not replayed."""
    kept = []
    available = max(0, token_limit)
    for turn in reversed(_turns(history)):
        cost = estimate_tokens(json.dumps(turn, ensure_ascii=False)) + 8
        if len(turn) + len(kept) > max_messages or cost > available:
            break
        kept = turn + kept
        available -= cost
    return kept


def _compact_evidence(value, maximum):
    if isinstance(value, dict):
        return {
            key: truncate_tokens(item, maximum)
            if key in {"content", "text", "snippet", "body", "page_content", "description"}
            and isinstance(item, str)
            else _compact_evidence(item, maximum)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_compact_evidence(item, maximum) for item in value]
    return value


def fit_model_prompt(messages, history_count, *, max_input_tokens, tools):
    """Retain current user/tool exchanges; shrink only a model-facing evidence copy."""
    system = messages[:1]
    previous = messages[1:1 + history_count]
    current = messages[1 + history_count:]
    fixed = system + current
    for maximum in (None, 600, 300, 120, 40):
        if maximum is not None:
            fixed = []
            for message in system + current:
                if message.get("role") != "tool":
                    fixed.append(message)
                    continue
                try:
                    result = json.loads(message["content"])
                    content = json.dumps(_compact_evidence(result, maximum), ensure_ascii=False)
                except (TypeError, ValueError, KeyError):
                    content = truncate_tokens(str(message.get("content", "")), maximum)
                fixed.append({**message, "content": content})
        fixed_cost = prompt_tokens(fixed, tools)
        if fixed_cost > max_input_tokens:
            continue
        prior = trim_history(previous, token_limit=max_input_tokens - fixed_cost)
        fitted = fixed[:1] + prior + fixed[1:]
        while prompt_tokens(fitted, tools) > max_input_tokens and prior:
            # Drop the oldest complete turn, never an orphaned tool message.
            prior = prior[1:]
            while prior and prior[0]["role"] != "user":
                prior = prior[1:]
            fitted = fixed[:1] + prior + fixed[1:]
        if prompt_tokens(fitted, tools) <= max_input_tokens:
            return fitted
    raise DemoLimitExceeded("The current evidence is too large. Please ask a narrower question.")


def stored_turn(question, answer, ticket):
    """Keep human-facing memory and actual ticket identity, not retrieval payloads."""
    if ticket and ticket.get("ticket_id"):
        fact = {key: ticket[key] for key in (
            "ticket_id", "status", "laptop_model", "docking_station_model",
            "issue_description", "troubleshooting_steps",
        ) if key in ticket}
        answer += "\n\nTicket record: " + json.dumps(fact, ensure_ascii=False)
    return [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]
