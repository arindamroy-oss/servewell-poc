# Paid Vertex readiness, thinking and spend cap

Current endpoint/model: Vertex AI/global, gemini-3.1-flash-lite, default thinking. AI Studio returned 402 exhausted prepay and is retired for this POC. Owner authorization: USD 10 absolute budget, USD 9 in-app margin, no per-run approval; stop/report on cap, billing or daily quota failure. [Setup](../README.md#setup), [model decision](decisions/04-model.md), [results](evaluation.md).

## Readiness and identity

Platform is recorded in readiness and manifest: name vertex, project <your-gcp-project-id>, location global. Model/key fingerprint, split/ledger hashes, pacing and measured limits remain required. Runtime and probe reject platform mismatch. Only global is supported. Pinned google-genai 3.2.0 uses enterprise=True (explicitly False in Developer API mode) to prevent ambient endpoint switching. Billing follows the restricted service-account-bound key's project, not an SDK project argument.

Current paid fields, a fragment rather than a replacement readiness file:

```json
{
  "tier": "paid",
  "spend_cap_usd": 9,
  "price_per_million": {"input": 0.25, "output": 1.50},
  "pricing_source": "https://cloud.google.com/vertex-ai/generative-ai/pricing",
  "pricing_checked_at": "2026-11-13",
  "platform": {"name": "vertex", "project": "<your-gcp-project-id>", "location": "global"}
}
```

Cap must be positive and <=10; prices positive/finite, source HTTPS, date nonfuture. Paid tier/prices/cap/provenance enter manifest.billing; platform and effective thinking enter identity. Changes require a new experiment, not silent frozen resume. Historical free manifests omit unset paid/thinking/platform additions; archived identities are never rewritten. Readiness's self-imposed 150 RPM and 0.5 s pacing are not a guaranteed Vertex shared-capacity allocation.

## Per-attempt reservation and settlement

One append-only fsynced outputs/spend/ledger.jsonl covers POC runtime, evaluation and probes across runs/models. A short .lock serializes totals/reservations/settlement and releases before HTTP. A live competing writer refuses safely; crashes leave unfinished reservations held. No reset/refund command exists.

Before each paid attempt: input reserve = ceil((system_chars + user_chars) /4 *1.2). Reserve cost = estimated input at input price plus the total configured maximum output at output price, divided by one million. Decimal comparison requires existing charges + unfinished reserves + next reserve <= cap (always <= USD 10). Refusal spend_cap_reached/exit 5 precedes transport and request-attempt consumption; evaluation leaves that job pending for matching-identity resume. Fake mode/cache reuse sends no HTTP and makes no new paid reservation.

Settlement uses reservation-time prices and (prompt_token_count * input price + (candidates_token_count + thoughts_token_count) * output price)/1e6. No double counting thought tokens in the configured maximum. Valid metadata is charged even for a failing response. Successful/unknown/pre-send errors without valid usage retain the full conservative reserve. No-usage 5xx settles zero as unbilled_assumed. No-usage Vertex 429 settles zero as unbilled_vertex_non200, using the reservation's own platform. Other no-usage 4xx remain worst-case charged.

[Vertex pricing](https://cloud.google.com/vertex-ai/generative-ai/pricing) says only 200 responses are billed; the local implementation remains more conservative for other 4xx. Do not describe that provider policy as a universal automatic local refund. Settlement is idempotent; malformed events fail closed. actual_spend_usd means usage-derived cost, charged_usd includes conservative charges, reserved_uncompleted_usd is held, and remaining_usd subtracts both charges and holds.

## Thinking and JSON truncation

3.6 Flash's default MEDIUM thoughts consumed the 2048 triage output limit and truncated JSON: aborted vx36-p1, 10/23 triage schema-invalid attempts, stopped at 16 tickets. Numeric thinking_budget=1024 then produced no thought counters; that run stopped at seven tickets. The [Vertex thinking guide](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/thinking) describes thinking levels for Gemini 3 and deprecates numeric thinking budgets. Completed LOW/MEDIUM experiments used thinking_level plus required thinking_output_reserve=4096, giving triage/resolution total ceilings 6144/8192. Effective level without valid reserve is refused. Thoughts+visible output share max_output_tokens; reserve it once and settle their actual sum. A truncated response can still cost money; no automatic ceiling increase occurs.

The official Flash-Lite manifest uses default thinking (neither explicit level nor numeric budget). The numeric adapter is historical/tested at SDK boundary; it is not a demonstrated reliable Gemini 3 allocation. Existing manifests preserve the original configuration.

## Throttles and stops

Vertex transient 429 backs off 2/4/8/16/32 seconds in evaluation, 2/4 live, honoring longer Retry-After. Throttled attempts are durably counted toward --max-calls but excluded from the three non-throttled attempts per ticket. Any daily evidence, including a mixed minute/daily error, stops immediately (exit 3). Run cap exit 4 and paid cap exit 5 are resumable checkpoints; ordinary terminal per-ticket exhaustion is saved unavailable. No key/model rotation occurs. [ADR 08](decisions/08-failure-handling.md).

## Status and cost evidence

```powershell
uv run servewell spend
uv run servewell spend estimate --run-kind frozen --model gemini-3.1-flash-lite --thinking 0 --from-run dev-snap-vxlite-p1
```

The estimate uses zero extra thinking for planning, not a runtime thinking override. These commands send no model requests; spend reads totals under its local lock. Estimate accepts dev-snapshot/dev-fresh/frozen/edge and reads measured usage from named saved ledgers. Missing stage usage refuses estimation. Expected/worst estimates are planning assumptions, not reservations, credits or guaranteed bounds on arbitrary unseen input. Readiness/source identity still controls real generation. The docs executor read existing ledger bytes without acquiring/writing outputs locks and did not run these commands during dispatch 09.

2026-11-13 saved observations: Vertex usage-derived cumulative USD 2.899487 (about 2.90); official v5 USD 0.77563575 (~0.776), 365 attempts; 3.6 LOW ~0.47, MEDIUM ~0.95; Flash-Lite dev ~0.16; live demo ~0.01. Two unfinished reservations remain held at the documentation snapshot; usage-derived cost is not available room. Earlier 3.6 one-ticket estimate ~USD 0.009 triage/~0.016 resolution is historical and not the current Flash-Lite per-ticket price.

External source-lab or other project clients bypass this POC ledger. Credits/provider budgets are coordinator/owner-reported controls, not independent proof of a total-project hard cap. Preserve the USD 1 margin, account for outside usage and reconcile provider billing before claiming total project spend. No cloud billing/IAM mutation was performed by this documentation dispatch.
