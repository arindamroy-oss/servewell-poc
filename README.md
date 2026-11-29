# ServeWell IT support POC

A local, draft-only receipt-printer assistant: accept unseen tickets, enrich them with asset/store/SLA/history data, retrieve KB sections and propose cited guidance or an L2 handoff. Other IT incidents receive triage only. Approval changes a local simulation; no real helpdesk or device is modified.

Official candidate **frozen-v8-vertex**: `gemini-3.1-flash-lite`, paid **Vertex AI/global**, prompt `servewell-v3`. Saved routing **128/154 snapshot (83.12%)**, **117/154 fresh (75.97%)**; draft delivery **14/154 each**. Pilot runbook hit@3 **25/26, 26/26**, recall@5 **0.6410, 0.6628**. Latency p50 **2.406 s**, p95 **7.87075 s**, N=308. These are measurements, not guarantees of resolution.

Evaluated as frozen-v8-vertex; shipped as v8.1 (config-only: project ID and key path moved to local configuration; replay over 344 tickets identical, zero model calls; see docs/reviews/v8.1-replay-equivalence.md).

Usability history: **v5 1/10 recorded FAIL (accepted review); v6 5/10 independent; v7 9/10 seeded, 27/29 full pool independent; v8 10/10 seeded sample, 25/26 full pool (final independent review)**. Unsafe L1 is **1/101 overall per task**, **1/13 per pilot slice**. A timed end-to-end run, qualitative edge judgments and pilot acceptance with client-supplied tickets remain pending. [Evaluation](docs/evaluation.md), [four-candidate comparison](outputs/smoke/v8-results-comparison.md).

Guard fixes were informed by seen frozen-test drafts: **post-test tuning, not a new blind test**. V6–v8 prompt bodies and substantive inputs match, but full request hashes differ because the system includes the experiment marker. Routing output varies between runs under that confound; unsafe-L1 also depends on guard delivery. All earlier candidate evidence is retained.

## Setup

Open PowerShell in the folder containing `pyproject.toml` and `uv.lock`. In a fresh clone, unpack the supplied challenge dataset under `repo/`. Install uv if needed and reopen PowerShell so it is on your path. Keep the supplied dataset at `repo/phdata-ml-pc-india-7e93e7a8beac/`, including `tickets/train/`. The first sync may download Python 3.12 and dependencies. [uv installation](https://docs.astral.sh/uv/getting-started/installation/)

```powershell
uv --version
uv sync --locked
uv run python --version
```

Expect Python 3.12.x. Practice, tests on a clean copy and saved report replay can run without a `.env` or a cloud account. See the [run guide](docs/run-guide.md) for all three modes.

## Test a clean copy

```powershell
$evidenceTests = @(
    '--deselect=tests/test_demo_ui.py::test_saved_output_exact_and_replay_has_new_action'
    '--deselect=tests/test_demo_ui.py::test_edge_join_and_judgment_persists_without_touching_records'
    '--deselect=tests/test_r09.py::test_all29_replay_accounts_for_every_deferral_and_refuses_overwrite'
    '--deselect=tests/test_v7_replay.py::test_all_v6_pilot_and_dev_drafts_replayed_once_without_overwrite'
)
uv run pytest -q @evidenceTests
```

Expect four evidence-dependent tests deselected and one live test skipped. For the full private suite and its input paths, see [tests with saved evidence](docs/run-guide.md#tests-with-saved-evidence).

## Try the offline demo

```powershell
$env:SERVEWELL_LLM_BACKEND = 'fake:ok'
$demo = 'readme-' + [guid]::NewGuid().ToString('N').Substring(0, 10)
$result = uv run servewell run --text 'Receipt printer offline. USB cable is connected.' --store SW-0007 --asset PRN-0007-P1 --priority P2 --category Printers --run-id $demo | ConvertFrom-Json
$result.outcome
$result.draft.requester_reply
```

Expect a new ticket ID in `$result.ticket_id`, `l1_guided / draft_guidance` and a requester draft. Fake responses exercise the local pipeline without a model call.

```powershell
$pending = uv run servewell pending | ConvertFrom-Json
$ours = @($pending.actions | Where-Object { $_.run_id -eq $demo -and $_.ticket_id -eq $result.ticket_id -and $_.kind -eq 'reply_requester' })
if ($ours.Count -ne 1) { throw 'Expected one pending requester reply for this demo ticket.' }
$ours[0].content | ConvertTo-Json -Depth 20
uv run servewell show-ticket $result.ticket_id
```

After reviewing the proposed reply, apply it to the local simulation.

```powershell
uv run servewell approve ($ours[0].action_id)
uv run servewell show-ticket $result.ticket_id
```

The new ticket starts at version 0. Approval returns `status=applied` and advances it to version 1 with the action ID in `applied_action_ids`. The [walkthrough](docs/walkthrough.md) adds false-asset clarification, undocumented-system escalation, mixed requests, POS triage and a simulated quota failure.

## Replay the saved v8 evaluation

If you have access to the private evidence, place the two v8 run directories under `outputs/eval/` using the [saved-input checklist](docs/run-guide.md#saved-v8-report). Then run the report. The command recalculates metrics from saved model outputs without any new inference. If you have a clean copy without saved evidence, use the results in [Evaluation](docs/evaluation.md).

```powershell
uv run servewell eval report frozen-v8-vertex frozen-v8-vertex-edge
```

## Run live

Use the browser demo for Live or the PowerShell walkthrough as the fallback. Both require authorized Vertex credentials and matching readiness. ServeWell applies no monetary cap. `uv run servewell spend` reports local paid usage. Provider quotas and request limits still apply. [Browser demo](docs/demo-ui-walkthrough.md), [PowerShell walkthrough](docs/walkthrough.md#separately-authorized-live-run), [live setup](docs/run-guide.md#live-vertex), [paid operations](docs/paid-runtime.md)

## Evidence and navigation

| Read | Purpose |
|---|---|
| [Architecture](docs/architecture.md) / [ADRs](docs/decisions/README.md) | Ownership, lifecycle and decisions |
| [Code tour](docs/code-tour.md) | Module boundaries, ticket flow and where guardrails run |
| [Evaluation](docs/evaluation.md) / [latest measured report](outputs/smoke/frozen-v8-vertex-report.json) | V8 results and immutable v5/v6/v7 history |
| [v8.1 replay equivalence](docs/reviews/v8.1-replay-equivalence.md) | Configuration release and cache-only comparison |
| [V8 test and edge report](outputs/smoke/frozen-v8-vertex-report.json) | 31/36 automated edge checks, 36 qualitative judgments pending |
| [Walkthrough](docs/walkthrough.md) / [design Q&A](docs/defense-guide.md) | Demo commands, live evidence, design questions and answers |

Ignored private `outputs/eval/<run>/` holds manifests, schedules, request ledgers and immutable ticket results; `traces/` audit traces, `smoke/` reports and demo transcripts, `itsm/` simulated journal/state, `spend/` cumulative accounting. Private evidence must accompany private review. Credentials and original challenge documents remain local.

## Limits

Synthetic labels and analyst worklogs constrain generalization. Routing is not resolution: overall delivery is 14/154 in each task (v8), with broad non-printer triage outside the guidance pilot. Lexical grounding can reject valid prose and miss unsupported meaning; every draft needs approval. Edge misses are documented without tuning on frozen cases. Business-hour SLA arithmetic, production ITSM, identity/access controls, load, ROI and human usability remain unmeasured or pending.
