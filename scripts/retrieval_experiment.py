#!/usr/bin/env python3
"""Offline, page-level retrieval evaluation; never calls a provider."""
import argparse
import csv
import json
import math
import re
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from itertools import product
from pathlib import Path
from statistics import mean

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.retrieval import _chunks, _fallback_embedding, _lexical_score, load_documents
from src.routing import classify_query_intent, grade_evidence, rewrite_external_query

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = datetime(2026, 12, 31, tzinfo=UTC)
BASE = ("fallback_dense", 900, 120, 5)
THRESHOLDS = (.60, .65, .65)


def load_cases():
    with (ROOT / "evaluation/optimization_cases.tsv").open() as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    counts = Counter()
    for row in rows:
        counts[row["category"]] += 1
        # Interleave the holdout within each category, fixed before evaluation.
        row["split"] = "holdout" if counts[row["category"]] % 5 in {2, 4} else "train"
        row["qrels"] = set(row["pages"].split(",")) - {"-"}
    return rows


def page_key(item):
    return item["document_id"] + (f":{item['page_number']}" if item.get("page_number") else "")


def tokenize(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def build_index(docs, size, overlap):
    rows = []
    for doc in docs:
        for page in doc.get("pages") or [{"content": doc["content"]}]:
            for chunk in _chunks(page["content"], size, overlap):
                rows.append({**{k: doc.get(k) for k in ("document_id", "policy_id", "last_updated", "source_filename")},
                             "page_number": page.get("page_number"), "section": page.get("section"), "text": chunk})
    tokens = [Counter(tokenize(r["text"])) for r in rows]
    df = Counter(term for terms in tokens for term in terms)
    vectors = np.array([_fallback_embedding(r["text"]) for r in rows])
    vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1)
    return rows, tokens, df, vectors


def rank(index, query, method, k, reranker=None):
    rows, tokens, df, vectors = index
    q = np.array(_fallback_embedding(query))
    dense = vectors @ (q / max(1, np.linalg.norm(q)))
    lengths = [sum(t.values()) for t in tokens]
    average = mean(lengths)
    keywords = set(tokenize(query))
    bm25 = [sum(math.log(1 + (len(rows) - df[t] + .5) / (df[t] + .5))
                * counts[t] * 2.5 / (counts[t] + 1.5 * (.25 + .75 * length / average))
                for t in keywords if counts[t]) for counts, length in zip(tokens, lengths)]
    def order(scores):
        return sorted(range(len(rows)), key=lambda i: (-scores[i], i))
    if method == "hybrid_rrf":
        score = [0.] * len(rows)
        for ranked in (order(dense), order(bm25)):
            for pos, i in enumerate(ranked, 1):
                score[i] += 1 / (60 + pos)
    elif method == "bm25":
        score = bm25
    elif method == "sqlite_lexical":
        score = [_lexical_score(query, r["text"]) for r in rows]
    else:
        score = dense
    ranking = order(score)
    if reranker is not None:
        shortlist = ranking[:min(20, len(ranking))]
        values = reranker.predict([(query, rows[i]["text"]) for i in shortlist])
        ranking = [i for _, i in sorted(zip(values, shortlist), key=lambda pair: -float(pair[0]))]
    return [rows[i] for i in ranking[:k]]


def expand(question, results, docs):
    """Replay the forced prefetch expansion decision, without MCP or model calls."""
    grade = grade_evidence(question, results, now=REFERENCE)
    intent = classify_query_intent(question)
    explicit = re.search(r"\bIT-00[123]\b", question, re.I)
    firmware = intent == "internal_policy" and bool(re.search(r"\bfirmware\b", question, re.I))
    target = ("IT-001", 2) if firmware and (not explicit or explicit.group().upper() == "IT-001") else (
        (explicit.group().upper(), None) if explicit and intent == "internal_policy" else None)
    missing = target and (target[1] is None or not any(
        r["document_id"] == target[0] and r["page_number"] == target[1]
        and (not firmware or "unauthorized firmware" in r["text"].lower()) for r in results))
    first = results[0]["document_id"] if results else None
    first_pages = {r["page_number"] for r in results if r["document_id"] == first and r["page_number"]}
    if missing or (results and grade["needs_full_document"] and len(first_pages) <= 1):
        doc_id = target[0] if missing else first
        doc = next((d for d in docs if d["document_id"] == doc_id), None)
        if doc:
            return results + [{**doc, "text": p["content"], "page_number": p.get("page_number")}
                              for p in doc.get("pages") or [{"content": doc["content"]}]], 1
    return results, 0


def predicted_web(question, grade, thresholds):
    safe, _ = rewrite_external_query(question)
    return bool(safe and (grade["missing_technical_identifiers"] or any(
        grade[name] < threshold for name, threshold in zip(("relevance", "completeness", "freshness"), thresholds))))


