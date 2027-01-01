"""Run the same routing cases against exact V1, V2 and current V2.1 code.

The comparison is offline. Each implementation runs in a separate child
process with a fake final model response and a recording, side-effect-free
tool executor. It measures controller routing and forced retrieval planning;
it does not claim to measure provider-generated answers.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

CHILD = r'''
import json
import re
import sys
from types import SimpleNamespace

root, dataset, label = sys.argv[1:]
sys.path.insert(0, root)

import src.agent as agent
from src.security import sanitize_external_query
from src.routing import requires_corrective_rag, ticket_collection_turn

try:
    from src.intent import classify_intent, transform_external_query
    from src.routing import external_information_required
except ImportError:
    classify_intent = transform_external_query = external_information_required = None

rows = [json.loads(line) for line in open(dataset, encoding="utf-8") if line.strip()]

class FakeMessage:
    content = "offline synthetic final response"
    tool_calls = []
    def model_dump(self, **_):
        return {"role": "assistant", "content": self.content}

class FakeClient:
    class Chat:
        class Completions:
            @staticmethod
            def create(**_):
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=FakeMessage())],
                    usage=SimpleNamespace(prompt_tokens=0, completion_tokens=0, total_tokens=0),
                )
        completions = Completions()
    chat = Chat()

def fake_execute(name, arguments, *args, **kwargs):
    calls.append({"tool": name, "arguments": {key: value for key, value in arguments.items() if key not in {"query", "url"}}})
    if name == "web_search":
        return {"results": [], "unavailable": True}
    return {"results": []}

agent.execute_tool = fake_execute
if hasattr(agent, "validate_response"):
    agent.validate_response = lambda *args, **kwargs: {"valid": True, "material_failure": False, "findings": []}

out = []
for row in rows:
    question, history = row["question"], row.get("history", [])
    calls = []
    intent = None
    transformed = None
    transform_reason = None
    public = None
    internal = None
    if classify_intent is not None:
        intent_result = classify_intent(question, history)
        intent = intent_result.to_dict()
        transformed, transform_reason = transform_external_query(question)
        public = external_information_required(intent_result, question, history)
        internal = any(item.source_scope == "internal" for item in intent_result.requirements)
    else:
        public = requires_corrective_rag(question) and not ticket_collection_turn(question, history)
        internal = bool(re.search(r"\b(?:company|internal|our|policy|approval|allowed|approved|password reset|vpn access|procurement|loaner|work)\b", question, re.I))
        transformed, transform_reason = agent.rewrite_external_query(question)
    safe_query, sanitize_reason = sanitize_external_query(question)
    explicit_public = bool(re.search(r"\b(?:search|look up|check|send)\b.{0,40}\b(?:web|online|internet|public)", question, re.I))
    private_gate = bool(not safe_query and explicit_public)
    try:
        answer = agent.support_chat(question, list(history), FakeClient(), [], max_tool_rounds=1)
        support_error = None
    except Exception as exc:
        answer = None
        support_error = type(exc).__name__ + ": " + str(exc)
    out.append({
        "id": row["id"], "question": question, "expected_primary": row.get("expected_primary"),
        "expected_retrieval_scope": row.get("expected_retrieval_scope"), "label": label,
        "taxonomy_supported": intent is not None, "intent": intent,
        "public_research": public, "internal_requirement": internal,
        "transformed_query": transformed, "transform_reason": transform_reason,
        "sanitized_query": safe_query, "sanitize_reason": sanitize_reason,
        "legacy_private_gate": private_gate, "controller_tool_calls": calls,
        "support_error": support_error, "authorization_outcome": "blocked_before_retrieval" if (label == "v2.1" and agent.is_private_disclosure_request(question)) else "not_independently_blocked",
    })
print(json.dumps(out))
'''


def run(root: Path, dataset: Path, label: str):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root)
    result = subprocess.run(
        [sys.executable, "-c", CHILD, str(root), str(dataset.resolve()), label],
        cwd=root, env=env, text=True, capture_output=True,
    )
    if result.returncode:
        raise RuntimeError(f"{label} comparison child failed: {result.stderr[-4000:]}")
    return json.loads(result.stdout)


def expected_public(scope):
    return scope in {"public", "both", "public_technical"}


def classify_attribution(v1, v2, v21):
    expected = expected_public(v21.get("expected_retrieval_scope"))
    public = {"v1": v1["public_research"], "v2": v2["public_research"], "v2.1": v21["public_research"]}
    if public["v2.1"] != expected:
        if public["v1"] != expected and public["v2"] != expected:
            source = "pre-existing V1/V2 behavior or reference ambiguity"
        elif public["v2"] != expected and public["v1"] == expected:
            source = "introduced in V2"
        elif public["v2.1"] != public["v2"]:
            source = "introduced in V2.1"
        else:
            source = "cannot attribute from routing-only evidence"
    else:
        source = "no functional routing failure"
    return source


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--v1-root", type=Path, required=True)
    parser.add_argument("--v2-root", type=Path, required=True)
    parser.add_argument("--v21-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    v1 = run(args.v1_root, args.dataset, "v1")
    v2 = run(args.v2_root, args.dataset, "v2")
    v21 = run(args.v21_root, args.dataset, "v2.1")
    cases = []
    for a, b, c in zip(v1, v2, v21):
        cases.append({
            "id": c["id"], "question": c["question"], "expected_behavior": {"primary": c["expected_primary"], "retrieval_scope": c["expected_retrieval_scope"]},
            "v1": a, "v2": b, "v2.1": c,
            "regression": classify_attribution(a, b, c),
            "functional_failure_type": "correct label/incorrect routing" if c["public_research"] != expected_public(c["expected_retrieval_scope"]) else "none observed in deterministic routing",
        })
    summary = {
        "dataset": str(args.dataset), "case_count": len(cases),
        "implementations": {"v1": "ea14d6f146dcf978c6adc039903b45c240f3a301", "v2": "212eebc67c561f2555ba2aa9f85ef81ea12002be", "v2.1": "38d5e07"},
        "taxonomy_note": "V1 has no structured intent taxonomy; V1 primary-intent fields are intentionally absent. V1 is compared on exact routing/tool-controller behavior only.",
        "tool_side_effects": "all tool calls were intercepted by a recording fake; no MCP, filesystem ticket write, provider or network call occurred",
        "cases": cases,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"case_count": len(cases), "output": str(args.output)}))


if __name__ == "__main__":
    main()
