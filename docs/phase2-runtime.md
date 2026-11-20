# Phase 2 runtime — fake-backend verification


Dispatch 07 adds [paid readiness and cumulative spend accounting](paid-runtime.md). Exit 5 means spend_cap_reached before a paid attempt, with pending/resumable evaluation. Free manifests omit paid fields and unset thinking budget; historical records are preserved. The coordinator must measure the new model/readiness separately and account for any shared-project traffic outside this CLI.

Current configuration: timeout **60000 ms**, prompt **servewell-v3**, floor 1.0 and confidence 0.7. Official v8 runs on paid Vertex/global. Prior Phase 2 commands/defaults below are historical; read [evaluation](evaluation.md), [walkthrough](walkthrough.md) and current readiness instructions before copying generation commands. R13 sample gate passes; the timed rehearsal remains pending.

This implements the approved two-stage workflow, source-quoted printer policy, deterministic guardrails/outcomes, simulated ITSM, durable request accounting, manifests and evaluation commands. Dispatch 02 made no live model calls and read no keys. R01-01/02/03/04 are fixed; the new `outputs/eval/offline-phase1/retrieval-dev-snapshot-r01.json` exactly matches the original report.

## Run and approve a fake draft

From the outer project directory in PowerShell:

```powershell
uv sync --locked
$env:SERVEWELL_LLM_BACKEND = 'fake:ok'
uv run servewell run --text 'Receipt printer is offline' --store SW-0007 --asset PRN-0007-P1 --priority P2 --category Printers
uv run servewell run 'repo/phdata-ml-pc-india-7e93e7a8beac/tickets/train/INC-00089.json'
uv run servewell pending
uv run servewell approve <action_id>
uv run servewell reject <other_action_id>
uv run servewell show-ticket <ticket_id>
```

`run` accepts a JSON file or `--text` and optional `--store --asset --priority --category --opened`. `--task fresh` is the default; snapshot imports retain only observation-visible analyst worklogs. Missing priority stays unknown and has no SLA. Missing printer assets force clarification. Unknown systems force a template L2 handoff; false/conflicting asset IDs force clarification. Mixed tickets add a separate non-IT redirect. Out-of-scope issues receive triage only.

Every action is pending. Approval applies exactly one local simulated comment or assignment; rejection prevents later approval. No device or real ITSM operation exists. `reset-sim --yes` clears exactly `outputs/itsm/`, preserving traces/cache/evaluation. Do not reset another person's simulation merely to run a test.

Fake failure modes are `fake:quota`, `fake:timeout` and `fake:call2_fail`. Each output and trace identifies the fake backend. Actual model requests are possible only with the real backend, a recorded free-tier readiness decision and a matching split/key fingerprint; dispatch 02 did not exercise that boundary. Clear the process variable with `Remove-Item Env:SERVEWELL_LLM_BACKEND` only when explicitly preparing a live run.

## Evaluate and resume

```powershell
uv run servewell eval routing --task snapshot --split dev --max-calls 80 --run-id fake-dev-example
uv run servewell eval report fake-dev-example
```

`--max-calls` counts all reserved attempts across resumes, including failures, timeouts and interrupted requests. Cache hits are free. Repeat the identical command/run ID with a sufficient total cap to resume; current source/configuration must match. Exit 4 means budget exhaustion, exit 3 means quota checkpoint/stop. A partial result is never reported as success. Reports disclose missing outputs and use the complete schedule as denominator; pending rows are unavailable lower-bound placeholders, not fabricated completed ticket records.

Run-wide cap exhaustion is resumable with exit 4. Exhausted per-ticket allowance is terminal: save that ticket's unavailable outcome once, preserving the last factual failure, without resetting its attempts. A final daily quota failure can both save this terminal ticket and stop with exit 3; the next resume skips it and reaches later jobs. Where an interrupted request has no recorded completion/factual failure, `llm_interrupted` explicitly records the uncertainty. No fourth attempt is issued.

