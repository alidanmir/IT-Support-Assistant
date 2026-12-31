# Corrected five-question live pilot

The same five questions (`IT-E001` through `IT-E005`) were rerun across all
three approaches after correcting benchmark controls. The answering model did
not receive expected facts or labels. Tavily used the existing free allowance;
no paid Tavily mode was enabled.

| Approach | n | Correctness | Relevancy | Faithfulness | Citation validity | Abstention | Tokens | Cost |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Traditional local-only | 5 | 1.000 | 0.581 | 0.682 | 0.800 | 1.000 | 2,146 | $0.001269 |
| Always-web | 5 | 1.000 | 0.552 | 0.584 | 0.800 | 1.000 | 2,285 | $0.001407 |
| Agentic corrective | 5 | 1.000 | 0.638 | 0.640 | 0.800 | 1.000 | 2,226 | $0.001331 |

Total: 15 provider-generated responses, 6,657 provider-reported tokens,
estimated OpenAI generation cost US$0.004007, and average latency 2,014.10 ms.
There were 8 web attempts and 6 successful external evidence consumptions.
This is a descriptive five-question pilot, not a statistically significant
comparison.

Corrections made before this run:

- Always-web retained internal evidence and appended external evidence.
- Agentic routing used the documented 0.60 evidence threshold.
- Source IDs and URLs were included in the generation context.
- Citation validation accepts both `IT-*` and `SYN-*` identifiers.
- Conditional phrases such as “cannot access” are not abstentions.
- Answer correctness no longer includes citation validity.
