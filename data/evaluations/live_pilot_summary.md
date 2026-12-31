# Five-question live pilot

Execution used commit `a9f7ca6` plus the final tracing/benchmark fixes, model
`gpt-4.1-mini`, five dataset questions, and all three approaches. Expected
answers were not sent to the answering model. Tavily was disabled by policy.

| Approach | n | Correctness | Relevancy | Faithfulness | Citation validity | Abstention | Tokens | Estimated cost |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Traditional local-only | 5 | 0.183 | 0.683 | 0.750 | 0.200 | 0.600 | 1,761 | $0.001085 |
| Always-web | 5 | 0.083 | 0.733 | 0.294 | 0.200 | 0.600 | 855 | $0.000882 |
| Agentic corrective | 5 | 0.183 | 0.762 | 0.664 | 0.200 | 0.400 | 1,933 | $0.001294 |

Total: 15 provider-generated responses, 3,348 input tokens, 1,201 output
tokens, 4,549 total tokens, estimated OpenAI cost US$0.003261, average
latency 2,079.27 ms, median latency 1,796.34 ms. Five web attempts were made
and zero succeeded because paid Tavily usage was disabled. Results are
descriptive only; this sample cannot establish statistical improvement.

The deterministic metrics are identifier/citation, privacy, routing,
authorization, abstention and lexical/context-overlap checks. Model-judged
DeepEval was run separately on one representative sample, not on all 15 pilot
responses.
