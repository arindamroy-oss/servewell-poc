# Running ServeWell on Windows

Open PowerShell in the folder containing `pyproject.toml` and the unpacked `repo/` dataset. Run `uv sync --locked` and check that `uv run python --version` shows 3.12.x. The first install may fetch packages and Python. [Setup and clean tests](../README.md#setup)

| Mode | Start here | What it uses |
|---|---|---|
| **Practice** | Set `$env:SERVEWELL_LLM_BACKEND = 'fake:ok'` and follow the walkthrough | Fake inference, supplied dataset, and local approval state |
| **Saved evidence** | Run `uv run servewell eval report frozen-v8-vertex frozen-v8-vertex-edge` with the inputs below | Saved Vertex outputs, replayed locally |
| **Live Vertex** | Verify paid readiness, then set `$env:SERVEWELL_LLM_BACKEND = 'real'` | Authorized Vertex inference and local approval state |

## Practice

Use the [README approval round trip](../README.md#try-the-offline-demo) for a new printer ticket. The [PowerShell walkthrough](walkthrough.md) also exercises clarification, escalation, out-of-scope triage and simulated quota failure. Keep the same PowerShell window for variables such as `$demo` and `$result`. For presenter rehearsal, see [the browser walkthrough](demo-ui-walkthrough.md).

## Saved v8 report

Bring these inputs from the authorized private evidence copy. Preserve paths relative to the workspace root.

- Under each of `outputs/eval/frozen-v8-vertex/` and `outputs/eval/frozen-v8-vertex-edge/`, include `manifest.json`, `schedule.json`, `status.json`, `requests.jsonl` and every `tickets/*.json` record.
- Keep the shipped `eval/edge_expectations.json` for the automated edge checks.
- Check `saved_tickets` and `planned_tickets` both equal 308 for the test run and 36 for edge, with zero pending. Confirm both `requests.jsonl` files exist before trusting the accounting. A missing ledger currently appears as zero attempts. The standalone summary in `outputs/smoke/` is a prebuilt report.

### Tests with saved evidence

Use the [clean-copy test command](../README.md#test-a-clean-copy) when you have only the source and dataset. The two saved UI tests use the v8 run directories and `outputs/smoke/frozen-v8-vertex-report.json` from the private evidence copy. With those inputs in place, run them directly.

```powershell
uv run pytest -q tests/test_demo_ui.py -k 'saved_output_exact_and_replay_has_new_action or edge_join_and_judgment_persists_without_touching_records'
```

The full private suite (`uv run pytest -q`) also needs the historical `tickets/*.json` directories under `outputs/eval/` for `frozen-v5-vertex`, `frozen-v6-vertex`, `dev-snap-v6-31lite`, `dev-fresh-v6-31lite`, `dev-snap-v6-35lite` and `dev-fresh-v6-35lite`. On 2026-11-20 it passed 555 tests with one opt-in live skip, including six retrieval-ablation tests.

## Lint

```powershell
uvx ruff check src tests tools
```

The root [Ruff configuration](../ruff.toml) selects `E4`, `E7`, `E9` and `F`. Frozen source has scoped exceptions for existing statement layout and import placement. `tools/demo_ui/` is excluded while the separate live track owns its unused import. The UI tests still run in the full test suite.

## Live Vertex

Use an existing authorized setup. In the private `.env` or process environment, set `GOOGLE_GENAI_USE_VERTEXAI=true`, `GOOGLE_CLOUD_PROJECT=<your-gcp-project-id>` using the authorized project, `GOOGLE_CLOUD_LOCATION=global` and `GOOGLE_API_KEY` to its private service-account-bound key. Keep the key out of console transcripts. The platform, model and key fingerprint must match `eval/readiness.json`, which also supplies pricing and pacing. The pinned SDK selects the global Vertex endpoint and charges the key’s project. [Paid readiness and operations](paid-runtime.md)

```powershell
uv run servewell budget
uv run servewell spend
```

`budget` shows planned request ceilings. `spend` reads accumulated local charges and unfinished reservations under a lock. ServeWell applies no monetary cap. To send an authorized live ticket, set `$env:SERVEWELL_LLM_BACKEND = 'real'` in that PowerShell and use a fresh run ID and the actual incident text. Return to `fake:ok` for practice. [Unseen-ticket command](walkthrough.md#1-4-min-unseen-printer-ticket)

## Troubleshooting

| Symptom | Check |
|---|---|
| `uv` is unavailable or Python is the wrong version | Reopen PowerShell after installing uv, then check `uv --version` and `uv run python --version`. |
| Report cannot find `outputs/eval/…/manifest.json` | Check the two private run paths above. The clean copy can still run the fake demo and show the recorded results in [Evaluation](evaluation.md). |
| Live readiness or key identity is rejected | Confirm the active project and key match the recorded setup with the coordinator. For an immediate local demo, select `fake:ok`. |
| Pending action is missing | Check the current run ID, ticket ID, route, disposition and proposal kind. Approval applies the selected action to the local simulator. |
