# Architecture


The implemented CLI simulates platform building blocks locally. It is not a deployed phData platform. Source links identify ownership; [ADRs](decisions/README.md) explain choices. Official frozen-v8-vertex metrics are recorded in [evaluation](evaluation.md); the v7 independent review passes 9/10 sampled; the v8 final independent review passes 10/10 sampled and 25/26 pool; qualitative edge judgments and a timed end-to-end run remain pending.

## Current v8 guard behavior

The deterministic two-call workflow is unchanged. V8 identities are GUARD `draft-quality-v8`, POLICY `printer-v8`, RENDER `requester-v8`. Prompt and response schemas are byte-identical to v6/v7; the experiment-marker system line differs. All saved candidate reports/packets remain immutable.

Escalation criteria match cited KB escalation lines and visible preconditions, with distinct SOP requester, observed-unknown-error and attributed snapshot-history bases. Collection bullets are not criteria. Collection fallback selects one relevant runbook section, deduplicates and caps at six. Provenance distinguishes suggested actions from verified completed work. Source-quoted orientation, reload and power repairs may cite loader-verified full KB outside retrieval; those additions are not raw retrieval hits.

Change 12f extends the head-cleaning audience rule to cross-sentence pronouns and alcohol-cleaning wording, seeds settings-procedure gating from every IT-gated chunk step, preserves self-restoring power-cycle steps, exempts FAQ-endorsed queue clearing and omits an empty prerequisite header. These are general deterministic rules, not ticket-ID branches. Full details are in the guard code and its tests; this documentation does not change runtime code. KB width/IPA conflicts and human approval remain explicit.

Rules remain lexical heuristics, not semantic proof. A combined power-cycle sentence can still require sequence review; orientation checks can be thin without a confirming test. The final independent review records 10/10 sample and 25/26 full-pool usable. One borderline unusable draft and six judged wrong deferrals remain. V8 delivered 26/52 pilot drafts; delivery is not usability or device resolution. Guard changes followed seen test reviews, so post-test tuning is disclosed. [Evaluation](evaluation.md) and the independent scorecard preserve actual limits.


## Components and state

```mermaid
flowchart LR
    CLI[CLI: cli / runtime_cli] --> A[agent.Runtime]
    A --> I[intake: validated projection]
    A --> E[enrich / tools / history]
    CSV[(CMDB, stores, SLA, versions)] --> E
    T[(tickets/train)] --> E
    KB[(KB markdown)] --> K[kb: section chunks]
    K --> R[retrieval: in-memory BM25]
    A --> R
    A --> P[prompts / citations]
    P --> L[llm: two structured stages]
    L --> M[Vertex AI global endpoint or explicit fake backend]
    L --> C[(Request ledger and response cache)]
    A --> G[guardrails / facts / printer_policy / requester]
    G --> O[outcome: route, disposition, failure, review]
    O --> S[itsm: pending proposals]
    S --> J[(Local journal and ticket state)]
    A --> AU[audit: field-filtered trace]
    AU --> TR[(Immutable traces)]
    EV[evaluation runner / report] --> A
    EV --> ER[(Manifest, schedule, saved results)]
```

[`agent.py`](../src/servewell/agent.py) loads resources once per Runtime instance. [`retrieval.py`](../src/servewell/retrieval.py) ranks immutable sections and adds escalation/SOP context separately from raw ranking. [`llm.py`](../src/servewell/llm.py) owns pacing, durable attempts and cache. [`citations.py`](../src/servewell/citations.py) maps request-local labels to stable chunk IDs. No service, watcher or vector database runs here.

The answering boundary is Vertex AI at the projectless global aiplatform.googleapis.com endpoint (SDK enterprise=True, pinned against ambient endpoint switches). The restricted service-account-bound key determines the billing project. Readiness and manifest record platform={name: vertex, project: <your-gcp-project-id>, location: global}, model, key fingerprint and pricing. Both probe and LLM reject a platform mismatch. Only global is supported. The fake backend sends no generation traffic. [Model decision](decisions/04-model.md), [throttles and spend](decisions/08-failure-handling.md)

Each Runtime invocation owns its resources and SDK client. The request and paid-spend ledgers reserve before each paid attempt. The spend ledger tracks unsettled costs across runs and crashes. ServeWell applies no cumulative monetary cap. The official manifest fixes the identity for frozen runs and report replay.

## One ticket

```mermaid
sequenceDiagram
    actor Operator
    participant A as Runtime
    participant E as Intake / Enrichment
    participant R as Retrieval
    participant L as LLM boundary
    participant O as Scope / SLA / Outcome
    participant G as Guardrails
    participant S as ITSM
    participant T as Trace
    Operator->>A: JSON or unseen text, task mode
    A->>E: Project input and read visible facts
    E-->>A: Asset, store, bounded history, flags
    A->>R: Rank and assemble context
    R-->>A: Raw ranking, chunks, forced/dropped IDs
    A->>L: Call 1: structured triage, local labels
    Note over L: Reserve before send, ordinary retry once, Vertex throttle backoff separate
    L-->>A: Triage or factual failure
    A->>A: Resolve citations and verify tried-step provenance
    A->>O: Scope, CSV SLA, preliminary precedence
    alt Undocumented system
        A->>A: Deterministic factual L2 template
    else Eligible in-scope L1 or L2 route
        A->>L: Call 2: resolution or package
        L-->>A: Response or failure
    else Early failure, clarification, non-IT or out-of-scope
        Note over A: No call 2
    end
    opt Resolution or template exists
        A->>G: Resolve citations, validate safety, support and facts
        G-->>A: Valid steps/package, drops and flags
    end
    A->>O: Final precedence and delivery contract
    O-->>A: Route / disposition / failure / review
    A->>A: Assert matching validated draft and proposal
    A->>S: Propose only
    Note over S: Evaluation does not write shared simulation
    A->>T: Persist trace
    A-->>Operator: Outcome and pending actions
```

