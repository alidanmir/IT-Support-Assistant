"""Produce a conservative pre-approval budget plan; never makes provider calls."""
from __future__ import annotations

import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
OUTPUT = BASE_DIR / "data" / "evaluations" / "v2" / "budget_plan.json"


def main():
    input_price = 0.40  # USD / 1M tokens; configured gpt-4.1-mini estimate
    output_price = 1.60
    generations = 50 * 2  # V1/V2, one generation per live case
    multi_turn_generations = 20 * 4 * 2  # four turns, V1/V2
    repeat_generations = 3 * 3 * 2  # three difficult cases repeated three times
    total_generations = generations + multi_turn_generations + repeat_generations
    input_tokens = total_generations * 1500
    output_tokens = total_generations * 500
    generation_cost = input_tokens / 1_000_000 * input_price + output_tokens / 1_000_000 * output_price
    plan = {
        "currency": "USD",
        "maximum_authorized_budget": 5.00,
        "provider_execution": "not_run",
        "assumptions": {
            "model": "gpt-4.1-mini",
            "input_price_per_million": input_price,
            "output_price_per_million": output_price,
            "average_input_tokens_per_generation": 1500,
            "average_output_tokens_per_generation": 500,
            "judge_and_tavily_rates": "must be confirmed from active account rate cards before execution",
        },
        "call_plan": {
            "live_v1_v2_generations": generations,
            "multi_turn_v1_v2_generations": multi_turn_generations,
            "repeatability_generations": repeat_generations,
            "estimated_total_generations": total_generations,
            "embedding_calls": "0 in offline pilot; local model availability must be checked before any live run",
            "routing_calls": "0 paid calls for deterministic V1/V2 control-plane comparison",
            "tavily_searches": "up to 1 per public retrieval decision; count and account allowance must be confirmed",
            "deepeval_judge_calls": "8 metrics over selected pilot cases; do not run until separately budgeted",
        },
        "token_estimate": {"input_tokens": input_tokens, "output_tokens": output_tokens, "total_tokens": input_tokens + output_tokens},
        "estimated_generation_cost_usd": round(generation_cost, 4),
        "recommended_execution": [
            "Run a 6-case representative pilot first.",
            "Measure actual input/output tokens, Tavily calls, latency, and judge behavior.",
            "Recompute the remaining budget from measured pilot consumption.",
            "Stop before the explicit US$5 ceiling; application estimates are not billing caps.",
        ],
        "approval_required_for": ["OpenAI generation", "Tavily search", "DeepEval judge calls", "LangSmith trace upload"],
    }
    OUTPUT.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(plan, indent=2))


if __name__ == "__main__":
    main()
