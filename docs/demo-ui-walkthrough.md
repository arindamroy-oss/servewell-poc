# ServeWell browser demo

From the project root in PowerShell, with the existing project environment set up:

```powershell
uv run --no-sync python -B tools/demo_ui/server.py
```

Open **http://127.0.0.1:8765/** in a browser. Keep the terminal open. Press Ctrl+C there to stop. If a ticket is in flight, the server waits for that run to finish. If port 8765 is occupied, the launch exits and prints the address. Stop your own existing console before relaunching.

For an offline rehearsal that disables paid runs for the session:

```powershell
uv run --no-sync python -B tools/demo_ui/server.py --practice-only
```

The mode switch stays visible in every section. **Practice** uses the real workflow and a simulated model at zero cost. **Saved v8 result** opens a specific recorded real-model output at zero cost. It displays the recorded run and task. Saved, Edge cases and Results use the retained local reports and ticket outputs. **Live Vertex** uses paid Gemini 3.1 Flash-Lite against the existing readiness and shared spend ledger. Each Live run requires a fresh Check and a separate confirm click.

## Rehearse

1. Open **Demo scenarios**, load **Printer offline** and click **Check ticket**. Read the projected ticket and the zero-call indicator. Edit the input or change modes to see that Run needs a fresh Check.
2. Run it in Practice. Read the actual route and draft, then show the completed and skipped stages. Open **Sources and citations** or **SLA deadlines** if asked. Click **Approve · Requester reply** and show the simulated ticket's version increase.
3. Load **Blank receipts · INC-00248**. Open the Saved v8 snapshot and show the original `frozen-v8-vertex` run. The Fresh record for the same ID deferred. Use the task and source shown in the console when describing the result.
4. Load **Undocumented system · INC-00089** and **False asset · INC-00180** for the fixed handoff and clarification paths. Use **Simulated provider quota** for a safe deferral. Diagnostics and the draft remain available in the result. Approve only the exact action you intend to demonstrate.
5. Open **Edge cases** to show the 36 author expectations and the saved automated score of 31/36. Click a ticket to see its full output, then optionally choose **Agree** or **Concern**, add a note and save. Owner judgments persist separately under `outputs/ui-practice/edge-judgments/`. **Results** shows routing baselines, confidence intervals, unsafe L1, delivery, independent draft reviews and the matched model trial. **Guide** provides the plain-language flow and PowerShell fallback.

## Present a new panel ticket

1. Use the primary launch command. Choose **Live Vertex** and confirm the paid mode and spend balance at the top before pasting the panel's ticket as free text or one JSON object. Include only metadata the panel supplied. Paste uses Fresh intake.
2. Click **Check ticket**, show the submitted facts, then click **Run ticket** and read the paid confirmation. Confirm once. The current ticket can spend up to three runtime attempts within the existing cap.
3. Show the actual route, disposition and draft or handoff. If useful, open the source citations, SLA deadlines and raw result. Point to the simulated action and its version change after explicit approval.
4. If the ticket defers, say what made the draft unavailable, then state what human support should check next. For example, when a guard removes an unsupported escalation claim, show the missing evidence and explain that human support will take the case. A provider or quota failure stays visible in Live mode. Use a labelled Saved scenario if you need to show a recorded example afterward.

Practice and Saved put each run's local simulation under `outputs/ui-practice/runs/`. Live keeps its run files under `outputs/ui-live/runs/` and uses the shared `outputs/spend/ledger.jsonl` for paid accounting. Saved approval copies the recorded proposal into a new local simulation. The browser shows simulated ticket operations for all three modes.

For PowerShell commands for run, pending, exact-action approval, ticket versions and spend, use the in-console Guide or the [CLI walkthrough](walkthrough.md).

## Recorded browser verification

Headed Chrome exercised Practice, Saved v8, Live and the five console sections on 2026-11-20. Practice and Saved approvals showed version 0 → 1. The 36-row edge table showed 31 automated passes, and a test-owned judgment persisted after restarting the server.

| Live run ID | Ticket and observed result | Model requests | Runtime latency | Charged USD |
| --- | --- | ---: | ---: | ---: |
| `ui-l-3ff201a24da94213aaca` | New printer ticket. L1 draft guidance and simulated approval 0 → 1. | 2 | 5.954 s | 0.00519725 |
| `ui-l-e3abbb6738c14e33bb4f` | INC-00089. L2 fixed-template specialist handoff. | 1 | 2.453 s | 0.00173775 |
| `ui-l-01c096dda41249faa3cf` | New POS ticket. Final route `l1_guided` with disposition `triage_only_out_of_scope`. | 1 | 2.578 s | 0.00198700 |

The `servewell spend` reports recorded $0.008922 in charges across the three runs. The remaining balance went from $2.61253430 to $2.60361230. These are three observed outcomes. A timed rehearsal and panel-supplied tickets still need presenter verification. Provider auth and quota errors and cap refusal were verified offline with stubs.
