# ADR 07: separate tasks, frozen split and explicit denominators

## Context

Analyst worklogs make snapshot classification easier than fresh intake. Synthetic labels may reflect completed analyst decisions rather than the evidence available to an unseen-ticket assistant.

## Decision

Use frozen 66 dev / 154 test labeled tickets and 36 separate author-evaluated edges. Tune on dev, then one frozen candidate across snapshot and fresh tasks. Exclude status/resolution fields; fresh also excludes current worklog/escalation_flag. Report nonterminal snapshot results separately, baselines, coverage, delivery, safety and owner usability.

## Evidence (measured)

Dev majority baseline was 42/66. The snapshot-only analyst-history rule was 54/66. Historical free-tier runs and retries remain separate in the evaluation record. [Evaluation](../evaluation.md)

**Current v8, 2026-11-20.** Vertex snapshot routing is 128/154 and fresh is 117/154. Each task has delivery 14/154, coverage 152/154, two abstentions and zero unavailable. Edge automated checks passed 31/36. All 36 qualitative edge judgments are pending. The final independent review judged 10/10 sampled and 25/26 eligible pilot drafts usable. [V8 evaluation](../evaluation.md), v8 manifest

**Historical v5.** Snapshot routing was 130/154 and fresh was 121/154. Delivery was 17/154 per task, with three abstentions and zero unavailable in each task. [Historical v5 evaluation](../evaluation.md#historical-v5-evidence-and-earlier-analysis), v5 manifest

## Alternatives

One aggregate score; tuning on all tickets; treating unavailable tickets as exclusions; reporting only route match.

## Tradeoffs

Small correlated samples limit inference. Wilson intervals cover proportions, not deployment generalization. The history rule reads prior analyst decisions and is a useful difficulty reference, not a fresh-intake model competitor. A correct route can accompany a safely deferred draft.

## Revisit-when

Production-shadow tickets with independent labels and temporal separation are available. Keep new tuning data separate from the current frozen acceptance set. Future fixes need dev and unseen evaluation and a new candidate.
