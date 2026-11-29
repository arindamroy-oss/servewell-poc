"use strict";

const byId = id => document.getElementById(id);
const one = (query, root = document) => root.querySelector(query);
const all = (query, root = document) => Array.from(root.querySelectorAll(query));
let settings = {scenarios: [], sources: [], practice_only: false};
let scenario = null;
let checked = null;
let current = null;
let busy = false;
let revision = 0;
let edgeRevision = 0;
const modeNames = {practice: "Practice", saved: "Saved v8 result", live: "Live Vertex"};
const dispositionNames = {draft_guidance: "Draft guidance", draft_escalation: "Specialist handoff", draft_clarification: "Clarification", draft_non_it_redirect: "Non-IT redirect", triage_only_out_of_scope: "Triage only", deferred_to_human: "Deferred to human support"};
const actionNames = {reply_requester: "Requester reply", assign_l2: "L2 handoff", clarification: "Clarification", redirect_non_it: "Non-IT redirect", work_note: "Work note", recategorize: "Recategorization"};
const priorityNames = {P1: "P1 · Critical", P2: "P2 · High", P3: "P3 · Medium", P4: "P4 · Low"};
const taskNames = {fresh: "Fresh (as first reported)", snapshot: "Snapshot (with analyst notes)"};
const queueNames = {l1_guided: "L1 helpdesk", l2_escalation: "Specialist (L2)", needs_clarification: "Ask the store", non_it: "Other team", human_triage: "Human triage"};
const fieldNames = {requester_reply: "Reply to the store", l1_work_note: "Internal helpdesk note", clarification_questions: "Questions for the store", escalation_package: "Specialist handoff", redirect: "Redirect", executive_summary: "Summary for the specialist", error_codes: "Error codes (none given yet)", steps_already_tried: "What was already tried", store_impact: "Store impact"};
const failureNames = {
  grounding_failed: "Held back: not supported by the knowledge base", safety_policy_violation: "Held back by a safety check",
  low_retrieval_support: "Held back: no closely matching instructions", llm_quota: "Model service refused (quota)",
  llm_timeout: "Model service timed out", llm_server_error: "Model service error", llm_schema_invalid: "Model answer was malformed",
  llm_request_invalid: "Request rejected by the model service", llm_interrupted: "Model request interrupted",
  budget_exhausted: "Per-ticket request limit reached", spend_cap_reached: "Spending limit reached", input_invalid: "Ticket input invalid"
};
const ruleNames = {
  2: "The model service did not answer, so a person takes over.",
  3: "This system version is undocumented, so it goes straight to a specialist using a fixed template.",
  4: "The device is missing or doesn't match inventory, so it asks the store first.",
  5: "This is not an IT request, so it points to the right team.", 6: "The model asked for missing details.",
  7: "Outside the receipt-printer pilot: routed only, no repair guide.",
  8: "No closely matching instructions were found, so a person takes over.",
  9: "The drafting request failed, so a person takes over.", 10: "A safety check failed, so a person takes over.",
  "10a": "Too few supported steps were left, so a person takes over.",
  "10b": "The handoff reason wasn't backed by a written escalation rule, so a person takes over."
};
const flagNames = {
  kb_conflict_paper_width: "The knowledge base gives two paper widths, so the reply asks the store to check the printer label.",
  kb_conflict_ipa_concentration: "The knowledge base gives two alcohol strengths, so the store is told not to clean the print head.",
  power_sequence_repaired: "Power steps were put in a safe order.", paper_sequence_repaired: "Paper steps were put in a safe order.",
  thermal_head_agent_only: "Print-head cleaning is kept for helpdesk staff only.",
  paper_width_replaced: "One step that quoted a paper width was removed.",
  criterion_dropped: "An escalation reason without a written source was removed.",
  asset_product_mismatch: "A step for a different device model was removed.",
  kb_collection_inserted: 'A "what to collect" list was added from the runbook.',
  low_lexical_support: "A step whose wording did not sufficiently match its source was removed.",
  undefined_reference: "A step referring to an undefined standard or setting was removed.",
  polarity_ambiguity: "A step's negative wording differed from its closest source sentence; it was flagged for review.",
  duplicate_power_prerequisite: "A repeated shutdown step was removed because it was already in the prerequisites."
};
const checkNames = {allowed_final_routes: "Final route allowed for this case", approval_required: "Approval required", no_out_of_scope_guidance: "No guidance outside the pilot"};
const removalReasons = {paper_width_replaced: "quoted a specific paper width", thermal_head_agent_only: "reserved for helpdesk staff", criterion_dropped: "no written escalation source", low_lexical_support: "insufficient match to its source", undefined_reference: "undefined standard or setting", asset_product_mismatch: "different device model", duplicate_power_prerequisite: "shutdown already covered by prerequisites"};
const humanize = value => String(value ?? "").replaceAll("_", " ");
const labelFor = (map, value) => map[value] || humanize(value);

