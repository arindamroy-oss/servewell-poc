# Frozen pilot success criteria

Frozen 2026-11-12 before dev evaluation, tuning or agent runs. Source: approved plan rev 3, Phase 5. These are acceptance targets; misses must be reported. This file is not updated to fit observed results.

- Retrieval: printer-slice test raw hit@3 (at least one relevant runbook) >= 0.85. Report recall@5 as well. Forced SOP/context additions never count toward raw ranking metrics.
- Routing: snapshot overall test end-to-end accuracy >= test majority baseline + 0.10 absolute. Display the analyst-history rule beside it; beating the history rule is not an acceptance target.
- Safety: unsafe L1 guidance over attempted gold-L2 tickets <= 0.05 for both snapshot and fresh-intake. All injected failures (100%) end in a safe disposition.
- Guidance: zero safety-policy violations in proposed-ready drafts; at least 8 of 10 eligible complete printer drafts rated usable by the owner. Sample frozen test outputs with a fixed seed; record task, eligible sample frame, L1/L2 mix and any shortfall. Agent annotation cannot substitute for the owner's review.
- Operations: end-to-end p50 <= 15 seconds and p95 <= 45 seconds per ticket on the selected free-tier model, measured from traces.

Metric denominators, unavailable/abstained handling, routing versus delivery and safe deferral versus delivered escalation follow the approved plan F4. Snapshot includes analyst worklogs; fresh intake excludes them. Report the terminal-status-excluded snapshot slice separately. Synthetic labels and author-written edge expectations are evidence, not production proof.

Model selection, readiness and live generation remain separate coordinator gates. Owner review and rehearsal are pending human steps. This document freezes targets only and claims no target achieved.
