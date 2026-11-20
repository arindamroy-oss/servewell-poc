# ADR 09: local, recoverable ITSM simulation

## Context

The demo needs inspectable pending/approved actions without access to a real helpdesk or an irreversible external write.

## Decision

Use append-only proposed/approved/applied/rejected events plus atomic per-ticket state. Persist applied action IDs. Reconcile approved-but-unapplied events on the next writer; reject duplicate/rejected approvals. Evaluation proposals remain evidence without shared simulation writes.

## Evidence (measured)

The isolated CLI walkthrough exercised pending, show-ticket and approve: version 0 became version 1 after a single applied event. Crash-boundary, locking and damaged-tail cases have dedicated [ITSM tests](../../tests/test_itsm.py). See [recovery diagram](../architecture.md#simulated-approval-and-recovery).

## Alternatives

In-memory mock; real ITSM connector; transactional database.

## Tradeoffs

File locking and atomic replacement suit one local writer. pending/show-ticket can recover previously approved work, so they are not pure reads of dormant state. No cross-system transaction or external exactly-once guarantee exists. reset-sim deletes simulation evidence and is not part of the walkthrough.

## Revisit-when

Replace the adapter with an authenticated sandbox ITSM and durable transactional outbox before multi-user or production writes; test retries at the external boundary.