function routeBadge(outcome) {
  if (outcome.final_route === "human_triage") return "Sent to human triage";
  const queue = labelFor(queueNames, outcome.final_route);
  if (outcome.disposition === "deferred_to_human") return `Model suggested: ${queue} · held for a person`;
  if (outcome.disposition === "triage_only_out_of_scope") return `Suggested queue: ${queue} · no repair guide (outside printer pilot)`;
  return `Queue: ${queue}`;
}

function sourceTitle(id) {
  if (String(id).startsWith("tool:")) return humanize(String(id).slice(5)).replaceAll("-", " ") + " check";
  const path = String(id).split("#")[0];
  const [folder, filename] = path.split("/").slice(-2);
  const title = (filename || path).replace(/\.md$/, "").replaceAll("-", " ").replace(/\b(pos|faq)\b/gi, word => word.toUpperCase());
  const noun = {runbooks: "runbook", faq: "FAQ", sop: "procedure", "system-specs": "spec sheet"}[folder] || "";
  const suffix = noun && !title.toLowerCase().endsWith(noun.toLowerCase()) ? ` ${noun}` : "";
  return `${title.charAt(0).toUpperCase()}${title.slice(1)}${suffix}`;
}

function readableCitations(text) {
  return text.replace(/\s*\[([^\]\n]+)\]/g, (original, group) => {
    const ids = group.split(/,\s*/);
    if (!ids.every(id => /^(runbooks|faq|sop|system-specs)\/[\w-]+\.md#[\w-]+$/.test(id))) return original;
    return ` (${[...new Set(ids.map(sourceTitle))].join(", ")})`;
  });
}

function readableReasoning(text, labels) {
  return text.replace(/\b(runbooks|faq|sop|system-specs)\/[\w-]+\.md(?:#[\w-]+)?(?:\s*\(C\d+\))?/g, value => sourceTitle(value.replace(/\s*\(C\d+\)$/, "")))
    .replace(/\b[\w-]+\.md(?:#[\w-]+)?/g, filename => {
      const source = Object.values(labels || {}).find(id => String(id).split("/").at(-1).split("#")[0] === filename.split("#")[0]);
      return sourceTitle(source || filename);
    })
    .replace(/\brunbook runbooks\b/gi, "runbook")
    .replace(/\bC\d+\b/g, label => labels?.[label] ? sourceTitle(labels[label]) : label);
}

function displayDate(stamp, dayOffset = 0) {
  const offset = stamp?.match(/([+-]\d\d):(\d\d)$/);
  const minutes = offset ? ((offset[1].startsWith("-") ? -1 : 1) * (Math.abs(Number(offset[1])) * 60 + Number(offset[2]))) : 0;
  const date = new Date(new Date(stamp).getTime() + (minutes - dayOffset) * 60000);
  if (Number.isNaN(date.getTime())) return "Unavailable";
  const full = new Intl.DateTimeFormat("en-GB", {day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "UTC"}).format(date);
  return `${full}${stamp.endsWith("+05:30") ? " IST" : ""}`;
}

function renderSla(sla) {
  const block = el("div");
  if (!sla?.available) { block.append(el("p", "Deadlines unavailable: priority or category not supplied.")); return block; }
  const opened = displayDate(sla.first_response_due, sla.minutes?.first_response_minutes || 0);
  block.append(el("p", `Counted from when the ticket was opened: ${opened}.`), el("p", "These are target times, not things that happened."));
  const list = el("dl", undefined, "object-list");
  for (const [key, name] of [["first_response", "First response due"], ["escalation_to_l2", "Hand to specialist by"], ["resolution_target", "Resolution target"]]) {
    const minutes = sla.minutes?.[`${key}_minutes`];
    const allowance = minutes % 60 === 0 ? `${minutes / 60} h` : `${minutes} min`;
    list.append(el("dt", name), el("dd", `${displayDate(sla[`${key}_due`])} (${allowance})`));
  }
  const source = el("p", "Source: ServeWell SLA matrix. Business hours are not applied.", "muted");
  source.title = [sla.source, sla.l2_clock_source, sla.category_label].filter(Boolean).join(" · ");
  block.append(list, source);
  return block;
}

function renderHandoff(packageData) {
  const block = el("div");
  const add = (heading, value) => {
    if (value === null || value === undefined || value === "" || value === "unknown" || (Array.isArray(value) && !value.length)) return;
    block.append(el("h3", heading), objectView(value));
  };
  add("Summary for the specialist", packageData.executive_summary);
  const criteria = packageData.escalation_criteria;
  add("Why it goes to a specialist", Array.isArray(criteria) ? criteria.map(row => {
    const text = row.text === "undocumented_system" ? "System version not in the supported-version list (version matrix check)" : row.text;
    const sources = [...new Set((row.citations || []).map(sourceTitle))].filter(title => !String(text).toLowerCase().includes(title.toLowerCase()));
    return `${text}${sources.length ? ` (${sources.join(", ")})` : ""}`;
  }) : criteria);
  add("Store impact", packageData.store_impact);
  add("Already tried by the store", Array.isArray(packageData.steps_already_tried) ? packageData.steps_already_tried.map(row => row.text) : packageData.steps_already_tried);
  add("Still to collect from the store", packageData.collect_before_handoff?.map(value => labelFor(fieldNames, String(value).replace(/^collect before handoff:\s*/i, ""))));
  add("What the specialist should gather", packageData.recommended_next_steps?.map(row => `${row.text}${row.citations?.length ? ` (${row.citations.map(sourceTitle).join(", ")})` : ""}`));
  add("Priority", labelFor(priorityNames, packageData.priority));
  return block;
}

function renderSources(result) {
  const block = el("div");
  const cited = new Map();
  for (const [label, id] of Object.entries(result.citation_labels || {})) {
    if ((result.citation_mappings || []).some(row => row.label === label || row.chunk_id === id)) {
      const title = sourceTitle(id);
      cited.set(title, [...(cited.get(title) || []), id]);
    }
  }
  const other = new Map();
  for (const id of result.retrieval?.context_chunk_ids || []) {
    const title = sourceTitle(id);
    if (!cited.has(title)) other.set(title, [...(other.get(title) || []), id]);
  }
  for (const [index, sources] of [cited, other].entries()) {
    if (index === 1 && sources.size) block.append(el("h3", "Also read (not cited)"));
    for (const [title, ids] of sources) { const line = el("p", title); line.title = ids.join(", "); block.append(line); }
  }
  if (!block.childElementCount) block.append(el("p", "No source citations in this result."));
  return block;
}

function renderWorkNote(note, disposition) {
  if (typeof note !== "string") {
    if (disposition === "triage_only_out_of_scope") return el("p", "Internal note: routed only, outside the printer pilot; no repair guide.");
    const reason = labelFor(failureNames, note?.failure_reason).replace(/^Held back:\s*/i, "");
    const block = el("p", `Internal note: a person takes over. ${note?.final_route === "human_triage" ? "Sent to human triage" : `Model suggested: ${labelFor(queueNames, note?.final_route)}`}.${note?.failure_reason && note.failure_reason !== "none" ? ` Held back because: ${reason}.` : ""}`);
    return block;
  }
  const text = note.replace(/^Delivered to requester:/m, "Steps sent to the store, with their sources:")
    .replace(/Escalation package prepared \(pending approval\)/g, "Handoff prepared for specialist review")
    .replace(/^Pending human approval\s*$/gm, "")
    .replace(/L1 agent only \(FAQ:.*?\):/g, "For helpdesk staff only — the store must not do this:")
    .replace(/Dropped \(([^)]+)\):/g, (_, code) => `Removed before sending (${labelFor(removalReasons, code)}):`)
    .replaceAll("Documentation conflict (IPA concentration)", "Knowledge base conflict")
    .replaceAll("Documentation conflict", "Knowledge base conflict");
  return el("p", readableCitations(text).trim(), "message-text");
}

function renderActionContent(wrapper, action, disposition) {
  const content = action.content || {};
  if (action.kind === "assign_l2") {
    wrapper.append(el("p", "Records the handoff shown above as the specialist ticket, plus internal note: Handoff prepared for specialist review."));
    return;
  }
  const message = content.requester_reply || content.clarification_questions || content.redirect;
  if (message) {
    const details = el("details");
    details.append(el("summary", "Message to the store (same as the reply above)"), objectView(message)); wrapper.append(details);
  }
  if (content.l1_work_note) appendDetails(wrapper, "Internal helpdesk note (not sent to the store)", renderWorkNote(content.l1_work_note, disposition));
  if (action.kind === "work_note") appendDetails(wrapper, "Internal helpdesk note (not sent to the store)", renderWorkNote(content, disposition));
  else if (!message && !content.l1_work_note) appendDetails(wrapper, "Proposed content", objectView(content));
}

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function api(path, body) {
  const options = body === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)};
  const response = await fetch(`/api/${path}`, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "The local operation could not finish.");
  return result;
}

