"""Staged offline retrieval experiments isolated from the production index."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.retrieval import _fallback_embedding, load_documents, search_docs  # noqa: E402, I001


BASE_DIR = Path(__file__).resolve().parent.parent
DATASET = BASE_DIR / "data" / "evaluations" / "retrieval_eval.jsonl"
OUTPUT = BASE_DIR / "data" / "evaluations" / "retrieval_experiment_v2.json"
STOP = set("a an the my our i we you it is are was were how can could should do does did to of in on for and what".split())


def terms(value):
    return set(re.findall(r"[a-z0-9]+", str(value).lower())) - STOP


def chunks(text, size, overlap):
    words = str(text).split()
    step = max(1, size - overlap)
    return [" ".join(words[index:index + size]) for index in range(0, len(words), step)] or [str(text)]


def corpus_documents(documents, size=0, overlap=0):
    output = []
    for document in documents:
        text = document.get("content", "")
        pieces = chunks(text, size, overlap) if size else [text]
        for index, piece in enumerate(pieces):
            output.append({"document_id": document["document_id"], "chunk_id": f"{document['document_id']}:{index}",
                           "title": document.get("title", ""), "content": piece})
    return output


def bm25_rank(query, corpus):
    query_terms = terms(query)
    documents = [terms(item["title"] + " " + item["content"]) for item in corpus]
    frequencies = Counter(token for document in documents for token in document)
    ranked = []
    for item, document in zip(corpus, documents):
        score = sum(math.log(1 + len(corpus) / (1 + frequencies[token])) for token in query_terms & document)
        ranked.append((score, item["document_id"], item["chunk_id"]))
    return [document_id for _, document_id, _ in sorted(ranked, key=lambda row: (-row[0], row[2]))]


def dense_rank(query, corpus):
    query_vector = _fallback_embedding(query)
    ranked = []
    for item in corpus:
        vector = _fallback_embedding(item["title"] + " " + item["content"])
        score = sum(left * right for left, right in zip(query_vector, vector))
        ranked.append((score, item["document_id"], item["chunk_id"]))
    return [document_id for _, document_id, _ in sorted(ranked, key=lambda row: (-row[0], row[2]))]


def rrf_rank(query, corpus, constant=60):
    lexical = bm25_rank(query, corpus)
    dense = dense_rank(query, corpus)
    scores = Counter()
    for rank, document_id in enumerate(lexical, 1):
        scores[document_id] += 1 / (constant + rank)
    for rank, document_id in enumerate(dense, 1):
        scores[document_id] += 1 / (constant + rank)
    return [document_id for document_id, _ in scores.most_common()]


def unique_top(ranked, k=5):
    return list(dict.fromkeys(ranked))[:k]


def metric(ranked, relevant):
    relevant = set(relevant)
    top = unique_top(ranked)
    hits = [index for index, value in enumerate(top) if value in relevant]
    ideal = sum(1 / math.log2(index + 2) for index in range(min(len(relevant), 5))) or 1.0
    return {
        "recall": len(hits) / max(1, len(relevant)),
        "precision": len(hits) / 5,
        "mrr": 1 / (hits[0] + 1) if hits else 0.0,
        "ndcg": sum(1 / math.log2(index + 2) for index in hits) / ideal,
    }


def evaluate(rows, documents):
    configurations = {
        "bm25_document": corpus_documents(documents),
        "fixed_128_0": corpus_documents(documents, 128, 0),
        "fixed_256_10": corpus_documents(documents, 256, 25),
        "fixed_512_20": corpus_documents(documents, 512, 100),
    }
    aggregate = {name: [] for name in configurations}
    aggregate.update({"dense_hash": [], "rrf_bm25_dense": [], "current_index": []})
    latency = {name: [] for name in aggregate}
    for row in rows:
        for name, corpus in configurations.items():
            started = time.perf_counter()
            ranked = bm25_rank(row["query"], corpus)
            latency[name].append((time.perf_counter() - started) * 1000)
            aggregate[name].append(metric(ranked, row["relevant"]))
        for name, ranker in (("dense_hash", dense_rank), ("rrf_bm25_dense", rrf_rank)):
            started = time.perf_counter()
            ranked = ranker(row["query"], configurations["bm25_document"])
            latency[name].append((time.perf_counter() - started) * 1000)
            aggregate[name].append(metric(ranked, row["relevant"]))
        started = time.perf_counter()
        ranked = [item.get("document_id") for item in search_docs(row["query"], client=None, limit=5)]
        latency["current_index"].append((time.perf_counter() - started) * 1000)
        aggregate["current_index"].append(metric(ranked, row["relevant"]))

    summary = {}
    for name, values in aggregate.items():
        summary[name] = {
            f"{key}@5": round(sum(value[key] for value in values) / max(1, len(values)), 4)
            for key in ("recall", "precision", "mrr", "ndcg")
        }
        summary[name]["mean_latency_ms"] = round(sum(latency[name]) / max(1, len(latency[name])), 4)
        summary[name]["index_size_chars"] = sum(len(item["content"]) for item in configurations.get(name, configurations["bm25_document"]))
    summary["cross_encoder"] = {"status": "not_installed_in_evaluation_environment"}
    summary["local_embedding_models"] = {"status": "not_installed; fallback_hash_is_not_semantic"}
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
    result = {"dataset": str(args.dataset), "n": len(rows), "methods": evaluate(rows, load_documents())}
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["methods"], indent=2))


if __name__ == "__main__":
    main()