Local SDK/config/schema-conversion failures are `llm_request_invalid`, not server errors. They are non-retryable and count as unavailable. Their reserved attempt still consumes budget, while the completion records `http_request=false` and no HTTP status. A real reservation records intended HTTP separately and does not claim a request was sent before that is known. Received responses retain their HTTP status even if output validation fails.

The SLA response shape is fixed: `sla_due_times.status` is `available`, `SLA unavailable` or `unknown`, with `first_response_due`, `resolution_target_due` and `escalation_to_l2_due`. Available dates must match the CSV exactly; unknown/unavailable has null date fields. Missing status is invalid; explicit unknown adds a collect-before-handoff item. All response/nested models have an offline Developer API SDK conversion test. This validates the pinned adapter, not live API acceptance; the coordinator owns the live smoke.

Requester summaries are rendered deterministically from traceable reported symptoms, the affected asset and verified prior attempts, addressed to store staff. Model-authored summary text is retained in raw evidence only. The safety block precedes all model-authored action steps. Prohibited-action negation is checked at the action; ambiguous compounds fail closed. Paper widths and other units normalize spaces, hyphens, NBSP and Unicode dashes. Cross-make printer references are dropped against the CMDB make and source-verified KB aliases, with review required. Package error codes require exact code-token membership in allowed factual sources; prefixes and embedded identifiers do not match.

Contradictory triage fields yield human triage with explicit review overrides. Delivered guidance/escalations require matching validated drafts and proposals; the runtime asserts this before writing proposals and marks `delivery_validated`. Reports require that proof, and verify matching artifacts when available. Historical disposition strings without validation evidence are not assumed delivered.

Negation shares scope over `or`/`nor` actions in the same sentence (for example, "Do not touch the head or use sharp objects"). New sentences, semicolons and comma-plus-imperative/and clauses start new instructions; ambiguous cases remain fail-closed. Smoke-05's exact safe instruction and all R02 unsafe controls are offline regressions.

Dispatch 03b rejects multiple negation/avoidance operators in the same action scope and permits determiners in direct prohibitions. Width checks and factual specifics share canonical millimetre/millimeter/mm and inch/inches/in/quote-symbol forms, including existing separator variants. KB-grounded product aliases accept internal spaces, hyphens or no separator while retaining outer identifier boundaries. Error-code syntax stays narrow; Unicode-adjacent letters/digits cannot support a truncated code.

Dispatch 04 selects prompt `servewell-v2` for coordinator dev pass 2. Both model-facing contexts use local C1..Cn labels in assembled order; prior triage citations are relabeled for call 2. Runtime maps model labels to immutable chunk IDs before validation. Unknown labels fail grounding. Trace fields `citation_labels` and `citation_mappings` retain the label/source mapping, while `raw_resolution` preserves model labels and validated drafts cite chunk IDs. Existing internal source IDs are still accepted; fabricated hashes remain invalid.

L2 executive_summary/store_impact accept narrative paraphrases with lexical support >=0.5 against the ticket projection and CMDB/store values, supported code/ID/version/size specifics, and safety/audience checks. KB text alone cannot ground these narrative facts. Exact asset/error-code/priority/SLA checks and missing-versus-unknown behavior remain. The deterministic undocumented-system template (precedence 3, `agent._template`) was changed on 2026-11-19. `store_impact` holds verbatim clauses from the requester's description that state an explicit business consequence (orders, customers, payments, service, shift close, manual work), quoted and attributed (`impact.stated_impact`). If a sentence names another source (an analyst, a manager, "they say"), a guess ("suspect", "appears", "not sure") a wider scope ("all stores"), a plan or test, an estimate or a report, nothing from that sentence is quoted. Within other sentences, attempt clauses and negated clauses are excluded. Ticket history is never used. When in doubt, the field stays unknown and is collected. So some real consequences are deliberately missed, for example when the cause is described as uncertain in the same sentence. **Residual risk:** this is a finite cue list. A sentence phrased with an unlisted cue can still be quoted, verbatim and attributed, as impact. The L2 human approval step is the backstop. A model-proposed, code-verified quote is the planned robust replacement (separate dispatch). A leading technical symptom is trimmed off. If a quote would fail the package checks, the template drops it and collects the field instead of deferring. This is a conservative keyword heuristic, not semantic understanding. Audit over the 256 shipped descriptions: `outputs/smoke/handoff-fix-20261119/impact-audit.txt`. `steps_already_tried` holds only verified attempts with provenance. Anything absent stays `unknown` and becomes a `collect before handoff` item; missing attempts are never rendered as "nothing tried". Evidence: `outputs/smoke/handoff-fix-20261119/`, tests `tests/test_handoff.py`. Triage prompt v2 cites KB routing policy for met escalation criteria, exhausted L1/current-worklog recommendations (if present, snapshot only), hardware/service needs and bounded clarification. Retrieval floor 1.0 and confidence 0.7 remain unchanged pending coordinator dev calibration. Offline implementation tests do not establish improved routing or delivery metrics.