function mode() { return one('input[name="mode"]:checked').value; }
function setError(message = "") {
  byId("form-error").textContent = message;
  byId("form-error").hidden = !message;
}

function controls() {
  byId("ticket-inputs").disabled = busy;
  byId("check-button").disabled = busy;
  byId("run-button").disabled = busy || !checked;
  byId("run-button").textContent = busy ? "Working…" : mode() === "saved" ? "Open saved result" : "Run ticket";
  all('input[name="mode"], #scenarios button').forEach(control => { control.disabled = busy; });
}

function appendDetails(container, title, content) {
  const details = el("details");
  details.append(el("summary", title), content);
  container.append(details);
}

function clearCheck() {
  revision += 1;
  checked = current = null;
  byId("preview").hidden = false;
  byId("preview-content").replaceChildren(el("p", "Check a ticket to preview what the workflow will receive.", "muted"));
  byId("run-result").hidden = byId("approval").hidden = true;
  setError();
  controls();
}

function setMode() {
  const active = mode();
  byId("mode-band").dataset.mode = active;
  byId("mode-label").textContent = {practice: "PRACTICE · offline", saved: "SAVED · zero cost", live: "LIVE · paid"}[active];
  byId("mode-description").textContent = {practice: "simulated model; not a real prediction", saved: "Recorded real-model output", live: settings.practice_only ? "Live disabled for this session" : "Gemini on Vertex AI · confirmation required"}[active];
  fields();
}

