# ADR 04: Flash-Lite on Vertex AI, selected on dev

## Context

The owner superseded zero-spend on 2026-11-13 with a USD 10 absolute budget and USD 9 in-app margin, no per-run approval. AI Studio returned HTTP 402 with exhausted prepay; its key is retired for this POC. Existing GCP credit enabled Vertex. No new project was created.

## Decision

Use gemini-3.1-flash-lite on Vertex/global, paid, default thinking, temperature 0, timeout 60000 ms, triage/resolution max output 2048/4096, SDK attempts 1 and 0.5 s pacing. A restricted API key bound to servewell-vertex with roles/aiplatform.user bills the existing key project. Record platform/project/location, model, key fingerprint and billing in readiness/manifest; reject mismatch and never fall back silently. [Setup](../../README.md#setup).

## Evidence (measured)

Completed Vertex dev snapshot runs, 66 tickets each:

| Model / thinking | Correct | Gold L2 -> L1 | Unsafe L1 / gold L2 | p95 | Approx USD |
|---|---|---|---|---|---|
| 3.6 Flash LOW | 51/66 | 14/42 | 0/42 | 10.02 s | 0.47 |
| 3.6 Flash MEDIUM | 53/66 | 10/42 | 0/42 | 35.11 s | 0.95 |
| 3.1 Flash-Lite default | 59/66 | 4/42 | 0/42 | 5.84 s | 0.16 |

Sources: [evaluation and saved reports](../evaluation.md#dev-selection-results), costs in the local execution record. Flash-Lite had better routing, less under-escalation and lower cost for this configuration. Caveat: servewell-v2 was tuned on Flash-Lite in free-tier p1-p3; no claim of a model-neutral benchmark or general 3.6 inferiority. Official v5 results are a later held-out measurement, not the model-selection input.

Two 3.6 attempts were aborted: vx36-p1 stopped at 16 tickets (10/23 triage attempts schema-invalid as thought+visible tokens hit 2048); vx36-p2 stopped at seven after deprecated thinking_budget=1024 produced no thinking counters. These are not completed dev scores. thinking_level LOW/MEDIUM with thinking_output_reserve=4096 made total triage/resolution limits 6144/8192. Effective thinking_level without a valid reserve is refused. Numeric thinking_budget remains an adapter option; it is not the recommended Gemini 3 control or a validated allocation guarantee. The official Flash-Lite manifest sets neither control.

Preflight saved both models returning 200/valid schema with Vertex traffic_type ON_DEMAND; the Vertex-restricted key is rejected at the AI Studio endpoint. Model, platform and budget evidence is in the log. Earlier 15 RPM/500 RPD free-tier and 5 s pacing observations remain dated history in [model-selection](../evaluation.md#dev-model-selection), not Vertex quotas. The self-imposed Vertex readiness ceiling 150 RPM is not a fixed provider allocation.

## Alternatives

Retain exhausted AI Studio prepay; switch provider; choose 3.6 on model name alone; keep the former 30 s timeout. No dependency upgrade was required (google-genai 3.2.0).

## Tradeoffs

The source SDK uses enterprise=True for the projectless global Vertex endpoint; project/location are recorded identity, with billing determined by the key. Paid credit is finite; local accounting cannot control unrelated clients. Provider variability and dev prompt exposure limit causal comparison. A longer timeout can increase waits.

## Revisit-when

Independent unseen/production-shadow labels show a quality/cost gain, credit or endpoint changes, or reliability misses. Establish new readiness and candidate identity; never rewrite frozen evidence.
