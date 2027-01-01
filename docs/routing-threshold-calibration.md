# Routing threshold calibration

The production router currently uses relevance `< 0.60`, completeness `< 0.65` or freshness `< 0.65` as a corrective-web trigger. Those values are engineering heuristics, not probabilities and not claims of statistical optimality.

To calibrate them, create a JSONL observation file with one labelled record per benchmark question:

```json
{"id":"Q-001","expected_web":true,"relevance":0.52,"completeness":0.48,"freshness":1.0}
```

`expected_web` must be labelled from the question and evidence policy, not from the router's current decision. The three scores must be the deterministic scores produced before routing. This separation prevents circular evaluation.

Run the offline sweep:

```bash
python scripts/calibrate_routing.py \
  --observations data/evaluations/routing_observations.jsonl \
  --output data/evaluations/routing_calibration.json
```

The sweep tests every value from `0.40` through `0.90` in `0.05` increments for each metric. It selects the highest F1 score among candidates with at least 90% web-routing recall; ties prefer fewer web attempts and then stricter thresholds. Review the resulting confusion matrix and hold the selected values out for a second validation set before changing `src/routing.py`.

This is an evaluation tool only. It does not mutate production thresholds, make provider calls, or require DeepEval. DeepEval can be used later to judge answer quality after a routing candidate is selected, but it is not needed to calibrate the routing decision itself.