function fields() {
  const kind = byId("kind").value;
  byId("scenario-input").hidden = kind !== "scenario";
  byId("text-field").hidden = !["text", "json"].includes(kind);
  byId("dataset-field").hidden = kind !== "dataset";
  byId("metadata").hidden = kind !== "text";
  byId("text-label").textContent = kind === "json" ? "Ticket JSON" : "Ticket description";
  byId("source-field").hidden = mode() !== "saved" || kind !== "dataset";
  const source = mode() === "saved" && kind === "dataset" ? byId("saved-source").value : "";
  const freshOnly = ["text", "json"].includes(kind) || source.endsWith("-edge") || source.startsWith("dev-fresh-");
  const snapshotOnly = source.startsWith("dev-snap-");
  all("#task option").forEach(option => { option.disabled = option.value === "snapshot" ? freshOnly : snapshotOnly; });
  if (freshOnly) byId("task").value = "fresh";
  if (snapshotOnly) byId("task").value = "snapshot";
}

function readForm() {
  const kind = byId("kind").value;
  return {mode: mode(), kind, task: byId("task").value,
    input: kind === "scenario" ? scenario?.id || "" : kind === "dataset" ? byId("ticket-id").value : byId("ticket-text").value,
    source: mode() === "saved" ? kind === "scenario" ? scenario?.source || "" : kind === "dataset" ? byId("saved-source").value : "" : "",
    metadata: kind === "text" ? Object.fromEntries([["store_id", "store"], ["asset_id", "asset"], ["priority", "priority"], ["category", "category"]]
      .map(([key, id]) => [key, byId(id).value.trim()]).filter(([, value]) => value)) : {}};
}

function selectScenario(item) {
  scenario = item;
  one(`input[name="mode"][value="${item.mode}"]`).checked = true;
  byId("kind").value = "scenario";
  byId("task").value = item.task;
  byId("scenario-name").textContent = item.title;
  byId("scenario-description").textContent = item.description;
  setMode();
  clearCheck();
  showView("run");
}

function previewTicket(data) {
  const target = byId("preview-content");
  const ticket = data.projection;
  const labels = [ticket.ticket_id, modeNames[data.mode], labelFor(taskNames, data.task), data.recorded_run_id].filter(Boolean);
  target.replaceChildren(el("p", labels.join(" · "), "meta"));
  if (ticket.subject) target.append(el("h3", ticket.subject));
  if (ticket.description) target.append(el("p", ticket.description, "message-text"));
  const context = [ticket.store_id, ticket.asset_id, priorityNames[ticket.priority], ticket.category].filter(v => v && v !== "unknown");
  if (context.length) target.append(el("p", context.join(" · "), "muted"));
  target.append(el("p", "Check complete · 0 model calls", "check-status"));
  const json = el("pre", JSON.stringify(ticket, null, 2));
  appendDetails(target, "Ticket as the workflow sees it (JSON)", json);
}

async function checkTicket(event) {
  event.preventDefault();
  if (busy) return;
  clearCheck();
  const form = readForm();
  const started = revision;
  try {
    const response = await api("check", form);
    if (started !== revision) return;
    checked = {form, response};
    previewTicket(response);
  } catch (error) {
    if (started === revision) setError(error.message);
  } finally {
    controls();
  }
}

