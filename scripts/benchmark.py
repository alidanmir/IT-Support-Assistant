#!/usr/bin/env python3
"""Reproducible comparison of local-only, always-web, and corrective RAG."""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.evaluation import evaluate_answer
from src.retrieval import ingest_documents, search_docs
from src.web import web_search


def _answer(question, results, approach, web_available=False):
    if not results:
        return "I could not verify that information from the available sources."
    snippets = [item.get("text") or item.get("content") or "" for item in results[:3]]
    if approach == "always_web" and not web_available:
        return "Public web research was not run in this offline pilot."
    citations = ", ".join(item.get("policy_id") or item.get("document_id", "source") for item in results[:3])
    return f"Based on sources {citations}: " + " ".join(snippets)


def _usage(answer, contexts):
    prompt = max(1, sum(len(text.split()) for text in contexts) + 40)
    completion = max(1, len(answer.split()))
    return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/evaluations/it_support_eval.jsonl")
    parser.add_argument("--output", default="data/evaluations/results.jsonl")
    parser.add_argument("--category")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--approaches", nargs="+", default=["traditional", "always_web", "agentic"])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--live-pilot", action="store_true", help="explicitly permit a small web pilot")
    args = parser.parse_args()
    if args.live_pilot and args.dry_run:
        parser.error("--live-pilot and --dry-run are mutually exclusive")
    ingest_documents()
    rows = [json.loads(line) for line in Path(args.input).read_text().splitlines() if line.strip()]
    if args.category:
        rows = [row for row in rows if row["category"] == args.category]
    if args.limit:
        rows = rows[:args.limit]
    config = {"offline": not args.live_pilot, "limit": args.limit, "input": args.input}
    with Path(args.output).open("w", encoding="utf-8") as out:
        for row in rows:
            for approach in args.approaches:
                started = time.perf_counter()
                local = search_docs(row["question"])
                contexts = [item.get("text", "") for item in local[:5]]
                web = []
                web_used = False
                if approach == "always_web":
                    if args.live_pilot:
                        web = web_search(row["question"]).get("results", [])
                        web_used = bool(web)
                    selected = web
                elif approach == "agentic":
                    selected = local
                    if local and float(local[0].get("similarity", 0)) < 0.20 and args.live_pilot:
                        web = web_search(row["question"]).get("results", [])
                        selected = local + web
                        web_used = bool(web)
                else:
                    selected = local
                answer = _answer(row["question"], selected, approach, bool(web))
                usage = _usage(answer, contexts)
                metrics = evaluate_answer(row["question"], answer, contexts, row, row.get("expected_route"))
                cost = round((usage["prompt_tokens"] * 0.40 + usage["completion_tokens"] * 1.60) / 1_000_000, 8)
                out.write(json.dumps({
                    "id": row["id"], "approach": approach, "question": row["question"],
                    "answer": answer, "contexts": selected[:5], "web_used": web_used,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                    "usage": usage, "estimated_cost_usd": cost, "metrics": metrics,
                    "config": config, "dry_run": args.dry_run,
                }, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows) * len(args.approaches)} comparison results to {args.output}")


if __name__ == "__main__":
    main()
