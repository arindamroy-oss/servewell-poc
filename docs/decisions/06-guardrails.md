# ADR 06: lexical guardrails with disclosed limits

## Context

Supplied printer instructions contain safety prerequisites, audience restrictions and conflicting roll widths. Citation existence alone does not establish support.

## Decision

Validate context membership, lexical support >=0.5, factual specifics, prohibited actions, audience, prior attempts and cross-make references. Replace width assertions with a verification line. Render requester summaries deterministically. L2 narratives may paraphrase ticket/CMDB/store facts; asset, error-code, priority and SLA fields keep exact checks. Preserve raw responses and dropped-step reasons.

## Evidence (measured)

Three early adversarial reviews exposed bypasses and false positives, then scoped regressions exercised guardrails and final outcomes (reviews, the local execution record). Change 03b's suite passed 213 tests with one live skip. Dev p3 and fresh each had one safety_policy_violation deferral; this is not a ready-draft violation count or a semantic audit.

## Alternatives

Citation-only checks; semantic verifier model; a complete procedure parser.

## Tradeoffs

The residual class from the third review includes complex/double negation beyond supported forms, paraphrases, unlisted unit/product variants and non-ASCII code syntax. Token overlap can admit a contradiction. Legitimate instructions may be dropped. Tried-step occurrence establishes textual provenance, not truth. These checks reduce known errors; they are not semantic proof.

## Revisit-when

The next incident-type policy or measured owner failures justify a bounded improvement. By decision, no further adversarial-hardening round precedes Phase 3; record residual gaps and retain approval.
