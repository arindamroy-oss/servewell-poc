# ServeWell code tour

Evaluated as frozen-v8-vertex; shipped as v8.1 (config-only: project ID and key path moved to local configuration; replay over 344 tickets identical, zero model calls; see docs/reviews/v8.1-replay-equivalence.md).

The receipt-printer pilot runs a deterministic workflow around typed model responses. A ticket can produce a cited requester draft, a specialist handoff or a deferral. A human decides whether to apply a proposal to the local ITSM simulator.

```text
src/servewell/   Ticket workflow, policy, model boundary and local persistence
  evaluation/    Split, baselines, metrics, experiment execution and report replay
repo/            Supplied KB, tickets, labels and structured tables
eval/            Split, edge expectations, readiness and frozen manifests
tests/           Unit, integration, regression and opt-in provider checks
tools/           Demo and verification entry points
docs/            Architecture, decisions, walkthrough and evaluation
presentation/    Deck source and exports
outputs/         Ignored run, trace, simulation, spend and saved evidence state
```

Source paths below are relative to [src/servewell/](../src/servewell/).

| File | One job | Read here |
|---|---|---|
| `cli.py`, `runtime_cli.py` | Translate PowerShell arguments and dispatch the command | `main`, `dispatch` |
| `agent.py` | Own the ticket workflow and its two conditional model stages | `Runtime.run_ticket` |
| `intake.py` | Validate JSON/text, control snapshot/fresh visibility and determine pilot scope | `accept_json`, `scope_after_triage` |
| `data.py`, `enrich.py`, `tools.py`, `history.py` | Load local records, join asset/store/version evidence, resolve SLA and bound visible history | `load_tickets`, `enrich`, `Tools.sla`, `History.related` |
| `kb.py`, `retrieval.py` | Chunk Markdown by heading, rank with in-memory BM25 and assemble bounded context | `chunk_document`, `Retriever.rank`, `Retriever.assemble` |
| `prompts.py`, `llm.py` | Define typed triage and resolution contracts and run inference through one boundary | `Triage`, `Resolution`, `LLM.request` |
| `citations.py`, `guardrails.py` | Resolve short citation labels to section IDs and check the draft against its evidence | `resolve_citations`, `check_resolution`, `validate_package` |
| `outcome.py` | Apply first-match route and delivery rules, then check that a delivered draft has a matching proposal | `resolve_outcome`, `confirm_delivery` |
| `itsm.py`, `audit.py` | Journal simulated proposals and decisions and persist the trace | `ITSM.propose`, `ITSM.decide`, `write_trace` |

## Where the safeguards run

- **Intake and retrieval.** `intake.py` projects allowed fields. `history.py` bounds cross-ticket lookups by time. `retrieval.py` caps assembled KB context at an estimated 6,000 tokens. `outcome.py` applies scope, missing-asset and low-retrieval-support rules before resolution. Low model confidence adds a review flag.
- **Grounding and audience.** `guardrails.py` checks citations, technical claims and package completeness. `facts.py`, `impact.py` and `escalation_criteria.py` verify attempts, quoted impact and escalation basis. `printer_policy.py`, `paper_sequence.py`, `power_sequence.py` and `requester.py` enforce printer policy, sequencing and staff-facing rendering.
- **Execution and audit.** `manifest.py`, `llm.py`, `quota.py` and `spend.py` bind model identity, classify failures, bound attempts and record paid cost. `itsm.py` applies an approved action once to the local ticket state and recovers approved work after interruption. `audit.clean` excludes named secret and label fields, so free-text traces still require private handling.

Keep responsibilities focused and route/action decisions in code. Ticket inference enters through `LLM.request`. The workflow never sends actions to a real ITSM system.

## Run the checks

Use the [README clean-copy tests](../README.md#test-a-clean-copy). The full private suite passed 555 tests with one opt-in live skip on 2026-11-20, including six retrieval-ablation tests. The root Ruff gate passed on the same date. It covers the runtime, tests and maintenance tools, with scoped layout exceptions for frozen source and the live demo console excluded. [Lint scope](run-guide.md#lint),

The evaluation commands compute deterministic baselines and dev retrieval metrics locally. Replay the frozen test metrics from the [two saved v8 run directories](run-guide.md#saved-v8-report). [Evaluation methodology and results](evaluation.md)

```powershell
uvx ruff check src tests tools
uv run servewell eval baselines --split test
uv run servewell eval retrieval --split dev --task fresh
uv run servewell eval report frozen-v8-vertex frozen-v8-vertex-edge
```
