# Design Q&A: current v8 candidate

In short: a local printer-support POC drafts grounded replies or handoffs; a person approves changes to a simulation. It has no real ITSM/device access. Official saved candidate: frozen-v8-vertex, 3.1 Flash-Lite, Vertex/global, servewell-v3.

| Question | Answer | Evidence |
|---|---|---|
| Does it work? | V8 routing 128/154 snapshot, 117/154 fresh; pilot delivery 14/26, 12/26. Correct route is not device resolution. | [evaluation](evaluation.md) |
| Why two task modes? | Snapshot includes visible analyst worklog; fresh excludes it. Snapshot can inherit a prior human answer; fresh is closer to first intake, but synthetic gold may use later facts. | [architecture](architecture.md) |
| What are the baselines? | Majority 101/154; analyst-history 109/154, snapshot only. Target 117/154 correct; v8 gets 128/154. | [routing](evaluation.md#official-routing) |
| Are drafts safe? | V8 unsafe L1 is 1/101 overall and 1/13 pilot in each task. Overall point targets pass, pilot intervals are wide. The final independent review passes the sample gate; all actions still need approval. | [comparison](../outputs/smoke/v8-results-comparison.md) |
| Did usability improve? | v5 RECORDED FAIL 1/10 (accepted review); v6 5/10 (independent); v7 9/10 seeded, 27/29 full pool (independent review); v8 10/10 seeded sample, 25/26 full pool (final independent review). Different sample membership prevents a paired causal improvement claim. | v8 packet |
| What did each iteration change? | V6 provenance/criteria/power repairs; v7 orientation/reload/audience/collection; v8 pronoun cleaning, settings remnants, self-restoring power cycles and FAQ queue handling. The final independent review judges actual v8 outputs separately. | [runtime](phase2-runtime.md#current-v8-guard-behavior) |
| Was this tuned on test? | Yes: general deterministic rules were informed by saved frozen-test drafts and review. We disclose post-test tuning, keep old evidence, and make no new-blind-test claim. Need new tickets for confirmation. | [iteration story](evaluation.md#iteration-story-and-post-test-tuning) |
| Did unchanged requests prove routing noise? | No. Each v6–v8 pair has 0/308 equal complete hashes and 308/308 equal after removing only the experiment-marker line. Observed output variation is confounded with that marker; unsafe-L1 also depends on guards. | audit |
| How does v8 compare with v5 routing? | 128 versus 130/154 snapshot; 117 versus 121/154 fresh. Paired exact McNemar p=.790527/.454498. Not significant at 5%; not equivalence or proof of noise. | [comparison](../outputs/smoke/v8-results-comparison.md) |
| Why3.1 instead of 3.5? | Same 66 dev tickets per task: 3.1 correct 60/66 and 55/66; 3.5 52/66 and 42/66. Unsafe L1 0/42 in both versus fresh 1/42; delivered L2 six versus zero. 3.5 failed the no-regression condition. Prompts developed on 3.1; not universal ranking. | [model selection](evaluation.md#dev-model-selection) |
| Why BM25 instead of embeddings? | Small supplied corpus; deterministic section retrieval is simple to inspect. Pilot relevant-runbook hit 25/26, 26/26; recall@5 means 0.6410/0.6628. No measured hybrid benefit is claimed. | [retrieval](evaluation.md#current-retrieval) |
| What do citations prove? | Stable source identity. Token overlap is a heuristic, not semantic entailment. Policy quotes may come from full KB outside retrieved context and do not count as raw retrieval hits. | [runtime](phase2-runtime.md) |
| How many model calls? | Triage then conditional resolution; normally at most three non-throttled attempts/ticket. Attempts reserved durably before send; provider throttles counted separately against run cap. | [failure ADR](decisions/08-failure-handling.md) |
| What is the cost/latency? | V8 test USD 0.79329125; 364 attempts / 308 runs. p50 2.406 s, p95 7.87075 s; approval excluded. Existing ledger charges, not a billing receipt. | [comparison](../outputs/smoke/v8-results-comparison.md) |
| Spend and failure boundary? | ServeWell applies no monetary cap. Each paid attempt records a reservation before transport and settles from usage or a conservative estimate afterward. Unsettled reservations stay visible. Provider quotas and application request limits still apply. Other project clients require billing reconciliation. | [paid ops](paid-runtime.md) |
| What about larger thinking models? | Historical 3.6 default thinking truncated JSON; completed trials used thinking_level/output reserve. V8 Lite uses default thinking. Do not extrapolate model ranking beyond measured trials. | [model decision](evaluation.md#dev-model-selection) |
| What happens on an edge case? | V8 automated 31/36; 36 qualitative judgments pending. Show actual clarification, scope or deferral; never promise a guessed procedure. | [walkthrough](walkthrough.md) |
| How are actions controlled? | Pending proposals and explicit approval update a local journaled simulation. No real helpdesk/device write. V8 has zero ready-for-approval rows; ready is never approved. | [autonomy](decisions/05-autonomy.md) |
| What remains? | A timed end-to-end run, qualitative edge judgments and pilot acceptance with client-supplied tickets. Production SLOs, business-hour SLA and handling savings/ROI remain unmeasured. | [checklist](acceptance-checklist.md) |
| Production path? | Shadow with independent temporal labels, then analyst-assisted drafts. Add permissioned connectors, identity/RBAC, retention, KB owners, transactional idempotency, monitoring and measured SLO/cost gates. | [production ADR](decisions/10-production-path.md) |

In plain terms: we measured routing, retrieval, delivery and latency; we did not prove device resolution or labor savings. Preserve candidate failures instead of editing saved text to look better.

## Accepted v8 residuals (final independent review; no further fix round)

The final independent review judges 10/10 sampled and 25/26 full-pool usable. Honest ranges are 8–10/10 and 22–26/26. Review coverage fell from v7's 29/52 deliveries to v8's 26/52; these are different generated texts and eligible pools, not a paired usability improvement estimate.

| Class | Residual behavior | Evidence boundary |
|---|---|---|
| T, U, R | Negation such as “against”/“non-metal”, singular/plural specifics, and dropped prerequisites can reject useful drafts | Six wrong fail-closed deferrals out of 26: four measured false positives, two inferred; no automatic unsafe action |
| Q | Filtering can leave thin L1 guidance without a confirming test | Fresh INC-00064 is borderline unusable; three other deliveries are borderline usable |
| P | L2 collection/next steps may not fit device or connection type | Network items on USB or weak paper-width steps; specialist review remains necessary |
| N | FAQ queue clearing can still be over-gated | An intended exemption did not fully fix the saved wording; safe-direction coverage loss |
| O, V | Observations appear as attempts, normal state as issue text, or staff are told to “escalate to L2” | Wording/audience defects remain visible |
| M′, K′ | Reconnect may be implicit; roller cleaning can be over-gated | Minor sequence ambiguity or safe-direction loss; no new fix is claimed |

The independent review found no delivered v8 requester head-cleaning or StarMC settings-change instructions. That result is limited to the saved run, not a semantic-safety guarantee for unseen language. No further hardening round is included in this delivery.

## Demo order and reading a deferral

Use the saved v8 live smoke: unseen offline printer (demo4) or jam (demo5), INC-00089 fixed specialist template (demo2), out-of-scope POS, then explicitly simulated quota (demo3). Show the actual ticket, outcome, dropped steps and pending approval; apply only the selected local action. The smoke did not itself capture an approval.

If a ticket defers, show demo1's `grounding_failed`: the model claimed “after all Resolution steps”, but the ticket did not prove completion. The guard removed that unsupported criterion and sent the case to human review. Explain both the safety benefit and the cost: there is no usable draft for that ticket, and an analyst must collect evidence. Do not rerun until a better-looking answer appears. These saved smoke calls are examples, not a completed timed end-to-end run or a guarantee of the result on a new ticket.