Tried steps use constrained `source_kind` (`ticket.description`, `ticket.subject`, `ticket_history`) and optional `history_index`. One verifier checks text against the preferred source then all visible requester sources, recording the source actually matched. Incorrect/legacy source hints cannot make unsupported text valid. Runtime verification feeds the summary and next model stage; package checks use the same fallback and persist corrected provenance. Unmatched attempts are rejected/reviewed. The model's invented "off for 10 seconds" is not accepted merely because the ticket mentions turning the printer off and on once.

`eval freeze --name <name>` writes an immutable manifest. `eval run-frozen --manifest <name> --max-calls N` runs both snapshot and fresh tasks on the frozen test split once, with identical-manifest resume only. `eval edge --manifest <name> --max-calls N` runs the edge set. `eval report <run_id>...` recomputes from saved outputs without model/network calls. It separates raw versus augmented retrieval, route correctness versus delivery, baselines, coverage, safety, failure reasons, draft review frame/shortfall and latency. Qualitative author-written edge expectations remain pending human judgment rather than automatic passes.

Do not run the actual frozen test commands during dev tuning. Phase 2 CLI validation used an isolated synthetic corpus, copied temporary readiness/split and fake manifests. The real 154-ticket held-out retrieval candidate was not scored. Fake predictions and fake latency are not model-quality evidence.

## Lifecycle and limits

- Once per run: verify readiness/manifest, acquire one ledger writer lock, load tables/history/KB and build in-memory BM25. No service, listener, watcher or background process is started.
- Once per task+ticket: project intake, enrich, retrieve, triage, decide scope/SLA/precedence, optionally resolve, validate, propose and trace. Snapshot and fresh are distinct ticket runs.
- At most three transport attempts: call 1 plus call 2 plus one retry total, in either stage. A call-1 retry can precede call 2; no independent third stage or fourth attempt is allowed. Every attempt is fsynced before sending. SDK retries are off. Fake attempts exercise accounting but issue no HTTP requests and do not incur real pacing delays.
- Real pacing follows readiness (5 seconds). Live 429 s never retry; eval daily/unclassified 429 s checkpoint and stop. Minute limits wait once (at most 60 seconds) within the same retry ceiling. Keys/models/projects never switch automatically.
- HTTP timeout defaults to 30000 ms. Optional process variable `SERVEWELL_HTTP_TIMEOUT_MS` sets a positive integer; the effective value is frozen into the manifest/request fingerprint and recorded in the ledger (and probe metadata). Changing it changes run identity and cannot silently alter a frozen resume. Dispatch 03 did not change the default or run a live timeout experiment; the coordinator measures before deciding on an override.
- Once per action: short ITSM writer lock, approved journal event, atomic state application, applied event. On restart, approved-but-unapplied work recovers idempotently. A live lock refuses another writer; stale identity is logged and reclaimed. A damaged final journal line is quarantined; interior damage stops writes.
- Durable state: ignored `outputs/runs/`, `outputs/eval/`, `outputs/traces/`, `outputs/llm_cache/`, `outputs/itsm/`; frozen manifests in `eval/manifests/`. Completed per-ticket outputs are immutable. Corrupt request ledgers fail closed rather than silently discarding reservations.

