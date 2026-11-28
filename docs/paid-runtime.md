# Paid Vertex readiness, thinking and spend accounting

The current setup uses Vertex AI global with `gemini-3.1-flash-lite` and default thinking. The owner removed ServeWell's monetary cap on 2026-11-27. Browser Live requires confirmation for each ticket. Provider billing and quota controls apply independently. [Setup](../README.md#setup), [model decision](decisions/04-model.md), [results](evaluation.md)

## Readiness and identity

Platform is recorded in readiness and manifest: name vertex, project <your-gcp-project-id>, location global. Model/key fingerprint, split/ledger hashes, pacing and measured limits remain required. Runtime and probe reject platform mismatch. Only global is supported. Pinned google-genai 3.2.0 uses enterprise=True (explicitly False in Developer API mode) to prevent ambient endpoint switching. Billing follows the restricted service-account-bound key's project, not an SDK project argument.

The current paid readiness fields include the following fragment.

```json
{
  "tier": "paid",
  "price_per_million": {"input": 0.25, "output": 1.50},
  "pricing_source": "https://cloud.google.com/vertex-ai/generative-ai/pricing",
  "pricing_checked_at": "2026-11-13",
  "platform": {"name": "vertex", "project": "<your-gcp-project-id>", "location": "global"}
}
```

Prices must be positive and finite. The pricing source must use HTTPS and the recorded date must be current or earlier. `manifest.billing` includes the paid tier, prices and pricing provenance. ServeWell ignores any legacy `spend_cap_usd` in readiness, so an existing readiness file needs no cap-related edit. The new source and billing fields create a new manifest identity. Start a new run under that identity. Saved reports and archived manifests retain their original identity. The 150 RPM and 0.5 s pacing are local settings. Vertex allocates shared capacity independently.

## Per-attempt reservation and settlement

One append-only, fsynced `outputs/spend/ledger.jsonl` covers POC runtime, evaluation and probes across runs and models. A short lock protects reads and writes and releases before HTTP. A competing live writer receives a lock error. Crashes leave the affected reservations unsettled. Existing ledger entries are read in place, including entries with the old cap field.

Before each paid attempt, ServeWell estimates input tokens as `ceil((system_chars + user_chars) / 4 * 1.2)`. It records the cost of that estimated input and the configured maximum output at their respective prices. Earlier charges and unsettled reservations do not affect permission to send a new attempt. Fake mode and cache hits create no paid reservations.

Settlement uses reservation-time prices and (prompt_token_count * input price + (candidates_token_count + thoughts_token_count) * output price)/1e6. No double counting thought tokens in the configured maximum. Valid metadata is charged even for a failing response. Successful/unknown/pre-send errors without valid usage retain the full conservative reserve. No-usage 5xx settles zero as unbilled_assumed. No-usage Vertex 429 settles zero as unbilled_vertex_non200, using the reservation's own platform. Other no-usage 4xx remain worst-case charged.

Settlement is idempotent. Malformed events fail closed. `actual_spend_usd` means usage-derived cost, `charged_usd` includes conservative charges, and `reserved_uncompleted_usd` tracks pending estimates separately. `application_spend_policy` reports `uncapped`. [Vertex pricing](https://cloud.google.com/vertex-ai/generative-ai/pricing)

## Thinking and JSON truncation

3.6 Flash's default MEDIUM thoughts consumed the 2048 triage output limit and truncated JSON: aborted vx36-p1, 10/23 triage schema-invalid attempts, stopped at 16 tickets. Numeric thinking_budget=1024 then produced no thought counters; that run stopped at seven tickets. The [Vertex thinking guide](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/thinking) describes thinking levels for Gemini 3 and deprecates numeric thinking budgets. Completed LOW/MEDIUM experiments used thinking_level plus required thinking_output_reserve=4096, giving triage/resolution total ceilings 6144/8192. Effective level without valid reserve is refused. Thoughts+visible output share max_output_tokens; reserve it once and settle their actual sum. A truncated response can still cost money; no automatic ceiling increase occurs.

The official Flash-Lite manifest uses default thinking (neither explicit level nor numeric budget). The numeric adapter is historical/tested at SDK boundary; it is not a demonstrated reliable Gemini 3 allocation. Existing manifests preserve the original configuration.

## Throttles and stops

Vertex transient 429 backs off 2/4/8/16/32 seconds in evaluation and 2/4 live, honoring longer Retry-After. Throttled attempts count toward `--max-calls`. The per-ticket allowance counts three non-throttled attempts. Any daily evidence, including a mixed minute/daily error, stops immediately (evaluation exit 3). Evaluation's run-wide request limit checkpoints with exit 4. Terminal per-ticket exhaustion is saved as unavailable. [Failure handling](decisions/08-failure-handling.md)

## Status and cost evidence

```powershell
uv run servewell spend
uv run servewell spend estimate --run-kind frozen --model gemini-3.1-flash-lite --thinking 0 --from-run dev-snap-vxlite-p1
```

Both commands run offline. `spend` reads totals under its local lock. `spend estimate` reads measured usage from named saved request ledgers and accepts `dev-snapshot`, `dev-fresh`, `frozen` and `edge`. It requires measured usage for each included stage. The example assumes zero extra thinking for the estimate. Expected and worst-case estimates describe planning scenarios based on observed inputs.

On 2026-11-13, the saved Vertex ledger recorded USD 2.899487 in usage-derived cumulative cost and two unfinished reservations. Official v5 recorded USD 0.77563575 for 365 attempts. The 3.6 LOW and MEDIUM trials recorded about USD 0.47 and 0.95, respectively. Flash-Lite dev recorded about USD 0.16 and the live demo about USD 0.01.

For total project spend, reconcile against provider billing, which also includes activity from other clients on the same project.
