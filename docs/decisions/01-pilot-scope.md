# ADR 01: receipt-printer pilot

## Context

A useful POC needs complete guidance and a defensible safety policy within a bounded domain. The supplied corpus covers more incident types than this implementation can safely automate.

## Decision

Deliver receipt-printer drafts and factual L2 packages; triage broader IT incidents without procedural guidance. Infer printer scope after triage, then check asset/category consistency. Accept unseen text or JSON.

## Evidence (measured)

Frozen selection contains 8 dev, 26 test and 9 edge pilot tickets. Dev snapshot p3 routed 8/8 pilot tickets correctly and delivered 4/8. Fresh delivered 7/8. The fake POS walkthrough returned `triage_only_out_of_scope`. [Split](../../eval/split.json), [evaluation history](../evaluation.md), [walkthrough](../walkthrough.md)

**Current v8, 2026-11-20.** Pilot routing is 23/26 snapshot and 22/26 fresh. Pilot delivery is 14/26 and 12/26. Unsafe L1 is 1/13 gold-L2 pilot tickets per task. The final independent review judged 10/10 sampled and 25/26 eligible pilot drafts usable. [Evaluation](../evaluation.md)

**Historical v5.** Pilot routing was 25/26 snapshot and 22/26 fresh, delivery was 14/26 and 15/26, and fresh-pilot unsafe L1 was 2/13. The owner later judged 1/10 sampled drafts usable. [Historical v5 evaluation](../evaluation.md#historical-v5-evidence-and-earlier-analysis)

## Alternatives

Full-corpus guidance; one static printer script; category-only scope selection.

## Tradeoffs

Small scope permits source-quoted printer rules and end-to-end review. Overall routing and overall draft delivery measure different things; broad autonomous resolution is not claimed.

## Revisit-when

Add a second incident type only with its own procedure/audience policy, unseen evaluation cases, failure checks and owner approval criteria.