Retrieval floor 1.0 is an initial uncalibrated value; dev selection remains Phase 3. Lexical support, polarity and prohibition checks are deterministic heuristics, not semantic proof. CSV intake deadlines and SOP L2 clocks stay separate; business-hour arithmetic is not implemented. The driver audience rule and fixed paper-width conflict apply before any requester draft. Owner draft review, live runtime behavior, model quality, live latency, deck and rehearsal are not accepted by fake tests.

Residual limits include paraphrases and complex negation beyond the bounded patterns, unlisted product aliases and units, and non-ASCII code syntax. Token overlap/source occurrence verifies textual support rather than semantic entailment. These controls may both drop valid guidance and miss unsupported meaning; human approval remains mandatory. Per the coordinator, 03b is the final adversarial-hardening round before Phase 3; further heuristic gaps are recorded as limits rather than expanding this parser.

## Verification

`uv run pytest -q` runs offline tests; the live gate is skipped by default. The later explicit live check is `uv run pytest -q -m live --run-live` with the real backend and separately authorized request budget. It was not run in dispatch 02.

During dispatch 04's dev-only boundary, run `uv run pytest -q -k 'not test_baseline_all220_and_split_denominators'`. That existing baseline test scores all labeled tickets including the held-out split and is intentionally deselected during tuning. Synthetic evaluation tests still exercise freeze/resume/report contracts without real held-out candidate evaluation. The two named saved dev-pass-1 packages were revalidated offline without rewriting their evidence.

CLI transcripts and exit codes are in `outputs/smoke/phase2-synthetic-cli-*.json` and `phase2-demo-cases-*.json`; they identify which inputs/state were synthetic or isolated. Crash, lock, reset, R1/R3, quota-envelope and accounting-boundary tests use Windows-native Python through uv. See [the acceptance checklist](acceptance-checklist.md) for remaining gates.


## Dispatch 10: v6 draft-quality candidate (offline implementation, not frozen)

The owner accepted the independent v5 usability result of 1/10, below the 8/10 gate. The changes below address its accepted blocker classes, not a measured v6 usability score. V5 evidence/owner packet/reviews stay immutable. The coordinator owns the live dev trial, model choice and new freeze. Source/config/schema identity deliberately refuses frozen-v5 resume; do not bypass that refusal.

**Power sequencing.** After filtering, a deterministic pass starts on and walks the safety block then requester actions. It inserts verbatim, loader-verified KB power-off before physical work or restore before powered actions (reconnect when the printer was unplugged), resolved from the full KB chunks of the cited or printer docs, with source IDs and power_sequence_repaired. Missing applicable quotes give power_sequence_unresolved and grounding_failed deferral. Inserted transitions do not count toward the two-action delivery minimum. The FAQ no-force/stop-and-contact-IT prohibition accompanies jam content.

**Escalation facts.** Criteria with unsupported after/following/despite actions or blank/no-output claims are removed and recorded as dropped_criteria/criterion_precondition_unsupported; criterion_dropped requires review. All-L1-completed claims need explicit visible history. An explicit escalation/remote-diagnostic/on-site request can use the contextual SOP Customer requests escalation criterion; absent a supported basis, the package defers. Servewell-v3 asks for fact-conditioned criteria and an encoding next step for garbled output where encoding correction is not verified.

**Internal notes.** Draft notes are deterministic: delivered actions/citations, agent-only items, drop reasons, safety/conflict notes and pending approval for L1; prepared-package/specialist next steps for L2. Model free text remains model_work_note_unverified in the trace, never published as the work note. Fixed width values are withheld except the existing documentation-conflict line. Supported firmware-history facts retain source_kind/history_index, without appearing at fresh intake.

**Advice versus attempts.** Verified history steps now carry status advised/done, derived from the matched source note. Advice without a completion cue is displayed as a previous suggestion, not an action the requester already tried. Only done items suppress repeated steps or enter the specialist package's steps_already_tried. Unknown attempts remain collect items.

