# Final targeted release evaluation artifacts

This directory is a sanitized, versioned copy of the frozen artifacts from
`/private/tmp/final-bounded-eval/` used for the final bounded comparison of
production control `04b000303a8093d5eeaf96e750fe56341b3c617b` and candidate
`4cd28d8930928b945e0803afe0e2f89490572802`.

The original source artifacts remain outside the repository. The committed
copies preserve the recorded questions, answers, citations, retrieval/tool
observations, metrics and cost ledgers while removing request/trace IDs,
credential-like values, provider headers and other sensitive metadata. No
provider call was made during this repair task; additional provider spend is
`US$0.00`.

The frozen evaluation was bounded: the control has complete DeepEval judge
coverage for its recorded cases, while the repair candidate has incomplete
judge coverage because the prior budget guard stopped the remaining judge
calls. The incomplete coverage is preserved in the ledger and results rather
than represented as a passing score. These artifacts are evidence for offline
replay only and are not a new live benchmark.

Files include the frozen dataset, per-candidate replay/smoke results, the
comparison summary, DeepEval ledger/results, LangSmith verification summary,
MLflow metric exports and the recorded smoke answers.
