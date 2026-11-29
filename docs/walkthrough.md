# A runnable 12-minute walkthrough

Run the blocks in order in the same PowerShell window from the outer project root after [setup](../README.md#setup). The fake walkthrough uses local state and works without credentials. The last block replays evidence and requires the [saved v8 inputs](run-guide.md#saved-v8-report). Historical live Vertex transcripts are available with the private evidence bundle. Captured v5 demo

Ordinary runs persist a request ledger, cache, trace and pending proposals under ignored `outputs/`. These example commands use the project's local simulation, so approval changes that simulation only. Do not approve an unrelated action or reset existing simulation state. Each demo has a new run identity; a retry with changed configuration needs another identity.

## Current candidate and evidence

Official v8 routing is 128/154 snapshot, 117/154 fresh; pilot delivery 26/52 (14/26, 12/26). The final independent review records 10/10 sample and 25/26 full-pool usable. One borderline unusable draft and six judged wrong deferrals remain. The earlier v7 independent review judged 9/10 sample and 27/29 pool usable. Saved v5 demo-live transcripts illustrate the command and approval workflow; they are historical examples, not v8 output guarantees.

Demo sequence: inspect the actual ticket; read final route and disposition; read the requester reply or specialist package; inspect dropped steps and flags; show pending actions; approve only the selected local action; show the simulated ticket version change. Safe deferral is a valid demonstration outcome. Commands below are examples, not promised model text.

## 0-1 min: scope and configuration

```powershell
$env:SERVEWELL_LLM_BACKEND = 'fake:ok'
$demo = 'walk-' + [guid]::NewGuid().ToString('N').Substring(0, 10)
uv run servewell budget
```

Say: "This is a printer pilot. It can triage other IT incidents, but every action is a human-approved draft applied only to a local simulation. Fake mode is explicit."

The frozen settings are prompt `servewell-v3`, BM25 score floor 1.0, review confidence threshold 0.7 and a 60-second HTTP timeout per request. The saved v8 candidate ran on paid Vertex/global with Flash-Lite default thinking. [Evaluation](evaluation.md)

## 1-4 min: unseen printer ticket

```powershell
$result = uv run servewell run --text 'Receipt printer offline. USB cable is connected.' --store SW-0007 --asset PRN-0007-P1 --priority P2 --category Printers --max-calls 3 --run-id "$demo-unseen" | ConvertFrom-Json
$result | ConvertTo-Json -Depth 30
```

The verified fake shape is:

```json
{
  "backend": "fake:ok",
  "ticket_id": "NEW-<generated>",
  "outcome": {
    "final_route": "l1_guided",
    "disposition": "draft_guidance",
    "failure_reason": "none",
    "review_status": "needs_review",
    "delivery_validated": true
  }
}
```

This is a shape excerpt, not literal recorded IDs. Open `enrichment`, `retrieval.context_chunk_ids`, `citation_mappings`, `guard.dropped_steps`, `draft.requester_reply`, `sla` and `trace`. Show the safety block before action steps, citations, source-verified prior attempts and any paper-width verification note. Missing opening time is explicitly inferred; deadlines use that intake time. Do not say the problem was resolved merely because a draft exists.

## 4-5 min: pending, approval and state

```powershell
$pending = uv run servewell pending | ConvertFrom-Json
$ours = @($pending.actions | Where-Object { $_.run_id -eq "$demo-unseen" -and $_.ticket_id -eq $result.ticket_id -and $_.kind -eq 'reply_requester' })
if ($ours.Count -ne 1) { throw 'Expected one pending requester reply for this demo ticket. Inspect the route and proposals.' }
$ours[0].content | ConvertTo-Json -Depth 30
uv run servewell show-ticket $result.ticket_id
```

Inspect the draft and `$result.outcome.flags`, then apply the chosen action.

```powershell
uv run servewell approve ($ours[0].action_id)
uv run servewell show-ticket $result.ticket_id
```

For the isolated fake unseen run, the sole proposal was reply_requester. The saved live round trip (02 pending, 03 before, 04 approve, 05 after) likewise shows version 0 -> applied -> version 1, with one applied_action_id. The pending list contains older proposals too; only the new run action was approved. State version was 0 before approval and 1 afterward; approval returned status=applied. The local journal records proposed -> approved -> applied. If another action has already been applied to an existing ticket, show its actual version rather than assuming zero. `pending` and `show-ticket` can recover previously approved work; they do not approve pending work. Inspect only this run's proposal.

## 5-8 min: three edge paths

```powershell
uv run servewell run 'repo/phdata-ml-pc-india-7e93e7a8beac/tickets/train/INC-00180.json' --run-id "$demo-false-asset"
uv run servewell run 'repo/phdata-ml-pc-india-7e93e7a8beac/tickets/train/INC-00089.json' --run-id "$demo-unknown-version"
uv run servewell run 'repo/phdata-ml-pc-india-7e93e7a8beac/tickets/train/INC-00127.json' --run-id "$demo-mixed-request"
```

| Fake example | Verified shape | Explain |
|---|---|---|
| INC-00180 | needs_clarification / draft_clarification; precedence 4; asset_not_found | Ask for the correct asset; do not invent a device |
| INC-00089 | l2_escalation / draft_escalation, precedence 3, undocumented_system, needs_review | The fixed specialist template asks support to collect error codes, prior attempts and impact in fake mode. The captured v8 Vertex run supplies a verified impact quote, so its list omits impact. Captured v8 escalation |
| INC-00127 | l1_guided / draft_guidance plus extra_actions=[redirect_non_it] | Preserve IT assistance and a separate payroll/HR redirect |

These are fresh-intake runs by default, not full snapshot worklog reconstructions. In real mode, the model response and guardrail outcome can differ; show actual drops or deferral honestly. A complete L2 package can have zero recommended next steps.

## 8-9 min: out-of-scope POS

```powershell
uv run servewell run --text 'POS terminal frozen on the payment screen since the 11am update. We rebooted it once and it is still frozen; card payments are blocked at this register.' --store SW-0120 --asset POS-0120-T1 --priority P2 --category POS --run-id "$demo-pos"
```

The fake run reports `l1_guided / triage_only_out_of_scope`, with `draft=null` and precedence 7. The captured Vertex run reports `l2_escalation / triage_only_out_of_scope`. In both, the disposition blocks POS repair guidance. The shorter historical text “POS terminal screen frozen” asked for clarification at row 6. Specific POS transcript, vague POS transcript

## 9-10 min: quota failure without a real request

```powershell
$env:SERVEWELL_LLM_BACKEND = 'fake:quota'
uv run servewell run --text 'Receipt printer offline' --asset PRN-0007-P1 --category Printers --max-calls 3 --run-id "$demo-quota"
$env:SERVEWELL_LLM_BACKEND = 'fake:ok'
```

Verified shape: human_triage / deferred_to_human, failure_reason=llm_quota, needs_review, draft=null and a work-note proposal. Ordinary `run` returns exit 0 with an unavailable outcome; evaluation quota checkpoints use exit 3. No real daily quota is consumed here and credentials never switch automatically.

## 10-12 min: evidence and limits

Run this block once the [saved v8 inputs](run-guide.md#saved-v8-report) are in place. For a clean copy, open [Evaluation](evaluation.md) to discuss the recorded numbers.

```powershell
uv run servewell eval report frozen-v8-vertex frozen-v8-vertex-edge
```

Requires the saved private run directories. Expected top-level shape is reports=[...], quality_evidence="model outputs", routing.snapshot or routing.fresh, retrieval, guidance, failures, latency_seconds and accounting. It replays saved outputs without generation, even when the backend variable says fake. This does not convert saved real evidence into a fake report.

Show v8 routing 128/154 snapshot and 117/154 fresh; coverage 152/154 each; delivery 14/154 each. Baselines are majority 101/154 and snapshot-only history 109/154. Pilot relevant-runbook hit@3 is 25/26 and 26/26; recall@5 means 0.6410 and 0.6628. Latency p50 2.406 s / p95 7.87075 s is paid Vertex. Unsafe L1 is 1/101 overall and 1/13 pilot per task. The final independent review passes the sample gate. Qualitative edge judgments and a timed end-to-end run remain pending. Full request hashes differ across v6–v8 because of the experiment marker; do not claim byte-identical requests or causal guard improvements to routing.

## Captured v8 live smoke and suggested live order

The v8 smoke record contains real Vertex/3.1 Flash-Lite outputs, except the explicitly fake quota example. No new model call was made for these docs. These are captured examples, not guaranteed future responses or a completed timed end-to-end run.

1. Start with the client's unseen printer ticket. The saved offline-printer example uses the same text as the command above and delivered six steps in 6.8 s; the fresh jam example delivered a safety block and four steps in 7.1 s. Read the actual reply and flags. Minor wording and redundant power prerequisites remain.
2. Run the supplied INC-00089 undocumented-system case. Saved v8 example: row 3, fixed specialist template, no second model call.
3. Show the out-of-scope POS example: routing and enrichment, no invented printer procedure.
4. Switch explicitly to `fake:quota` for the failure demonstration, as in saved demo3. Label it simulated; it makes no real request.
5. For a delivered draft, show pending approval and apply only its own local simulated action. The earlier approval transcript below illustrates this separate command flow; the v8 smoke files do not themselves prove an approval happened.

If a client ticket defers, use saved blank-output demo1 to explain: “The model claimed escalation conditions that the ticket did not establish. The guard removed that unsupported basis, so it produced no draft and handed the case to a human.” This is a grounded refusal, not a resolved incident or a polished handoff. The saved case is `l2_escalation / deferred_to_human`, `grounding_failed`, 5.7 s. Show the rejected criterion and say what the analyst must collect next; do not reroll the same ticket until it looks better.

## Historical v5 live evidence

These were recorded on Vertex/Flash-Lite under v5 readiness; change 09 made no live calls. 01 unseen-printer contains:

```json
{"final_route":"l1_guided","disposition":"draft_guidance","failure_reason":"none","review_status":"needs_review","delivery_validated":true}
```

Requester excerpt (not the complete procedure): "You reported: Receipt printer offline"; the saved safety block cites printer-offline#2421940abc28-1, followed by LED verification and a cited self-test. The actual draft has a polarity_ambiguity flag and needs human review; this excerpt is evidence, not instructions to perform hardware work.

| Saved transcript | Observed live path |
|---|---|
| 06 false asset | needs_clarification / draft_clarification |
| 06 unknown version | l2_escalation / draft_escalation, assign_l2. Captured 2026-11-13, **before** the handoff fix: `store_impact` and `steps_already_tried` were `unknown`. The post-fix fake example is labeled separately in handoff-fix-20261119/after.json |
| 06 mixed request | l1_guided / draft_guidance, redirect_non_it |
| 07b specific POS | l2_escalation / triage_only_out_of_scope |
| 08 fake quota | human_triage / deferred_to_human / llm_quota; explicitly simulated, not a live provider failure |

The saved live unseen path and simulated failure establish a bounded demo record. They do not satisfy pilot acceptance with client-supplied tickets, owner usability or a timed end-to-end run.

## Separately authorized live run

Follow the [live setup](run-guide.md#live-vertex), generate a fresh `$demo`, and substitute the new unseen ticket text and its actual metadata. Read the route and disposition together. If it defers, explain the reason and what the human should collect next. Inspect that run’s proposals and apply a selected local action only after review. Switch back to `fake:ok` after the live run. The timed end-to-end run is pending.
