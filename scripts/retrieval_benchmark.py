"""Offline retrieval comparison for the small authored support corpus."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.retrieval import load_documents, search_docs  # noqa: E402, I001


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = BASE_DIR / "data" / "evaluations" / "retrieval_eval.jsonl"
DEFAULT_OUTPUT = BASE_DIR / "data" / "evaluations" / "retrieval_benchmark_results.json"
STOP = set("a an the my our i we you it is are was were how can could should do does did to of in on for and or with what".split())


def terms(value):
    return set(re.findall(r"[a-z0-9]+", str(value).lower())) - STOP


def lexical_rank(query, documents):
    query_terms = terms(query)
    ranked = []
    for document in documents:
        overlap = len(query_terms & terms(document.get("title", "") + " " + document.get("content", "")))
        score = overlap / max(1, len(query_terms))
        ranked.append((score, document["document_id"]))
    return [document_id for _, document_id in sorted(ranked, key=lambda item: (-item[0], item[1]))]


def metrics(ranked, relevant, k=5):
    relevant = set(relevant)
    top = list(dict.fromkeys(ranked))[:k]
    hits = [index for index, item in enumerate(top) if item in relevant]
    recall = len(hits) / max(1, len(relevant))
    precision = len(hits) / max(1, k)
    reciprocal = 1 / (hits[0] + 1) if hits else 0.0
    dcg = sum(1 / math.log2(index + 2) for index in hits)
    ideal_hits = min(len(relevant), k)
    ideal = sum(1 / math.log2(index + 2) for index in range(ideal_hits)) or 1.0
    return {"recall": recall, "precision": precision, "mrr": reciprocal, "ndcg": dcg / ideal}


def evaluate(dataset: Path):
    rows = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
    documents = load_documents()
    totals = {"lexical": [], "hybrid": []}
    details = []
    for row in rows:
        lexical = lexical_rank(row["query"], documents)
        hybrid = list(dict.fromkeys(item.get("document_id") for item in search_docs(
            row["query"], client=None, limit=5
        )))
        lexical_metrics = metrics(lexical, row["relevant"])
        hybrid_metrics = metrics(hybrid, row["relevant"])
        for approach, values in (("lexical", lexical_metrics), ("hybrid", hybrid_metrics)):
            totals[approach].append(values)
        details.append({"id": row["id"], "lexical": lexical_metrics, "hybrid": hybrid_metrics,
                        "lexical_top5": lexical[:5], "hybrid_top5": hybrid[:5]})

    summary = {"n": len(rows), "details": details}
    for approach, values in totals.items():
        summary[approach] = {
            f"{key}@5": round(sum(item[key] for item in values) / max(1, len(values)), 4)
            for key in ("recall", "precision", "mrr", "ndcg")
        }
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = evaluate(args.dataset)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "details"}, indent=2))


if __name__ == "__main__":
    main()
