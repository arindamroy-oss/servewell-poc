# ADR 05: draft-only, explicit human approval

## Context

Incorrect device instructions and ticket updates have operational consequences. A draft can pass deterministic checks and still be wrong.

## Decision

Generate pending proposals only. A person inspects route, review flags, citations and draft before approval. Approval applies to a local simulation. No messages, real assignments, software installation or hardware actions are performed.

## Evidence (measured)

The isolated fake walkthrough held an unseen ticket at version 0 before approval and version 1 after one approved action. `delivery_validated` proves a matching draft/proposal, not human approval. Smoke 06 delivered a draft with needs_review, preserved in the sample. The saved Vertex demo round trip also applied only its own action, taking the new ticket from version 0 to 1. Owner review of the ten sampled v5 drafts is PENDING.

## Alternatives

Automatic low-risk replies; approval of an entire run; real ITSM writes.

## Tradeoffs

Human review limits immediate labor savings but contains the POC's authority. ready_for_approval is an internal verdict, not a guarantee or an approval event.

## Revisit-when

Shadow and assisted deployments establish incident-specific quality and operational ownership; only then consider explicitly approved low-risk automation.
