# Hybrid retrieval ablation

Decision: **not adopt-worthy**. v8 runtime retrieval stays BM25.

The dev gate was locked at `2026-11-20T04:45:51.888128+00:00` in `outputs/smoke/hybrid-ablation-dev.json`, before any test-split score was computed. Hybrid overall raw recall@5 on dev was `0.598989898989899` against BM25 `0.5622294372294372`, a gain of `0.03676046176046177`. The pre-registered rule requires a gain of at least `0.05` absolute and MRR no worse than BM25. MRR did improve (`0.8642676767676768` to `0.946969696969697`). Recall did not clear `0.05`, so the result is `not`. The test file copies that decision and does not recompute it.

Exact floats live in the two JSON files. Means in the tables below are Python 4-decimal rounding of those floats. Hit rates are counts over the stated denominators.

## Method

This is an offline retrieval comparison. It imports the existing heading chunker, BM25 retriever, snapshot query builder, raw-metric function, and best-chunk document collapse from `servewell`. It does not change those modules.

- Population and query: `eval/split.json`, task `snapshot`, `build_query(project_ticket(ticket, "snapshot"))` with subject weight 2. No enrichment step. Same construction as `outputs/eval/offline-phase1/retrieval-dev-snapshot.json`.
- KB: 891 heading chunks, sha256 `1623d3b73675a7776846dc230b499f935923d6c5e335a3518d874b953a748155`. BM25 uses k1 `1.5` and b `0.75`.
- Labels: supplied `relevant_kb_docs`. Raw metrics are macro means over tickets with a nonempty label. Precision@5 divides by 5. Hit@3 is any labelled document in the top 3. Runbook hit@3 is a labelled `runbooks/` document in the top 3, and its denominator drops tickets that have no runbook label.
- Arms, after the same document collapse:
  - BM25, the saved ranker.
  - Dense cosine over every chunk.
  - Hybrid reciprocal-rank fusion, k `60`, 1-based ranks, over the full chunk lists from both arms, then the same collapse.
- Embeddings: local Ollama `nomic-embed-text:latest` at `POST http://127.0.0.1:11434/api/embed`. Document text is prefixed `search_document: ` and the query `search_query: `. Truncation is off. The server reported context length 2048 and width 768. The longest chunk is 6,061 characters and used 1,456 tokens, under that context. This run did not start, stop, or pull Ollama.
- Chunk vectors are cached at `outputs/emb_cache/1623d3b73675a7776846dc230b499f935923d6c5e335a3518d874b953a748155-nomic.json`.

The dev phase asserts the saved BM25 aggregates before it embeds anything. Those aggregates matched exactly: overall recall@5 `0.5622294372294372`, MRR `0.8642676767676768`, hit@3 `61/66`, pilot recall@5 `0.6354166666666666`, pilot MRR `1.0`, pilot runbook hit@3 `8/8`.

## Decision

| Check | Dev overall | Required | Result |
| --- | --- | --- | --- |
| Hybrid recall@5 minus BM25 recall@5 | 0.03676046176046177 | at least 0.05 | fail |
| Hybrid MRR versus BM25 MRR | 0.946969696969697 versus 0.8642676767676768 | hybrid greater than or equal | pass |
| Gate |  | both checks | **not** |

Dense was not a candidate for the gate. On dev its recall@5 (`0.6002525252525253`) is slightly above hybrid, and its MRR (`0.9141414141414141`) is between BM25 and hybrid.

## Metrics

Dev is 66 tickets, 8 of them pilot, all 66 with a nonempty label and a runbook label. Test is 154 tickets, 26 pilot, 154 nonempty labels, and 153 tickets with a runbook label.

| Split | Slice | Arm | N | Hit@3 | Runbook hit@3 | R@3 | R@5 | R@8 | P@5 | MRR |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dev | overall | BM25 | 66 | 61/66 | 60/66 | 0.4341 | 0.5622 | 0.6970 | 0.4879 | 0.8643 |
| dev | overall | dense | 66 | 66/66 | 62/66 | 0.4611 | 0.6003 | 0.6750 | 0.5152 | 0.9141 |
| dev | overall | hybrid | 66 | 66/66 | 65/66 | 0.4755 | 0.5990 | 0.6984 | 0.5152 | 0.9470 |
| dev | pilot | BM25 | 8 | 8/8 | 8/8 | 0.4729 | 0.6354 | 0.8458 | 0.5750 | 1.0000 |
| dev | pilot | dense | 8 | 8/8 | 8/8 | 0.6312 | 0.8063 | 0.9042 | 0.7250 | 1.0000 |
| dev | pilot | hybrid | 8 | 8/8 | 8/8 | 0.6062 | 0.7688 | 0.9042 | 0.7000 | 1.0000 |
| test | overall | BM25 | 154 | 147/154 | 136/153 | 0.4203 | 0.5873 | 0.7064 | 0.5273 | 0.8546 |
| test | overall | dense | 154 | 148/154 | 143/153 | 0.4368 | 0.5969 | 0.7062 | 0.5338 | 0.8960 |
| test | overall | hybrid | 154 | 150/154 | 141/153 | 0.4392 | 0.6103 | 0.7338 | 0.5416 | 0.9015 |
| test | pilot | BM25 | 26 | 26/26 | 25/26 | 0.4894 | 0.6410 | 0.8239 | 0.6231 | 0.9423 |
| test | pilot | dense | 26 | 26/26 | 26/26 | 0.5265 | 0.6925 | 0.8147 | 0.6615 | 1.0000 |
| test | pilot | hybrid | 26 | 26/26 | 26/26 | 0.4906 | 0.6987 | 0.8469 | 0.6692 | 1.0000 |

