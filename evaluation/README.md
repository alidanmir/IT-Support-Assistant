# Retrieval optimization — offline experiment

This is an experimental branch, not a production retrieval configuration. The dataset contains 50 independently authored synthetic questions (15 policy, 10 public technical, 10 mixed, 10 security/privacy, 5 unanswerable). The TSV includes expected routing, page-level relevance labels, expected evidence/answer requirements and prohibited claims. A local route permits no public web tool; a web route requires safe public research, never transmission of the private/policy part. Retrieval always precedes research. A document read is optional; the knowledge budget remains three calls. Ticket writes are outside this benchmark.

## Reproduce

From the repository root, with the normal backend dependencies installed:

```bash
python scripts/retrieval_experiment.py --baseline-only --output /tmp/rag-baseline.json
python scripts/retrieval_experiment.py --output /tmp/rag-comparison.json
python -m pytest tests/test_retrieval_optimization.py -q
```

The offline runner uses the actual three policy PDFs and three synthetic documents. It reuses production page chunking, fallback hash embeddings, SQLite lexical scoring, query rewriting and evidence grading. It simulates forced local retrieval and the pre-change document expansion rule; it does not invoke MCP, an LLM, Tavily or OpenAI embeddings. The reference date is fixed at 2026-12-31. The interleaved stratified split is defined before scoring (30 train, 20 holdout). Configurations are selected on train recall, then MRR, precision and smaller k; the holdout compares only the frozen winner and baseline. Scores are averaged over cases with relevant local pages, avoiding invalid zero-divisor metrics for public-only/unanswerable cases. Routing is scored on all cases, including privacy. This is not an end-to-end answer benchmark.

The experiment compares the 64-dimensional fallback hash-vector baseline, SQLite lexical overlap, BM25 and RRF of BM25 + fallback vectors. It sweeps nominal chunk sizes 600/900/1200, overlap 0/120 and top-k 3/5/8 (72 configurations). The existing chunker uses words (size/5), not an exact tokenizer. Page identity is deduplicated for ranked metrics; context size still counts each retrieved chunk and expanded page. The threshold grid is calibrated only on training, retaining missing-identifier/intent/privacy guards, then evaluated on holdout.

## Actual measured outcome

| Held-out metric | Fallback dense baseline (900/120/k5) | BM25 finalist (900/0/k8) |
|---|---:|---:|
| Page recall | 56.67% | 96.67% |
| Page MRR | 0.3278 | 0.6933 |
| Page precision | 16.22% | 14.17% |
| Recall after replayed expansion | 63.33% | 96.67% |
| Routing accuracy | 95% | 100% |
| Unnecessary web calls | 1 | 0 |
| Missed web calls | 0 | 0 |
| Mean context words | 711.55 | 1201.30 |

The complete config scores and holdout rows are in [optimization_results.json](optimization_results.json). Latency is local Python retrieval/replay time only; estimated context tokens are character-count approximations, not provider usage. Actual paid calls and estimated provider spend were zero; provider tokens, answer correctness, faithfulness and semantic citation validity are unmeasured. The winner trades lower precision and larger prompt context for better recall and rank. The original 0.60/0.65/0.65 thresholds were selected for both baseline and finalist; retain them. The small corpus, hand-labelled queries and non-semantic hash vectors mean these results cannot establish superiority over OpenAI embeddings or justify changing the live retrieval default. Treat the holdout as frozen; add a fresh independent test set before further tuning.

## Optional experiment infrastructure

Install MLflow into an isolated evaluation environment and add `--mlflow` to the above command to record local runs and artifacts under the output directory's mlruns folder. No tracking server or paid infrastructure is needed. An optional already-downloaded local cross-encoder can be tested by installing sentence-transformers in that environment and passing `--cross-encoder /path/to/local/model`; downloads and remote code are disabled. Neither optional dependency was available for this offline run. For model-judged tests, the existing `src.evaluation.evaluate_with_deepeval` adapter provides relevancy, faithfulness, contextual precision/recall and correctness; install DeepEval in a separate environment and explicitly authorize evaluator/provider usage before invoking it. Do not interpret retrieval labels as judged answer scores.

## Firmware regressions

The proposed backend changes separate company policy from release evidence. Policy-only firmware authorization answers quote the retrieved controlling clause (IT-001 page 2), rather than inventing consequences or an IT-managed-all-updates rule. Explicit Dell version questions use a conservative deterministic answer: deduplicate regional driver URLs by driver ID, retain the original citation URL, extract an explicit release date and version, require exact supported-model evidence (and OS when specified), and rank dated compatible candidates. A package title alone is not compatibility evidence. Even a dated compatible candidate is only the newest among retrieved results, not proof of the absolute latest. Missing or conflicting metadata leads to uncertainty. Synthetic fixtures exercise these cases; live verification remains pending. No changes to the UI, ticket authorization, production retrieval configuration or session token limits are included.
