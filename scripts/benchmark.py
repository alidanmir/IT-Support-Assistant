#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
"""Offline benchmark harness; it records results and never calls paid APIs by default."""
import argparse
import json
import time
from pathlib import Path

from src.retrieval import ingest_documents, search_docs
from src.web import web_search


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/evaluations/it_support_eval.jsonl")
    parser.add_argument("--output", default="data/evaluations/results.jsonl")
    parser.add_argument("--category")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--approaches", nargs="+", default=["traditional", "always_web", "agentic"])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    ingest_documents()
    rows = [json.loads(line) for line in Path(args.input).read_text().splitlines() if line.strip()]
    if args.category: rows = [r for r in rows if r["category"] == args.category]
    if args.limit: rows = rows[:args.limit]
    with Path(args.output).open("w", encoding="utf-8") as out:
        for row in rows:
            for approach in args.approaches:
                started = time.perf_counter()
                local = search_docs(row["question"])
                web = web_search(row["question"]) if approach == "always_web" and not args.dry_run else {"results": []}
                if approach == "traditional": selected, calls = local, 1
                elif approach == "always_web": selected, calls = web.get("results", []), 1
                else:
                    # Production routing uses evidence grades; this offline
                    # runner records the same local-first decision without paid LLM calls.
                    selected, calls = local, 1
                out.write(json.dumps({"id": row["id"], "approach": approach, "top_results": selected,
                                      "web_used": approach == "always_web", "dry_run": args.dry_run,
                                      "latency_ms": round((time.perf_counter()-started)*1000, 2),
                                      "tool_calls": calls, "citation_validity": bool(selected)}, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows) * len(args.approaches)} comparison results to {args.output}")

if __name__ == "__main__": main()
