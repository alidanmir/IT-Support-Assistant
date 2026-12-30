#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
"""Offline benchmark harness; it records results and never calls paid APIs by default."""
import argparse, json, time
from pathlib import Path
from src.retrieval import search_docs, ingest_documents

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/evaluations/it_support_eval.jsonl")
    parser.add_argument("--output", default="data/evaluations/results.jsonl")
    parser.add_argument("--category")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    ingest_documents()
    rows = [json.loads(line) for line in Path(args.input).read_text().splitlines() if line.strip()]
    if args.category: rows = [r for r in rows if r["category"] == args.category]
    if args.limit: rows = rows[:args.limit]
    with Path(args.output).open("w", encoding="utf-8") as out:
        for row in rows:
            started = time.perf_counter(); results = search_docs(row["question"])
            out.write(json.dumps({"id": row["id"], "approach": "local_only_rag", "top_results": results,
                                  "latency_ms": round((time.perf_counter()-started)*1000, 2),
                                  "tool_calls": 1}, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows)} offline results to {args.output}")

if __name__ == "__main__": main()
