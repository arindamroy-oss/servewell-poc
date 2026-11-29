# ADR 08: durable attempts, Vertex throttles and spend accounting

## Context

429/503/504, local pre-send schema failures and crashes need factual classification, auditable reservations and recoverable stops. Vertex shared-capacity 429 differs from daily quota evidence.

## Decision

Fsync every attempt before transport, disable hidden SDK retries and distinguish planned HTTP from known transmission/response. Ordinary non-throttled attempts retain a three-per-ticket ceiling across stages and at most one ordinary retry total. Pre-send invalid requests fail without a transport retry; uncertain reservations remain consumed. No automatic key/model rotation.

**Vertex transient 429:** backoff 2/4/8/16/32 s in evaluation, 2/4 s live; honor a longer Retry-After. These attempts carry throttled=true, are excluded from the per-ticket ceiling, but every reservation counts toward --max-calls and any spend hold. Any per-day evidence, including mixed daily+minute payloads, stops immediately (exit 3), with no throttle backoff. This is not an unbounded loop; request caps remain effective. Legacy Developer API live quota defers and evaluation minute quota uses its bounded wait policy.

Run-wide request limit checkpoints exit 4. Evaluation preserves pending work for matching-identity resume. Terminal non-throttled per-ticket exhaustion writes an immutable unavailable output with its last factual reason so later jobs can progress. An ordinary ticket run returns a ticket outcome, including safe deferral. Exit 5 recorded monetary cap refusals before the cap was removed on 2026-11-27.

## Billing policy and implementation boundary

[Vertex pricing](https://cloud.google.com/vertex-ai/generative-ai/pricing) states non-200 requests are unbilled. The implementation conservatively specializes **429 without usage** to zero (unbilled_vertex_non200), based on the reservation's own platform. No-usage 5xx settles zero as unbilled_assumed; other no-usage 4xx/pre-send/unknown errors still consume their worst-case reserve. Valid usage is charged from metadata. Thus provider non-200 pricing is not a claim that every non-200 is refunded by the local ledger. See [spend.py](../../src/servewell/spend.py) and [paid operations](../paid-runtime.md).

## Evidence (measured)

Failure-handling tests and their recheck cover mixed quota, reservation-platform settlement, pinned enterprise mode and reserve validation (the local execution record). Official v5 completed 308 runs with 365 attempts and zero throttled attempts; real throttle recovery is not demonstrated by that run. Saved fake:quota demonstration safely defers with no draft; this is an explicit synthetic failure. Frozen-v2's separately disclosed availability retries are historical supplementary evidence, not mutation of official outputs.

## Alternatives

Invisible/unbounded retries; count capacity throttles as ordinary ticket failures; reset ledgers on resume; auto-switch credentials.

## Tradeoffs

Crashes leave uncertain reservations unsettled. Cache needs matching identity. Changed source or configuration requires a new run. Corrupt ledgers fail closed. Spend accounting covers attempts sent through this application. Provider billing and quotas apply independently.

## Revisit-when

A production queue provides deadlines, cancellation and provider-specific policy. Preserve request limits and auditable idempotency.
