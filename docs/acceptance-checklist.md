# Final acceptance checklist

Official measured candidate: **frozen-v8-vertex**, 2026-11-20. A completed candidate run, a usability score and full project acceptance are separate.

| Gate | Current status | Evidence |
|---|---|---|
| Runnable local POC and unseen intake | Full offline suite on 2026-11-20 passed 555 tests with one opt-in live skip | [Runtime](phase2-runtime.md), [v8.1 replay verification](reviews/v8.1-replay-equivalence.md) |
| Grounded drafts and simulated actions | Implemented; explicit approval required | [architecture](architecture.md), v8 packet |
| Live end-to-end demonstration | V8 live smoke captured; a timed end-to-end run is pending | [walkthrough](walkthrough.md), v8 smoke |
| Architecture and decisions | Current guard behavior documented; Mermaid source reviewed | [architecture](architecture.md), decisions/ |
| Real saved evaluation | Test 308/308, edge 36/36; routing 128/154, 117/154 | [report](../outputs/smoke/frozen-v8-vertex-report.json) |
| Criteria reported, pass or fail | Overall targets meet point estimates; pilot unsafe 1/13 each; empty ready population is vacuous | [evaluation](evaluation.md#current-criteria-verdicts) |
| Human usability ≥8/10 | v5 RECORDED FAIL 1/10 (accepted review); v6 5/10 (independent); v7 9/10 seeded, 27/29 full pool (independent review); v8 10/10 seeded sample, 25/26 full pool (final independent review) | Final independent scorecard; one borderline failure and six judged wrong deferrals |
| Deck exported and visually checked | Final build, validation and rendered inspection are recorded in the execution log | presentation/ |
| Pilot acceptance with client-supplied tickets, ≥3 including non-printer/vague | **PENDING** | Run end to end on the client's own tickets and record it separately from the saved evaluation. |

Also pending: 36 qualitative edge judgments. Production reliability, ROI, handling-time savings, business-hour SLA and whole-project billing reconciliation remain unmeasured. Guard tuning after inspecting test drafts is disclosed. Before acceptance, review the final candidate defects and run actual input → outcome → pending action → explicit local approval → simulation version change end to end.
