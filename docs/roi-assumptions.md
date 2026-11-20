# Hypothetical ROI: assumptions and formula

**Status: hypothetical business case.** The brief supplies the first-response baseline. The local POC supplies the measured inputs below. Operating volumes, adoption, handling time and downtime savings are illustrative.

## What the brief states
- More than 2,500 restaurant and retail stores.
- 30–45 minutes to first response at peak.
- 60–70% of tickets are known issues that already have a runbook.

## What the POC measured on frozen v8

Measurements cover `frozen-v8-vertex` on 2026-11-20. [Evaluation](evaluation.md), [saved v8 report](../outputs/smoke/frozen-v8-vertex-report.json)

| Measure | Value |
|---|---|
| End-to-end latency, all 308 ticket-runs (approval excluded) | p50 2.406 s, p95 7.87075 s |
| End-to-end latency, 28 delivered drafts (approval excluded) | p50 5.586 s, p95 7.47875 s, recomputed from the saved ticket records |
| Pilot draft delivery | 26/52 (14/26 snapshot, 12/26 fresh) |
| Snapshot routing (end-to-end) | 128/154 (83.12%) |
| Fresh-intake routing (end-to-end) | 117/154 (75.97%) |
| Unsafe L1 on gold-L2 tickets | 1/101 per task |
| Pilot runbook hit@3 | 25/26 snapshot, 26/26 fresh |
| Model cost per full test run (308 ticket-runs, 364 reserved attempts) | USD 0.79329125 in local-ledger charges, about USD 0.0026 per ticket-run |

## Not measured
- Deflection, meaning whether a store would resolve the issue from the draft.
- Analyst handling time with or without a draft, and the time a reviewer spends approving one.
- Reduction in store downtime.
- Labor savings.

## Formula

```
printer_tickets_per_day   = V × p
minutes_saved_per_day     = printer_tickets_per_day × d × (h − a)
labor_value_per_day       = minutes_saved_per_day / 60 × c
downtime_value_per_day    = printer_tickets_per_day × d × w × r
model_cost_per_day        = V × m
net_value_per_day         = labor_value_per_day + downtime_value_per_day − model_cost_per_day
```

| Symbol | Meaning | Illustrative value (HYPOTHETICAL) |
|---|---|---|
| V | IT tickets per day, all stores | 400 |
| p | Printer / POS-printer share | 0.17 (43/256 of the training tickets; dataset share, not a ServeWell figure) |
| d | Share of printer tickets with a delivered **and accepted** draft | 0.375, from measured pilot delivery 26/52 and assumed acceptance 0.75 |
| h | L1 handling minutes without a draft | 15 |
| a | Analyst approval minutes per draft | 3 |
| c | Fully loaded L1 cost per hour (USD) | 20 |
| w | First-response minutes avoided per accepted draft | 20 (an assumed reduction against the brief's 30–45 min peak first-response baseline) |
| r | Store revenue at risk per printer-down minute (USD) | 2 |
| m | Model cost per ticket-run (USD) | About 0.0026 (measured average) |

**Illustrative result:**
- Inputs give 68 printer tickets/day and an expected 25.5 accepted drafts/day.
- Labor savings would be 25.5 × 12 min = 5.1 h, or USD 102/day.
- Downtime value would be 25.5 × 20 min × USD 2 = USD 1,020/day.
- Model cost: about USD 1/day.

The downtime term dominates and is the least certain input. Present it as a sensitivity range, not a number.

## How a pilot would replace the assumptions
1. **Shadow mode:** compare the agent's routing with analyst routing on live tickets.
2. **Assisted mode:** time analyst handling with and without drafts, and log approval time and edit rate.
3. Record store-reported time-to-fix for printer tickets before and after.
