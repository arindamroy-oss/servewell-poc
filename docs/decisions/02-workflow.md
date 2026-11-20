# ADR 02: deterministic two-stage workflow

## Context

Retrieval, fact lookup and safety precedence are known steps. An open-ended tool loop would make request ceilings and failure behavior harder to inspect.

## Decision

Call 1 extracts structured triage; call 2 conditionally drafts in-scope guidance or an L2 package. Python owns enrichment, retrieval, precedence, source mapping, validation and proposals. Undocumented systems use a deterministic factual package. No model-selected tool loop.

## Evidence (measured)

[`agent.py`](../../src/servewell/agent.py) implements the path; request accounting tests bound a ticket to three non-throttled attempts (Vertex throttle reservations still count in the run cap; see ADR 08). Dispatch-04 offline verification passed 230 tests with one live skip and one baseline deselection; coordinator later reran 231/1 skipped (the local execution record). Dev p3 used 84 attempts for 66 tickets; this is measured traffic, not the three-attempt maximum per ticket.

## Alternatives

One large prompt; a tool-using agent loop; a fully deterministic classifier.

## Tradeoffs

Predictable ownership and replay cost some flexibility. A second call adds latency but separates routing from draft construction. Structured JSON and fixed flow do not prove semantic correctness.

## Revisit-when

Measured cases require adaptive tool selection that cannot be handled by a small explicit branch, and bounded-loop evaluation shows a benefit.
