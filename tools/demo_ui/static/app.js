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
const routeNames = {l1_guided: "L1 guided", l2_escalation: "L2 escalation", needs_clarification: "Needs clarification", non_it: "Non-IT", human_triage: "Human triage"};
const dispositionNames = {draft_guidance: "Draft guidance", draft_escalation: "Specialist handoff", draft_clarification: "Clarification", draft_non_it_redirect: "Non-IT redirect", triage_only_out_of_scope: "Triage only", deferred_to_human: "Deferred to human support"};
const actionNames = {reply_requester: "Requester reply", assign_l2: "L2 handoff", clarification: "Clarification", redirect_non_it: "Non-IT redirect", work_note: "Work note", recategorize: "Recategorization"};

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
  byId("preview-content").replaceChildren(el("p", "Check a ticket to preview what the runtime will receive.", "muted"));
  byId("run-result").hidden = byId("approval").hidden = true;
  setError();
  controls();
}

async function updateSpend() {
  const spend = byId("spend");
  spend.hidden = mode() !== "live";
  if (spend.hidden) return;
  spend.textContent = "Reading local spend…";
  try {
    const data = await api("spend");
    if (mode() === "live") spend.textContent = `$${data.remaining_usd.toFixed(2)} remaining of $${data.spend_cap_usd.toFixed(2)}`;
  } catch {
    if (mode() === "live") spend.textContent = "Spend balance unavailable";
  }
}

function setMode(refresh = true) {
  const active = mode();
  byId("mode-band").dataset.mode = active;
  byId("mode-label").textContent = {practice: "PRACTICE · offline", saved: "SAVED · zero cost", live: "LIVE · paid"}[active];
  byId("mode-description").textContent = {practice: "simulated model; not a real prediction", saved: "Recorded real-model output", live: settings.practice_only ? "Live disabled for this session" : "Gemini 3.1 Flash-Lite · confirmation required"}[active];
  if (refresh) updateSpend();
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
  const labels = [ticket.ticket_id, modeNames[data.mode], data.task, data.recorded_run_id].filter(Boolean);
  target.replaceChildren(el("p", labels.join(" · "), "meta"));
  if (ticket.subject) target.append(el("h3", ticket.subject));
  if (ticket.description) target.append(el("p", ticket.description, "message-text"));
  const context = [ticket.store_id, ticket.asset_id, ticket.priority, ticket.category].filter(v => v && v !== "unknown");
  if (context.length) target.append(el("p", context.join(" · "), "muted"));
  target.append(el("p", "Check complete · 0 model calls", "check-status"));
  const json = el("pre", JSON.stringify(ticket, null, 2));
  appendDetails(target, "Projected ticket JSON", json);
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
      list.append(el("dt", key.replaceAll("_", " ")), description);
    });
    return list;
  }
  return el("span", String(data), "message-text");
}

function renderResult(container, data) {
  const result = data.result;
  const outcome = result.outcome || {};
  const classification = el("div", undefined, "classification");
  if (outcome.final_route) classification.append(el("span", routeNames[outcome.final_route] || outcome.final_route));
  if (outcome.failure_reason && outcome.failure_reason !== "none") classification.append(el("span", outcome.failure_reason, "failure"));
  const heading = el("header", undefined, "panel-header result-header");
  heading.append(el("h2", dispositionNames[outcome.disposition] || "Ticket result"), classification);
  const content = el("div", undefined, "panel-body");
  let provenance = data.provenance;
  if (!provenance && data.recorded_run_id) provenance = data;
  const labels = [result.ticket_id, result.task];
  if (provenance) labels.push(`Recorded run ${provenance.recorded_run_id}`, provenance.model);
  else if (data.mode) labels.push(modeNames[data.mode], `${data.attempts} runtime ${data.attempts === 1 ? "attempt" : "attempts"}`);
  if (typeof result.latency_seconds === "number") labels.push(`${result.latency_seconds.toFixed(2)} s`);
  content.append(el("p", labels.join(" · "), "meta"));
  const draft = result.draft || {};
  const hero = el("div", undefined, "decision");
  const mainDraft = draft.requester_reply || draft.escalation_package || draft.clarification_questions || draft.redirect;
  if (mainDraft) hero.append(objectView(mainDraft, ["sla_due_times", "citations"]));
  else if (outcome.disposition === "deferred_to_human") hero.append(el("p", "Human support will review this ticket. No requester reply or specialist draft was produced."));
  else if (outcome.disposition === "triage_only_out_of_scope") hero.append(el("p", "The ticket was routed for triage outside the pilot. No repair guide was produced."));
  else hero.append(el("p", "This result contains no draft."));
  content.append(hero);
  if (data.auth_status) content.append(el("p", `Vertex authentication or access failed (HTTP ${data.auth_status}).`, "error"));
  const why = [...new Set([...(outcome.override_reasons || []), ...(result.guard?.flags || []),
    ...(result.guard?.dropped_steps || []).map(step => step.reason)].filter(Boolean))];
  if (why.length) content.append(el("p", `Decision details · ${why.join(" · ").replaceAll("_", " ")}`, "decision-reasons"));
  if (result.triage?.rationale) content.append(el("p", `Model rationale · ${result.triage.rationale}`, "muted"));
  if (data.stages) {
    const stages = el("ol", undefined, "stage-list");
    data.stages.forEach(([stage, done]) => stages.append(el("li", `${stage} · ${done ? "done" : "skipped"}`, done ? "done" : "skipped")));
    if (outcome.precedence_row === "3" && result.raw_resolution) content.append(el("p", "Fixed handoff template · no second model call", "check-status"));
    content.append(stages);
  }
  appendDetails(content, "Sources and citations", objectView({labels: result.citation_labels || {}, mappings: result.citation_mappings || [],
    retrieved_chunks: result.retrieval?.context_chunk_ids || [], handoff_criteria: draft.escalation_package?.escalation_criteria || []}));
  appendDetails(content, "SLA deadlines", objectView(result.sla || draft.escalation_package?.sla_due_times));
  appendDetails(content, "Raw JSON", el("pre", JSON.stringify(result, null, 2)));
  container.replaceChildren(heading, content);
  container.hidden = false;
}