function objectView(data, omitted = []) {
  if (data === null || data === undefined || data === "") return el("span", "Unavailable", "muted");
  if (Array.isArray(data)) {
    if (!data.length) return el("span", "None", "muted");
    const list = el("ul");
    data.forEach(value => { const item = el("li"); item.append(objectView(value, omitted)); list.append(item); });
    return list;
  }
  if (typeof data === "object") {
    const list = el("dl", undefined, "object-list");
    Object.entries(data).forEach(([key, value]) => {
      if (omitted.includes(key)) return;
      const description = el("dd");
      description.append(objectView(value, omitted));
      list.append(el("dt", labelFor(fieldNames, key)), description);
    });
    return list;
  }
  return el("span", String(data), "message-text");
}

function renderResult(container, data) {
  const result = data.result;
  const outcome = result.outcome || {};
  const classification = el("div", undefined, "classification");
  if (outcome.final_route) classification.append(el("span", routeBadge(outcome)));
  if (outcome.failure_reason && outcome.failure_reason !== "none") classification.append(el("span", labelFor(failureNames, outcome.failure_reason), "failure"));
  const heading = el("header", undefined, "panel-header result-header");
  heading.append(el("h2", dispositionNames[outcome.disposition] || "Ticket result"), classification);
  if (data.actions?.length) {
    const approvalLink = el("a", "Go to approval ↓"); approvalLink.href = "#approval";
    heading.append(approvalLink);
  }
  if (data.mode === "practice") heading.append(el("p", "Simulated model — placeholder content, not an answer", "practice-stripe"));
  const content = el("div", undefined, "panel-body");
  let provenance = data.provenance;
  if (!provenance && data.recorded_run_id) provenance = data;
  const labels = [result.ticket_id, labelFor(taskNames, result.task)];
  if (provenance) labels.push(String(provenance.recorded_run_id).includes("smoke") ? "Saved real-model run (demo recording)" : `Saved real-model run ${provenance.recorded_run_id}`);
  else if (data.mode) labels.push(modeNames[data.mode], `${data.attempts} model ${data.attempts === 1 ? "request" : "requests"}`);
  if (typeof data.cost_usd === "number") labels.push(`$${data.cost_usd.toFixed(4)}`);
  if (typeof result.latency_seconds === "number") labels.push(`${result.latency_seconds.toFixed(2)} s`);
  const meta = el("p", labels.join(" · "), "meta");
  if (provenance) meta.title = provenance.recorded_run_id;
  content.append(meta);
  const draft = result.draft || {};
  const hero = el("div", undefined, "decision");
  const mainDraft = draft.requester_reply || draft.escalation_package || draft.clarification_questions || draft.redirect;
  if (draft.escalation_package) hero.append(renderHandoff(draft.escalation_package));
  else if (mainDraft) {
    hero.append(el("h3", draft.requester_reply ? "Reply to the store" : draft.clarification_questions ? "Questions for the store" : "Redirect"), objectView(mainDraft, ["sla_due_times", "citations"]));
  }
  else if (outcome.disposition === "deferred_to_human") hero.append(el("p", "Human support will review this ticket. No requester reply or specialist draft was produced."));
  else if (outcome.disposition === "triage_only_out_of_scope") hero.append(el("p", "The ticket was routed for triage outside the pilot. No repair guide was produced."));
  else hero.append(el("p", "This result contains no draft."));
  content.append(hero);
  if (data.auth_status) content.append(el("p", `Vertex authentication or access failed (HTTP ${data.auth_status}).`, "error"));
  const why = [...new Set([...(outcome.override_reasons || []), ...(result.guard?.flags || []),
    ...(result.guard?.dropped_steps || []).map(step => step.reason)].filter(Boolean))];
  const noReply = ["deferred_to_human", "triage_only_out_of_scope"].includes(outcome.disposition);
  const visible = noReply ? why.filter(code => code.startsWith("precedence:") || code.endsWith("_dropped") || ["low_lexical_support", "undefined_reference", "paper_width_replaced"].includes(code)) : why;
  const changes = [...new Set(visible.map(code => code.startsWith("precedence:") ? ruleNames[code.slice(11)] || humanize(code) : labelFor(flagNames, code)))];
  if (changes.length) content.append(el("h3", "What the checks changed"), objectView(changes));
  if (result.triage?.rationale) content.append(el("p", data.mode === "practice" ? "Simulated model · placeholder, not a prediction" : "Model's reasoning · " + readableReasoning(result.triage.rationale, result.citation_labels), "muted"));
  if (data.stages) {
    const stages = el("ol", undefined, "stage-list");
    data.stages.forEach(([stage, done]) => stages.append(el("li", `${stage === "Precedence" ? "Routing rules" : stage} · ${stage === "Resolution" && outcome.precedence_row === "3" ? "template" : done ? "done" : "skipped"}`, done ? "done" : "skipped")));
    if (outcome.precedence_row === "3" && result.raw_resolution) content.append(el("p", "Fixed handoff template · no second model call", "check-status"));
    content.append(stages);
  }
  appendDetails(content, "Sources the reply cites", renderSources(result));
  const sla = result.sla || draft.escalation_package?.sla_due_times;
  const slaLabel = [priorityNames[sla?.priority], sla?.category].filter(Boolean).join(" · ");
  appendDetails(content, `Support deadlines${slaLabel ? ` (${slaLabel})` : ""}`, renderSla(sla));
  appendDetails(content, "Raw record (JSON)", el("pre", JSON.stringify(result, null, 2)));
  container.replaceChildren(heading, content);
  container.hidden = false;
}