**Requester usability.** Unsupported dangling references and undefined comparisons are removed; actionable sentences in a mixed item can survive a dropped reference sentence. Factory resets/default restoration and IT-gated software changes go to agent-only notes with approval required. Requester text omits raw chunk IDs/local labels (citations remain in note/trace), preserves the paper-width verification line and ends with a fixed report-back/stop-further-fixes instruction. INC-00316 retains its supported paper check/no-force warning and stays deliverable.

**Impact quote.** Triage proposes stated_impact_quote as exact requester-description text (or empty). Code normalizes whitespace, verifies it is a substring, checks full source-sentence attribution/guess/wider-scope vetoes plus clause attempt/negation vetoes, then applies narrative safety/fact checks. Invalid/empty quotes become unknown plus collection. The rule module never selects a substitute quote. Fake backend defaults empty and has an explicit test proposal hook.

Offline regression fixtures live in tests/fixtures/v5_review. `uv run pytest -q tests/test_v5_review_regressions.py tests/test_v6_quality.py tests/test_handoff.py` checks seen-case repair/deferral and synthetic boundaries. `uv run python -X utf8 tools/replay_v5_quality.py` writes a new exclusive outputs/smoke/v6-fix-replay directory with human-readable before/after plus machine guard records; it is explicitly not a model run, held-out evaluation, or owner verdict. Do not rerun into an existing directory or modify original outputs. Prompt is servewell-v3; policy/guard/render identities also change.


### Dispatch 10b / R09 corrections

This section supersedes dispatch 10's context-only power/SOP wording above. The SOP Customer requests escalation fallback and power off/restore entries resolve once from the full KB through the loader-verified policy. Their exact source chunks remain cited even when retrieval did not include them. This is deterministic policy evidence, not a raw-retrieval hit; raw rankings/recall are unchanged. Missing required policy source quotes fail policy loading; power repair defers only when applicable verified KB entries truly are unavailable. POS restoration includes the KB Wait 30 seconds before the restart quote.

Power checks recognize turn/switch/back-on, disconnect-power and extended physical-work phrases; conditional power-state mentions do not change state. Advice/done classification uses the clause or sentence containing the copied action, preventing an unrelated asset confirmation from turning advice into a completed attempt. Criteria support splits compound action conditions, stems common action variants, checks visible state/blank claims and handles once conditions. SOP fallback recognizes explicit request paraphrases and vetoes a declined request in the same clause; an analyst's historical escalation is not silently treated as a requester request.

Jam stop is rendered for cited jam content or kept jam/paper-removal actions, not all FAQ references. Requester rendering strips markdown markers and citation artifacts, normalizes punctuation spacing and quotes advised/done items consistently. IT gating adds default resets and StarMC encoding/settings changes while preserving negated prohibitions; agent-only notes use reason-specific labels without duplicate dropped lines. Impact veto now includes could/would/may. Supported-history-fact extraction remains **firmware-only**, not a general history summarizer.

The ten reviewed fixtures assert delivery/justified deferral explicitly. The replay generator additionally checks all 29 previously delivered pilot drafts (18  L1, 11 L2), lists exact delivery/deferral counts and each residual cause in outputs/smoke/v6-fix-replay/README.md and pilot 29.json. These are seen saved-output regressions, not a live v6 model evaluation or a new usability judgment. Dispatch 10's prior replay is preserved in outputs/smoke/v6-fix-replay-dispatch10/.


### Dispatch 10c / pre-freeze recheck

Advice now governs every action in a suggested list until a completion clause; a later completion must name the same action before it can change that action to done. Unrelated asset confirmations cannot turn earlier advice into a completed attempt. The ordered power pass distinguishes unplugged from off; restoring from unplugged uses the loader-verified verbatim **Plug in the printer and power on** quote, with source chunk ID. Connection and power-on are separate transitions, and a second pass does not insert duplicate repairs. On-word boundaries exclude “then only/online”.

