# ADR 10: disclose production gaps and stage expansion

## Context

The local POC demonstrates selected building blocks, not operating characteristics for a hospitality estate.

## Decision

Keep production architecture a proposed path: shadow classification, assisted drafts, then separately authorized selective automation for low-risk printer replies. Add incident types with dedicated policies and evaluation sets. Map local CSV/history to permissioned CMDB/ITSM connectors, local search to managed retrieval where measured need warrants it, and JSON evidence to monitored storage/queues.

## Evidence (measured)

The synthetic corpus contains 256 tickets, 477 assets and 120 stores. Production load, ROI, user-study and reliability measurements remain open. [Evaluation](../evaluation.md)

**Current v8, 2026-11-20.** Overall coverage is 152/154 and draft delivery is 14/154 in each task. The final independent review judged 25/26 eligible pilot drafts usable. The full-population delivery figure reflects the narrow guidance pilot. [Evaluation](../evaluation.md)

**Historical v5.** Overall coverage was 151/154 and draft delivery was 17/154 for each task. [Historical v5 evaluation](../evaluation.md#historical-v5-evidence-and-earlier-analysis)

## Alternatives

Ship the local CLI unchanged; automate every class; add infrastructure before establishing quality.

## Tradeoffs

Production needs identity, RBAC, tenant boundaries, PII minimization, retention/deletion, KB ownership/versioning, malicious-input controls, connector permissions, queue/idempotency design, observability and cost/SLO budgets. Business-hour SLA computation is absent. Managed search or another model is an option, not a measured improvement.

## Revisit-when

Frozen and owner gates finish, followed by independent production-shadow validation with operational owners. ROI remains hypothetical until handling-time and review-effort measurements exist.