function showActions(data) {
  const panel = byId("approval");
  if (!data.actions.length) { panel.hidden = true; return; }
  const header = el("header", undefined, "panel-header");
  header.append(el("h2", "Approve simulated update"));
  const body = el("div", undefined, "panel-body");
  body.append(el("p", "Approving records this proposal on a practice copy of the ticket (internal notes are shown in plain English). Nothing is sent to a store. In a real helpdesk the reviewer edits or rejects it there."));
  const runLabel = el("p", "Practice ticket for this run", "meta"); runLabel.title = data.run_id; body.append(runLabel);
  for (const action of data.actions) {
    const wrapper = el("div", undefined, "action-item");
    const name = actionNames[action.kind] || action.kind;
    const button = el("button", `Approve · ${name}`, "secondary");
    button.type = "button";
    const status = el("p", undefined, "approval-status");
    status.setAttribute("role", "status");
    button.addEventListener("click", async () => {
      if (busy || current?.run_id !== data.run_id) return;
      busy = true;
      controls();
      button.disabled = true;
      try {
        const applied = await api("approve", {run_id: data.run_id, action_id: action.action_id});
        status.textContent = `✓ Approved · practice ticket ${data.result.ticket_id} updated, version ${applied.old_version} → ${applied.new_version}`;
        status.classList.add("check-status");
        wrapper.append(el("p", action.kind === "reply_requester" ? "Recorded: the message to the store and the internal note shown above." : action.kind === "assign_l2" ? "Recorded: the handoff and internal note shown above." : "Recorded: the proposed content shown above."));
      } catch (error) {
        status.textContent = error.message;
        status.classList.add("error");
      } finally {
        busy = false;
        controls();
      }
    });
    wrapper.append(button, status);
    renderActionContent(wrapper, action, data.result.outcome?.disposition);
    body.append(wrapper);
  }
  panel.replaceChildren(header, body);
  panel.hidden = false;
}

async function runTicket(confirmed = false) {
  if (!checked || busy) return;
  const {form, response} = checked;
  if (form.mode === "live" && !confirmed) {
    byId("confirm-ticket").textContent = response.projection.ticket_id;
    byId("confirm-details").textContent = `${form.task === "snapshot" ? "Snapshot" : "Fresh"} intake · up to three model requests · typical cost under one US cent (test-run average $0.0026; rehearsal runs $0.0020–$0.0054).`;
    byId("live-confirm").showModal();
    return;
  }
  busy = true;
  checked = current = null;
  setError();
  controls();
  byId("preview").hidden = true;
  byId("run-result").replaceChildren(el("p", form.mode === "saved" ? "Opening the recorded result…" : "Processing the checked ticket…", "panel-body"));
  byId("run-result").hidden = false;
  byId("approval").hidden = true;
  try {
    current = await api("run", {form, token: response.token, confirmation: confirmed ? response.confirmation : null});
    renderResult(byId("run-result"), current);
    showActions(current);
  } catch (error) {
    byId("run-result").replaceChildren(el("p", error.message, "panel-body error"));
    byId("run-result").setAttribute("role", "status");
  } finally {
    busy = false;
    controls();
  }
}

function makeTable(headers) {
  const table = el("table");
  const header = el("tr");
  headers.forEach(title => { const cell = el("th", title); cell.scope = "col"; header.append(cell); });
  table.createTHead().append(header);
  return [table, table.createTBody()];
}

function cells(tableBody, entries) {
  const row = tableBody.insertRow();
  entries.forEach(value => {
    const cell = row.insertCell();
    if (value instanceof Node) cell.append(value);
    else cell.textContent = value;
  });
  return row;
}