Snapshot-only history basis is a separate fallback after every model criterion is dropped and no explicit requester escalation request exists. A visible non-requester analyst/support worklog must explicitly recommend/escalate to L2, or state completed L1 troubleshooting without resolution. The criterion quotes the complete matched sentence verbatim as `Worklog (ticket_history[i]) states: "..."` and cites the full-KB SOP Procedure / Step 2 chunk. It carries **history_basis**, always needs review, and never enters steps_already_tried or satisfies a model criterion's “all L1 steps” precondition. Fresh intake cannot use it; future/history-requester/advice-only notes are excluded. Evaluation adds a history_basis count and delivered-by-task disclosure only when flagged saved rows exist; historical v5 report content remains unchanged.

Basic troubleshooting preconditions require at least two verified done attempts and a visible persistent/without-resolution outcome. Specific action preconditions remain strict. Requester escalation intent rejects conditional, modal and third-party mentions while accepting direct technician/remote/on-site requests. Conditional criteria and LED-status assertions are checked against visible facts, including a jam-does-not-clear condition. Note and specialist step text now use shared citation-label/markdown/punctuation normalization; stable citation arrays and note chunk references remain.

All seven recheck minors were addressed. Policy repair citations may refer to loader-verified full-KB policy chunks outside retrieved context; they must not be presented as raw retrieval hits or model-selected evidence. The current cited-document precision pools final guard steps, so it includes deterministic policy additions and is not a retrieval-context containment score. Raw retrieval metrics remain separate. History-fact extraction is still firmware-only. Exact quote verification and bounded keyword/lexical checks do not establish general semantic correctness.

Seen saved-output replay: **9/10 sampled delivered**, **L1 17/18**, **L2 8/11**; four retained deferrals and all counts appear in the regenerated README/pilot 29.json. Two snapshot L2 handoffs use history_basis and are disclosed separately. Original dispatch-10b replay remains archived as v6-fix-replay-dispatch10b. These are delivery regression counts, not a live model test or owner usability score; coordinator owns the dev trial/model decision/freeze.


### Dispatch 10d / unplugged-state preservation

A shared power-state transition now preserves unplugged across all later off/shutdown or button-on events in both the Before block and ordered steps. Only an explicit connect/plug-in clears unplugged; powered actions from that state require the verbatim KB reconnect restore. This fixes the real INC-00248 sequence where the policy's second shutdown line previously hid the earlier unplug instruction. Exact-case and synthetic Before/per-step unplug→shutdown→feed regressions also assert second-pass idempotence. Policy identity is printer-v6-r09d-v8. Replay delivery remains 9/10 sampled, L1 17/18 and L2 8/11; this is a sequence-content correction, not new model evidence.


## Current v8 guard behavior

The deterministic two-call workflow is unchanged. V8 identities are GUARD `draft-quality-v8`, POLICY `printer-v8`, RENDER `requester-v8`. Prompt and response schemas are byte-identical to v6/v7; the experiment-marker system line differs. All saved candidate reports/packets remain immutable.

Escalation criteria match cited KB escalation lines and visible preconditions, with distinct SOP requester, observed-unknown-error and attributed snapshot-history bases. Collection bullets are not criteria. Collection fallback selects one relevant runbook section, deduplicates and caps at six. Provenance distinguishes suggested actions from verified completed work. Source-quoted orientation, reload and power repairs may cite loader-verified full KB outside retrieval; those additions are not raw retrieval hits.

Dispatch 12f extends the head-cleaning audience rule to cross-sentence pronouns and alcohol-cleaning wording, seeds settings-procedure gating from every IT-gated chunk step, preserves self-restoring power-cycle steps, exempts FAQ-endorsed queue clearing and omits an empty prerequisite header. These are general deterministic rules, not ticket-ID branches. Full details/tests belong to sw-grok-exec; this documentation step does not edit runtime code. KB width/IPA conflicts and human approval remain explicit.

Rules remain lexical heuristics, not semantic proof. A combined power-cycle sentence can still require sequence review; orientation checks can be thin without a confirming test. Independent R13 records 10/10 sample and 25/26 full-pool usable. One borderline unusable draft and six judged wrong deferrals remain. V8 delivered 26/52 pilot drafts; delivery is not usability or device resolution. Guard changes followed seen test reviews, so post-test tuning is disclosed. [Evaluation](evaluation.md) and the independent scorecard preserve actual limits.