Call 1 is attempted for every valid ticket; call 2 is conditional. At most three non-throttled attempts are reserved per ticket across both stages, including at most one ordinary retry. Vertex transient 429 reservations are counted in the run cap but excluded from this per-ticket ceiling; daily evidence stops immediately. Terminal per-ticket exhaustion differs from a resumable run-wide cap. A triage answer does not imply procedural guidance was delivered.

## Precedence and delivery

First matching row wins. The additional invariant gate rejects contradictory triage before normal routing. Row 3 bypasses generation of a package, not final safety/package validation.

```mermaid
flowchart TD
    A[Input] --> R1{1: invalid input?}
    R1 -- yes --> X[No usable-input outcome]
    R1 -- no --> R2{2: call 1 failed?}
    R2 -- yes --> H[Human triage or deferral]
    R2 -- no --> IV{Contradictory triage?}
    IV -- yes --> H
    IV -- no --> R3{3: undocumented system?}
    R3 -- yes --> TP[Deterministic L2 template]
    TP --> FINAL[Final safety/package validation]
    R3 -- no --> R4{4: missing, false or mismatched asset?}
    R4 -- yes --> Q[Clarification draft]
    R4 -- no --> R5{5: pure non-IT?}
    R5 -- yes --> N[Non-IT redirect]
    R5 -- no --> R6{6: clarification route?}
    R6 -- yes --> Q
    R6 -- no --> R7{7: outside printer scope?}
    R7 -- yes --> OS[Triage only, no guidance]
    R7 -- no --> R8{8: L1 raw score below floor?}
    R8 -- yes --> H
    R8 -- no --> C2[Conditional call 2 and guardrails]
    C2 --> R9{9: call 2 failed?}
    R9 -- yes --> H
    R9 -- no --> R10{10: unsafe or lost prerequisite?}
    R10 -- yes --> H
    R10 -- no --> R10A{10a: L1 has fewer than 2 valid steps?}
    R10A -- yes --> H
    R10A -- no --> R10B{10b: L2 package invalid?}
    R10B -- yes --> H
    R10B -- no --> R11[11: guidance or escalation draft]
    R11 --> FINAL
    FINAL --> D{Validated matching draft and proposal?}
    D -- yes --> P[Pending human approval]
    D -- no --> H
```

Source: [`outcome.py`](../src/servewell/outcome.py). Missing/false assets cause clarification where that row applies; missing metadata is not uniformly fatal. Confidence below 0.7 marks review rather than forcing abstention. `final_route=l2_escalation` alone does not prove a package was delivered. `delivery_validated` plus matching artifacts is required. Every proposed action still needs approval.

## Simulated approval and recovery

```mermaid
stateDiagram-v2
    [*] --> Pending: fsynced proposed event
    Pending --> Rejected: reject event
    Pending --> Approved: fsynced approved event
    Approved --> StateWritten: atomic state replacement
    StateWritten --> Applied: fsynced applied event
    Approved --> Applied: next writer recovers approval
    StateWritten --> Applied: recovery checks applied_action_ids
    Rejected --> [*]
    Applied --> [*]
```

[`itsm.py`](../src/servewell/itsm.py) uses one short writer lock for proposing, approval, reading/recovery or reset. `applied_action_ids` prevents duplicate local application after a crash. Read commands also recover approved-but-unapplied work. Live writers refuse a second writer; stale-owner takeover is logged. Only a damaged final journal line is quarantined; interior corruption stops writes. Rejected/applied actions cannot later be approved. This is local recovery, not exactly-once delivery to an external helpdesk.

## Lifecycle

```mermaid
flowchart LR
    SETUP[Once at setup: uv, dataset, recorded Vertex readiness] --> RUN[Per run: manifest, lock, resources, BM25]
    RUN --> TICKET[Per ticket: project, enrich, retrieve, triage, optional resolve, validate, propose, trace]
    TICKET --> ACTION[Per approved action: approval, atomic apply, applied event]
    RUN --> EXIT[Exit: close SDK client and release lock]
    EXIT --> DISK[(Keep ledgers, cache, manifests, traces, simulation)]
    DISK --> RESUME[Resume: verify identity/schedule, skip completed jobs]
    RESUME --> RUN
```

Setup is not repeated per ticket. Evaluation reuses resources per invocation and avoids shared ITSM state. Ordinary `run` persists ignored outputs and pending actions without a background process. Abnormal exit may leave a stale lock, reserved attempt or approved action; each has separate recovery rules. Evidence is not automatically deleted. `reset-sim --yes` destroys local simulation state and is omitted from the demo. [ADR 08](decisions/08-failure-handling.md) covers request recovery; [ADR 10](decisions/10-production-path.md) proposes future components.