def evaluate(cases, docs, index, method, k, reranker=None):
    records = []
    for case in cases:
        start = time.perf_counter()
        results = rank(index, case["question"], method, k, reranker)
        ranked = list(dict.fromkeys(page_key(r) for r in results))
        qrels = case["qrels"]
        hits = qrels & set(ranked)
        expanded, calls = expand(case["question"], results, docs)
        grade = grade_evidence(case["question"], expanded, now=REFERENCE)
        web = predicted_web(case["question"], grade, THRESHOLDS)
        records.append({"id": case["id"], "category": case["category"], "split": case["split"],
                        "question": case["question"], "expected_web": case["route"] == "web",
                        "web": web, "grade": grade, "pages": ranked, "recall": len(hits) / len(qrels) if qrels else None,
                        "precision": len(hits) / len(ranked) if qrels else None,
                        "mrr": next((1 / i for i, p in enumerate(ranked, 1) if p in qrels), 0) if qrels else None,
                        "expanded_recall": len(qrels & {page_key(r) for r in expanded}) / len(qrels) if qrels else None,
                        "simulated_tool_calls": 1 + calls + int(web),
                        "latency_ms": (time.perf_counter() - start) * 1000,
                        "context_words": sum(len(r["text"].split()) for r in expanded),
                        "estimated_context_tokens": sum(math.ceil(len(r["text"]) / 4) for r in expanded)})
    return records


def summarize(records):
    return {**{key: round(mean(r[key] for r in records if r[key] is not None), 4)
               for key in ("recall", "precision", "mrr", "expanded_recall", "latency_ms", "context_words", "estimated_context_tokens", "simulated_tool_calls")
               if any(r[key] is not None for r in records)},
            "n": len(records), "routing_accuracy": round(mean(r["web"] == r["expected_web"] for r in records), 4),
            "unnecessary_web": sum(r["web"] and not r["expected_web"] for r in records),
            "missed_web": sum(not r["web"] and r["expected_web"] for r in records)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-only", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mlflow", action="store_true", help="Optional local tracking only; install MLflow separately")
    parser.add_argument("--cross-encoder", type=Path, help="Explicit local model directory, no downloads")
    args = parser.parse_args()
    cases, docs = load_cases(), load_documents()
    train = [c for c in cases if c["split"] == "train"]
    holdout = [c for c in cases if c["split"] == "holdout"]
    configs = [BASE] if args.baseline_only else list(product(
        ("fallback_dense", "sqlite_lexical", "bm25", "hybrid_rrf"),
        (600, 900, 1200), (0, 120), (3, 5, 8)))
    scores = []
    indexes = {}
    for config in configs:
        method, size, overlap, k = config
        if (size, overlap) not in indexes:
            indexes[size, overlap] = build_index(docs, size, overlap)
        records = evaluate(train, docs, indexes[size, overlap], method, k)
        scores.append({"config": config, "train": summarize(records)})
    finalist = max(scores, key=lambda r: (r["train"]["recall"], r["train"]["mrr"], r["train"]["precision"], -r["config"][3]))
    report = {"reference_date": str(REFERENCE.date()), "corpus_documents": len(docs),
              "train_cases": len(train), "holdout_cases": len(holdout), "scores": scores,
              "baseline": {}, "finalist": {}, "provider_calls": 0,
              "provider_tokens": None, "provider_cost_usd": 0, "answer_metrics": None}
    for label, config in (("baseline", BASE), ("finalist", finalist["config"])):
        method, size, overlap, k = config
        index = build_index(docs, size, overlap)
        train_rows = evaluate(train, docs, index, method, k)
        test_rows = evaluate(holdout, docs, index, method, k)
        grid = []
        for thresholds in product((.4, .5, .6, .7), (.5, .65, .8), (.35, .65, .8)):
            predictions = [predicted_web(r["question"], r["grade"], thresholds) for r in train_rows]
            misses = sum(r["expected_web"] and not p for r, p in zip(train_rows, predictions))
            excess = sum(not r["expected_web"] and p for r, p in zip(train_rows, predictions))
            grid.append((misses, excess, sum(abs(a-b) for a,b in zip(thresholds, THRESHOLDS)), thresholds))
        selected = min(grid)[-1]
        tuned = [{**r, "web": predicted_web(r["question"], r["grade"], selected)} for r in test_rows]
        report[label] = {"config": config, "train": summarize(train_rows), "holdout": summarize(test_rows),
                         "train_selected_thresholds": selected, "holdout_tuned": summarize(tuned), "holdout_rows": test_rows}
    if args.cross_encoder:
        if not args.cross_encoder.is_dir():
            parser.error("--cross-encoder must be an existing local model directory")
        import os
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        from sentence_transformers import CrossEncoder
        reranker = CrossEncoder(str(args.cross_encoder.resolve()), local_files_only=True, trust_remote_code=False)
        method, size, overlap, k = finalist["config"]
        index = indexes[size, overlap]
        report["optional_cross_encoder"] = {
            "config": finalist["config"],
            "train": summarize(evaluate(train, docs, index, method, k, reranker)),
            "holdout": summarize(evaluate(holdout, docs, index, method, k, reranker)),
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    if args.mlflow:
        import mlflow
        mlflow.set_tracking_uri((args.output.parent / "mlruns").resolve().as_uri())
        mlflow.set_experiment("it-support-retrieval-offline")
        for label in ("baseline", "finalist"):
            with mlflow.start_run(run_name=label):
                mlflow.log_params(dict(zip(("method", "size", "overlap", "k"), report[label]["config"])))
                mlflow.log_metrics({f"holdout_{k}": v for k, v in report[label]["holdout"].items()})
                mlflow.log_artifact(str(args.output))
    print(json.dumps({k: {v: report[k][v] for v in ("config", "train", "holdout", "train_selected_thresholds", "holdout_tuned")}
                      for k in ("baseline", "finalist")}, indent=2))


if __name__ == "__main__":
    main()