Two pilot cells are short decimals in the JSON: dev dense recall@3 is `0.63125`, and dev hybrid recall@5 is `0.76875`. The table shows those as `0.6312` and `0.7688`.

The test BM25 row matches the published snapshot retrieval table in `docs/evaluation.md` at the printed precision (overall recall@5 0.5873, runbook hit 136/153, pilot runbook hit 25/26, pilot recall@5 0.6410, pilot MRR 0.9423). That comparison was made after the dev decision was already locked. It checks that this script's BM25 path is the saved retriever. It was not a second gate.

On the descriptive test split, hybrid's recall@5 gain over BM25 is `0.023082869511440895` (`0.6103354978354978` minus `0.5872526283240569`), still under 0.05, and MRR is higher (`0.9014590684758752` versus `0.8545763760049474`). That does not change the locked decision.

## Latency

Per-query times are wall clock on this machine after the model was already loaded. BM25 is search only. Dense is one query-embed HTTP call plus cosine over 891 chunks. Hybrid adds reciprocal-rank fusion to that same embed and cosine. Percentiles are nearest-rank, index `ceil(p*n)-1`. The chunk index is not included in the per-query numbers. Building the 891-vector cache took 21.98 s, including one context probe of the longest chunk. The test phase reused the cache.

| Split | Arm | N | Mean | p50 | p95 |
| --- | --- | --- | --- | --- | --- |
| dev | BM25 | 66 | 0.0248 s | 0.0181 s | 0.0516 s |
| dev | dense | 66 | 0.0451 s | 0.0418 s | 0.0647 s |
| dev | hybrid | 66 | 0.0464 s | 0.0432 s | 0.0660 s |
| test | BM25 | 154 | 0.0228 s | 0.0168 s | 0.0450 s |
| test | dense | 154 | 0.0552 s | 0.0517 s | 0.0836 s |
| test | hybrid | 154 | 0.0574 s | 0.0533 s | 0.0857 s |

On dev, mean hybrid time minus mean dense time is 0.0012 s. These are local loopback times, not a production latency budget.

## Interpretation

Every labelled ticket in both splits has more than one relevant document. Dev mean label size is 4.52 documents (max 7). Test mean is 4.62 (max 8). Twelve dev labels and 32 test labels list more than five documents, so a perfect top-5 ranking still cannot score recall@5 of 1.0 on those tickets. If every label were packed into the top 5 as far as the cutoff allows, macro recall@5 would be 0.9625 on dev and 0.9561 on test. BM25 at 0.5622 and hybrid at 0.5990 are far below that ceiling. The multi-doc labels cap the maximum. They do not explain why recall sits near 0.56.

What the top of the list already does: BM25 places some labelled document in the top 3 for 61 of 66 dev tickets. On those 61, mean recall@5 is still 0.5957. The five misses average 0.1533. Dense and hybrid move dev hit@3 from 61/66 to 66/66 and recall@5 to 0.6003 and 0.5990. The remaining gap is additional labelled documents, not the first hit. The same pattern is why a reranker on the current top hits would not create documents that never entered the candidate list. This ablation reranks the full chunk list, and the recall@5 gain is still under five points.

The labels are the supplied synthetic `relevant_kb_docs`. The plan audit already treats them as noisy evaluation evidence, not as proof that every labelled file had to be retrieved. This run does not estimate a noise rate. Thirty-two of 66 dev labels, and 64 of 154 test labels, include `sop/escalation-procedure.md`, so part of the multi-doc gold is the shared escalation procedure rather than a second incident runbook.

The dev pilot slice is 8 tickets. Dense and hybrid raise pilot recall@5 from 0.6354 to 0.8063 and 0.7688, with MRR already 1.0 and runbook hit 8/8 for BM25. That slice is too small to overturn the overall gate. On dev, dense recall@8 (0.6750) is worse than BM25 (0.6970), while hybrid recall@8 (0.6984) is effectively tied with BM25. Fusion helped the top of the ranking (MRR, hit@3, recall@3 and recall@5) more than the deeper cutoff. On test, hybrid leads dense on recall@5 (0.6103 versus 0.5969). Dev had them essentially tied, with dense slightly ahead. Either way the gain over BM25 stays under the gate.

## What we would do on the platform

A managed vector index would store embeddings for these heading chunks, or for a later chunking pass, and serve the cosine arm. Hybrid search would fuse that ranking with BM25 using the same k=60 reciprocal-rank fusion and the same best-chunk collapse, then keep the current metric definitions. I would not turn that on for this KB from the result above. The adoption rule was written before the run, and the measured dev gain missed it. A later retry would need its own dev-only gate, a pilot larger than 8 tickets, and a check that the extra documents are ones the agent should read rather than extra files on a noisy label. Until a gate like that passes, the retriever stays BM25.

## What this does not change

No edit to `src/servewell`, `pyproject.toml`, or `uv.lock`. No change to the dataset, frozen eval outputs, manifests, or the v8 runtime. The script refuses to overwrite the locked dev decision, and the test phase refuses to score test tickets if that file or the completed embedding cache is missing.

## Commands

```text
uv run --no-sync python tools/eval_hybrid_ablation.py --phase dev
uv run --no-sync python tools/eval_hybrid_ablation.py --phase test
uv run --no-sync pytest -q tests/test_hybrid_ablation.py
uv run --no-sync pytest -q
```

`tests/test_hybrid_ablation.py` uses fake embeddings. It checks one-based RRF at k=60, the shared document collapse, and the gate boundary. It does not call Ollama.

Close-out on 2026-11-20: `uv run --no-sync pytest -q tests/test_hybrid_ablation.py` passed 6. `uv run --no-sync pytest -q` passed 555, skipped 1, in 62.42s. The skip is the existing opt-in live test.
