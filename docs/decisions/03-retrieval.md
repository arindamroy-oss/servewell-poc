# ADR 03: BM25, optional hybrid unrun, floor retained

## Context

The small KB includes model names, error codes and procedure headings. A transparent local baseline avoids embedding traffic and an extra persistent service.

## Decision

Section chunks, BM25 k1=1.5/b=0.75, subject weight 2, six raw chunks and a 6000 estimated-token cap. Force escalation sections for the two leading runbooks and SOP Do-Not-Escalate sections separately. Keep raw-score floor 1.0. Hybrid was not run or adopted.

## Evidence (measured)

Initial dev snapshot pilot raw recall@5=63.54%, relevant-runbook hit@3=8/8; context recall excluding SOP=55.00% ([evaluation](../evaluation.md)). The coordinator observed short realistic query scores of 6–25, while dev ticket scores were >=31.4. A floor-20 experiment broke a short synthetic case and was reverted (the local execution record). Ollama availability was checked, but no embedding ablation ran.

## Alternatives

Dense/hybrid search; reranking; a higher raw-score cutoff.

## Tradeoffs

Raw BM25 scores depend on query length and are not calibrated probabilities. High hit@3 does not erase incomplete relevant-document recall. Forced content cannot inflate raw metrics. Token budgeting is a character estimate.

## Revisit-when

A separate dev-only hybrid study demonstrates the plan's recall@5 gain without worse MRR, or an independent next dataset permits calibrated score selection. Do not tune against frozen-v1 test results.