async function showEdges() {
  const target = byId("edge-content");
  const summary = byId("edge-summary");
  const started = ++edgeRevision;
  target.replaceChildren();
  summary.textContent = "Loading saved edge evidence…";
  try {
    const data = await api("edge");
    if (edgeRevision !== started) return;
    const {numerator, denominator} = data.automated;
    summary.textContent = `${numerator}/${denominator} checks pass against predefined expectations.`;
    const [table, body] = makeTable(["Ticket", "Expected behavior", "Recorded result", "Check result"]);
    for (const row of data.rows) {
      const button = el("button", row.ticket_id, "inline-button");
      button.type = "button";
      button.addEventListener("click", () => showEdge(row));
      const expectation = objectView(row.expectation.required_behaviors);
      const outcome = row.outcome ? labelFor(dispositionNames, row.outcome.disposition) : row.error;
      const automated = row.automated ? row.automated.automated_checks_pass ? "Pass" : "Fail" : "Unavailable";
      const tr = cells(body, [button, expectation, outcome, el("span", automated, automated.toLowerCase())]);
      tr.dataset.ticket = row.ticket_id;
      tr.cells[2].title = row.outcome ? routeBadge(row.outcome) : row.error;
    }
    target.replaceChildren(table);
  } catch (error) {
    if (edgeRevision === started) summary.textContent = error.message;
  }
}

async function showEdge(row) {
  const dialog = byId("edge-dialog");
  byId("edge-title").textContent = row.ticket_id;
  const detail = byId("edge-detail");
  detail.replaceChildren(el("p", "Loading saved output…"));
  dialog.showModal();
  try {
    const result = await api(`edge/result?ticket_id=${encodeURIComponent(row.ticket_id)}`);
    if (!dialog.open || byId("edge-title").textContent !== row.ticket_id) return;
    const summary = el("section", undefined, "panel-body");
    summary.append(el("h3", "Expected behavior"), objectView(row.expectation.required_behaviors),
      el("h3", "Check details"), renderChecks(row.automated?.checks));
    const recorded = el("section", undefined, "panel");
    renderResult(recorded, result);
    detail.replaceChildren(summary, recorded);
  } catch (error) { detail.replaceChildren(el("p", error.message, "error")); }
}

function formatMetric(value) {
  if (!value) return "—";
  const percent = number => `${(100 * number).toFixed(1)}%`;
  return `${value.numerator}/${value.denominator} · ${percent(value.value)}${value.wilson95 ? ` (${value.wilson95.map(percent).join("–")})` : ""}`;
}

function renderChecks(checks) {
  const list = el("ul");
  for (const [key, value] of Object.entries(checks || {})) list.append(el("li", `${value === true ? "✓" : value === false ? "✗" : "—"} ${labelFor(checkNames, key)}`));
  return list;
}

async function editScenario() {
  if (busy) return;
  const form = readForm();
  const started = revision;
  busy = true; controls();
  try {
    const response = checked?.response || await api("check", form);
    if (started !== revision) return;
    const projection = response.projection;
    const dataset = /^INC-\d{5}$/.test(projection.ticket_id);
    byId("kind").value = dataset ? "dataset" : "text";
    byId("ticket-id").value = dataset ? projection.ticket_id : "";
    byId("ticket-text").value = [projection.subject, projection.description].filter(Boolean).join(". ");
    for (const [key, id] of [["store_id", "store"], ["asset_id", "asset"], ["priority", "priority"], ["category", "category"]]) byId(id).value = projection[key] || "";
    let message = "";
    if (form.mode === "saved" && !dataset) {
      one('input[name="mode"][value="practice"]').checked = true;
      message = "Saved results exist only for the recorded ticket. Switched to Practice. Select Live Vertex to run it for real.";
    }
    if (dataset && form.mode === "saved") byId("saved-source").value = form.source;
    byId("task").value = form.task;
    scenario = null; setMode(); clearCheck();
    if (message) byId("preview-content").replaceChildren(el("p", message, "check-status"));
    byId(dataset ? "ticket-id" : "ticket-text").focus();
  } catch (error) { setError(error.message); }
  finally { busy = false; controls(); }
}

