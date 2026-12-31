# Benchmark quality investigation

The original 15 records were inspected individually. The low scores were not
one uniform model failure:

1. Always-web discarded internal retrieval results and generated from public
   results alone, violating internal-policy precedence.
2. Agentic routing used a 0.20 similarity cutoff while the documented evidence
   threshold was 0.60.
3. Generation was told to cite identifiers but was not given source-labelled
   evidence or a required citation format.
4. Citation validation only recognized `IT-*`, excluding valid `SYN-*` IDs.
5. Abstention detection matched “cannot”, misclassifying valid conditional
   instructions.
6. Answer correctness mixed citation validity into one score.

No policy text or expected facts were changed. The corrected pilot uses the
same five questions, corpus, and generation model with separated internal and
public evidence.