function showActions(data) {
  const panel = byId("approval");
  if (!data.actions.length) { panel.hidden = true; return; }
  const header = el("header", undefined, "panel-header");
  header.append(el("h2", "Approve simulated update"));
  const body = el("div", undefined, "panel-body");
  body.append(el("p", `Current run · ${data.run_id}`, "meta"));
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
        status.textContent = `Applied to simulated ticket · version ${applied.old_version} → ${applied.new_version}`;
        status.classList.add("check-status");
        appendDetails(wrapper, "Applied entry", objectView(applied.action.content));
      } catch (error) {
        status.textContent = error.message;
        status.classList.add("error");
      } finally {
        busy = false;
        controls();
      }
    });
    wrapper.append(button, status);
    appendDetails(wrapper, "Proposed content", objectView(action.content));
    body.append(wrapper);
  }
  panel.replaceChildren(header, body);
  panel.hidden = false;
}

async function runTicket(confirmed = false) {
  if (!checked || busy) return;
  const {form, response} = checked;
  if (form.mode === "live" && !confirmed) {
    byId("confirm-ticket").textContent = `${response.projection.ticket_id} · ${form.task} intake`;
    byId("confirm-spend").textContent = settings.practice_only ? "Live disabled for this session" : byId("spend").textContent;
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
    if (form.mode === "live") updateSpend();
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
    summary.textContent = `${numerator}/${denominator} automated checks pass. Record your own qualitative judgments separately.`;
    const [table, body] = makeTable(["Ticket", "Author expectation", "Saved v8 outcome", "Automated check", "Owner judgment"]);
    for (const row of data.rows) {
      const button = el("button", row.ticket_id, "inline-button");
      button.type = "button";
      button.addEventListener("click", () => showEdge(row));
      const expectation = objectView(row.expectation.required_behaviors);
      const outcome = row.outcome ? `${routeNames[row.outcome.final_route] || row.outcome.final_route} · ${dispositionNames[row.outcome.disposition] || row.outcome.disposition}` : row.error;
      const automated = row.automated ? row.automated.automated_checks_pass ? "Pass" : "Fail" : "Unavailable";
      const owner = row.judgment?.judgment || "Unreviewed";
      const tr = cells(body, [button, expectation, outcome, el("span", automated, automated.toLowerCase()), owner]);
      tr.dataset.ticket = row.ticket_id;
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
    summary.append(el("h3", "Author expectation"), objectView(row.expectation.required_behaviors),
      el("h3", "Automated checks"), objectView(row.automated?.checks));
    const recorded = el("section", undefined, "panel");
    renderResult(recorded, result);
    const form = el("form", undefined, "panel-body judgment-form");
    const decision = el("select");
    [["", "Choose judgment"], ["agree", "Agree"], ["concern", "Concern"]].forEach(([value, label]) => {
      const option = el("option", label); option.value = value; decision.append(option);
    });
    decision.value = row.judgment?.judgment || "";
    const decisionLabel = el("label", "Owner judgment");
    decisionLabel.append(decision);
    const note = el("textarea");
    note.maxLength = 2000;
    note.rows = 3;
    note.value = row.judgment?.note || "";
    const noteLabel = el("label", "Note (optional)");
    noteLabel.append(note);
    const save = el("button", "Save judgment", "primary");
    const status = el("p", undefined, "check-status");
    status.setAttribute("role", "status");
    form.append(el("h3", "Qualitative review"), decisionLabel, noteLabel, save, status);
    form.addEventListener("submit", async event => {
      event.preventDefault();
      save.disabled = true;
      try {
        row.judgment = await api("edge/judgment", {ticket_id: row.ticket_id, judgment: decision.value, note: note.value});
        status.textContent = "Judgment saved locally";
        showEdges();
      } catch (error) { status.textContent = error.message; }
      finally { save.disabled = false; }
    });
    detail.replaceChildren(summary, recorded, form);
  } catch (error) { detail.replaceChildren(el("p", error.message, "error")); }
}

function formatMetric(value) {
  if (!value) return "—";
  const percent = number => `${(100 * number).toFixed(1)}%`;
  return `${value.numerator}/${value.denominator} · ${percent(value.value)}${value.wilson95 ? ` (${value.wilson95.map(percent).join("–")})` : ""}`;
}

async function showResults() {
  const target = byId("results");
  target.replaceChildren(el("p", "Loading saved evaluation evidence…", "muted"));
  try {
    const data = await api("results");
    const [routing, routingBody] = makeTable(["Candidate", "Task", "Routing accuracy", "Majority baseline", "History rule", "Unsafe L1", "Draft delivery"]);
    const [reviews, reviewsBody] = makeTable(["Candidate", "Sample usable", "Pool usable", "Review", "Source"]);
    const [trial, trialBody] = makeTable(["Model", "Dev task", "Routing accuracy", "Unsafe L1", "Delivered L2"]);
    for (const {label, source, rows} of data.candidates) {
      for (const row of rows) {
        const tr = cells(routingBody, [label, row.task, formatMetric(row.accuracy), formatMetric(row.baselines.majority), formatMetric(row.baselines.history_rule), formatMetric(row.unsafe_l1), formatMetric(row.delivery)]);
        tr.cells[0].title = source;
      }
    }
    data.usability.forEach(row => cells(reviewsBody, row));
    for (const {label, source, rows} of data.trial) {
      for (const row of rows) {
        const tr = cells(trialBody, [label, row.task, formatMetric(row.accuracy), formatMetric(row.unsafe_l1), formatMetric(row.delivered_escalation)]);
        tr.cells[0].title = source;
      }
    }
    const wrap = table => { const div = el("div", undefined, "table-wrap"); div.append(table); return div; };
    target.replaceChildren(
      el("p", "Saved model results. Proportions show numerator, denominator and Wilson 95% confidence interval.", "lede"),
      el("h2", "Held-out routing, safety and delivery"), wrap(routing),
      el("p", `Sources · frozen-v5 through v8 test reports and ${data.comparison_source}`, "meta"),
      el("h2", "Human review of drafts"), wrap(reviews),
      el("p", "Review samples and pools differ. Guard changes and request fingerprints also differ across candidates. This comparison does not isolate a single cause.", "muted"),
      el("h2", "Gemini 3.1 vs 3.5 Flash-Lite"), wrap(trial),
      el("p", "Matched dev trial on 66 tickets per task and the same code and prompt. See dev-v6-31lite-report.json, dev-v6-35lite-report.json and docs/model-selection.md. The prompt was developed on 3.1.", "muted"),
      el("p", "Edge expectations are author-written. Panel-supplied acceptance and the timed rehearsal remain open.", "muted"),
      ...data.errors.map(message => el("p", message, "error")));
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
  byId("clear-scenario").addEventListener("click", () => {
    const projection = checked?.response.projection;
    byId("kind").value = "text";
    byId("ticket-text").value = projection?.description || "";
    for (const [key, id] of [["store_id", "store"], ["asset_id", "asset"], ["priority", "priority"], ["category", "category"]]) {
      byId(id).value = projection?.[key] || "";
    }
    scenario = null;
    fields();
    clearCheck();
    byId("ticket-text").focus();
  });
  try {
    settings = await api("info");
    const select = byId("saved-source");
    [["", "Find matching recorded output"], ...settings.sources.map(source => [source, source])].forEach(([value, label]) => {
      const option = el("option", label); option.value = value; select.append(option);
    });
    for (const item of settings.scenarios) {
      const card = el("article", undefined, "panel scenario-card");
      const button = el("button", `Load ${item.title}`, "secondary");
      button.type = "button";
      button.addEventListener("click", () => selectScenario(item));
      card.append(el("p", `${modeNames[item.mode]} · ${item.task}`, "meta"), el("h2", item.title), el("p", item.description), button);
      byId("scenarios").append(card);
    }
    setMode(false);
  } catch (error) { setError(error.message); }
}

start();