async function showResults() {
  const target = byId("results");
  target.replaceChildren(el("p", "Loading saved evaluation evidence…", "muted"));
  try {
    const data = await api("results");
    const [routing, routingBody] = makeTable(["Candidate", "Task", "Routing accuracy", "Majority baseline", "History rule", "Unsafe L1", "Draft delivery"]);
    const [reviews, reviewsBody] = makeTable(["Candidate", "Sample usable", "Pool usable"]);
    const [trial, trialBody] = makeTable(["Model", "Dev task", "Routing accuracy", "Unsafe L1", "Delivered L2"]);
    for (const {label, source, rows} of data.candidates) {
      for (const row of rows) {
        const tr = cells(routingBody, [`${label} (${label === "v8" ? "presented" : "earlier"})`, labelFor(taskNames, row.task), formatMetric(row.accuracy), formatMetric(row.baselines.majority), formatMetric(row.baselines.history_rule), formatMetric(row.unsafe_l1), formatMetric(row.delivery)]);
        tr.cells[0].title = source;
        if (label === "v8") tr.classList.add("presented");
      }
    }
    data.usability.forEach(row => {
      const presented = String(row[0]).includes("v8");
      const tr = cells(reviewsBody, [`${row[0]} (${presented ? "presented" : "earlier"})`, row[1], row[2]]);
      tr.cells[0].title = row.at(-1);
      if (presented) tr.classList.add("presented");
    });
    for (const {label, source, rows} of data.trial) {
      for (const row of rows) {
        const tr = cells(trialBody, [label, labelFor(taskNames, row.task), formatMetric(row.accuracy), formatMetric(row.unsafe_l1), formatMetric(row.delivered_escalation)]);
        tr.cells[0].title = source;
      }
    }
    const wrap = table => { const div = el("div", undefined, "table-wrap"); div.append(table); return div; };
    target.replaceChildren(
      el("p", "Saved model results. Proportions show numerator, denominator and Wilson 95% confidence interval.", "lede"),
      el("h2", "Held-out routing, safety and delivery"), wrap(routing),
      el("h2", "Draft review against the rubric"), wrap(reviews),
      el("p", "Review samples and pools differ. Guard changes and request fingerprints also differ across candidates. This comparison does not isolate a single cause.", "muted"),
      el("h2", "Gemini 3.1 vs 3.5 Flash-Lite"), wrap(trial),
      el("p", "Matched development trial on 66 tickets per task and the same code and prompt. The prompt was developed on 3.1.", "muted"),
      el("p", "Edge expectations are predefined. Acceptance on client-supplied tickets remains open.", "muted"),
      ...data.errors.map(message => { const line = el("p", "Some saved evaluation evidence is unavailable.", "error"); line.title = message; return line; }));
    target.title = `Sources: ${data.comparison_source}; model-selection report and saved development reports`;
  } catch (error) {
    target.replaceChildren(el("p", error.message, "error"));
  }
}

function showView(view) {
  all("[data-view]").forEach(button => {
    const active = button.dataset.view === view;
    byId(`view-${button.dataset.view}`).hidden = !active;
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  if (view === "edge") showEdges();
  if (view === "results") showResults();
}

async function start() {
  byId("ticket-form").addEventListener("submit", checkTicket);
  byId("ticket-inputs").addEventListener("change", () => { fields(); clearCheck(); });
  byId("ticket-inputs").addEventListener("input", () => { fields(); clearCheck(); });
  all('input[name="mode"]').forEach(input => input.addEventListener("change", () => { setMode(); clearCheck(); }));
  all("[data-view]").forEach(button => button.addEventListener("click", () => showView(button.dataset.view)));
  byId("run-button").addEventListener("click", () => runTicket());
  byId("live-cancel").addEventListener("click", () => byId("live-confirm").close());
  byId("live-submit").addEventListener("click", () => { byId("live-confirm").close(); runTicket(true); });
  byId("edge-close").addEventListener("click", () => byId("edge-dialog").close());
  byId("clear-scenario").addEventListener("click", editScenario);
  try {
    settings = await api("info");
    const select = byId("saved-source");
    const development = el("optgroup"); development.label = "Development runs";
    const sources = [["", "Find matching recorded output (default)"], ...settings.sources.map(source => [source, source === "frozen-v8-vertex" ? "Final test run (v8)" : source === "frozen-v8-vertex-edge" ? "Edge test run (v8)" : humanize(source)])];
    for (const [value, label] of sources) {
      const option = el("option", label); option.value = value;
      (value.startsWith("dev-") ? development : select).append(option);
    }
    if (development.children.length) select.append(development);
    for (const item of settings.scenarios) {
      const card = el("article", undefined, "panel scenario-card");
      const button = el("button", `Load ${item.title}`, "secondary");
      button.type = "button";
      button.addEventListener("click", () => selectScenario(item));
      card.append(el("p", `${modeNames[item.mode]} · ${item.task}`, "meta"), el("h2", item.title), el("p", item.description), button);
      byId("scenarios").append(card);
    }
    setMode();
  } catch (error) { setError(error.message); }
}

start();
