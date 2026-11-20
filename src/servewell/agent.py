"""One deterministic ticket workflow over once-per-run offline resources."""
import time
from dataclasses import asdict

from .audit import clean, write_trace
from .citations import labels_for, resolve_citations
from .config import Settings
from .data import load_tickets
from .enrich import enrich
from .guardrails import check_resolution, narrative_errors
from .history import History
from .intake import IncomingTicket, accept_json, scope_after_triage
from .itsm import ITSM
from .kb import load_chunks
from .llm import LLM, ModelFailure
from .outcome import confirm_delivery, resolve_outcome, triage_issues
from .facts import code_supported, factual_sources, verify_tried_steps
from .impact import verified_impact
from .printer_policy import PrinterPolicy
from .prompts import EscalationPackage, Resolution, SlaDueTimes, Step
from .retrieval import Retriever, build_query
from .storage import fingerprint, safe_name
from .tools import Tools


class Runtime:
    def __init__(self, llm: LLM, *, settings: Settings | None = None, run_id: str, simulate=True):
        self.settings, self.llm = settings or Settings(), llm
        self.run_id, self.simulate = safe_name(run_id), simulate
        self.tickets = load_tickets(self.settings.dataset)
        self.tools = Tools(self.settings.dataset)
        self.history = History(self.tickets, self.settings.history_limit, self.settings.referenced_limit)
        self.chunks = load_chunks(self.settings.dataset)
        self.retriever = Retriever(self.chunks, k1=self.settings.bm25_k1, b=self.settings.bm25_b)
        self.policy = PrinterPolicy(self.chunks)
        self.itsm = ITSM(self.settings.root)

    def _template(self, current, triage, sla, asset, store) -> Resolution:
        """Fixed specialist handoff. Carries only source-verified facts; each 'unknown' becomes a collect item."""
        errors = [code for code in triage.error_codes if code_supported(code, factual_sources(current, asset, sla))]
        tried, _ = verify_tried_steps(current, triage.steps_already_tried)
        impact = verified_impact(triage.stated_impact_quote, current.description)
        if impact and narrative_errors("store_impact", impact, current, factual_sources(current, asset, {}, store)):
            impact = None  # an optional quote must never defer the fixed handoff; support collects it instead
        return Resolution(escalation=EscalationPackage(
            executive_summary=current.subject or current.description[:160],
            asset_id=current.asset_id or "unknown", error_codes=errors or "unknown",
            steps_already_tried=[step for step in tried if step.status == "done"] or "unknown", store_impact=impact or "unknown",
            priority=current.priority,
            sla_due_times=SlaDueTimes.from_lookup(sla),
            escalation_criteria=[Step(text="undocumented_system", citations=["tool:version-matrix"])],
            recommended_next_steps=[]))

    def run_ticket(self, payload: dict | IncomingTicket, *, task="fresh") -> dict:
        start = time.monotonic()
        triage, resolution, checked, enriched = None, None, None, None
        result = {"backend": self.llm.backend, "run_id": self.run_id, "task": task,
                  "manifest_hash": self.llm.manifest["hash"], "exit_code": 0}
        try:
            current = payload if isinstance(payload, IncomingTicket) else accept_json(payload, task=task)
            safe_name(current.ticket_id)
        except (ValueError, TypeError):
            result.update(ticket_id="INVALID-" + fingerprint(str(payload))[:12],
                          outcome=resolve_outcome(None, input_invalid=True).model_dump(),
                          input_error="Invalid ticket; rejected before model request", proposed_actions=[])
            return self._finish(result, start)
        result["ticket_id"] = current.ticket_id
        enriched = enrich(current, self.tools, self.history)
        current = enriched.ticket
        flags = list(enriched.flags)
        hits = self.retriever.rank(build_query(current, self.settings.subject_weight))
        try:
            context = self.retriever.assemble(hits, raw_k=self.settings.raw_k, token_cap=self.settings.token_cap)
        except ValueError:
            result.update(outcome=resolve_outcome(None, call1_failure="llm_schema_invalid").model_dump(),
                          context_failure="forced_context_over_cap", proposed_actions=[])
            return self._finish(result, start)
        projection = current.prompt_data(task)
        evidence = {"ticket": projection, "context": [asdict(c) for c in context.chunks],
                    "asset": enriched.asset, "store": enriched.store, "version": enriched.version,
                    "history": enriched.history, "referenced_tickets": enriched.referenced_tickets,
                    "flags": flags, "warranty_status": enriched.warranty_status}
        labels = labels_for(evidence["context"])
        result["citation_labels"], result["citation_mappings"] = labels, []
        call1_failure = call2_failure = None
        ticket_run_id = f"{task}-{current.ticket_id}"
        try:
            triage = self.llm.request(ticket_run_id, "triage", evidence)
            triage, records = resolve_citations(triage, labels, "triage")
            result["citation_mappings"].extend(records)
            if any(row["chunk_id"] is None for row in records): flags.append("citation_not_in_context")
            verified, rejected = verify_tried_steps(current, triage.steps_already_tried)
            triage = triage.model_copy(update={"steps_already_tried": verified})
            result["tried_step_verification"] = {"verified": [step.model_dump() for step in verified], "rejected": rejected}
            if rejected: flags.append("tried_step_unverified")
        except ModelFailure as failure:
            call1_failure = failure.reason
            result["exit_code"] = failure.exit_code
            result["quota"] = failure.quota
            result["ticket_allowance_exhausted"] = failure.terminal
        scope = {"in_pilot_scope": False, "flags": [], "clarification_questions": []}
        sla = {"available": False, "reason": "SLA unavailable: triage failed"}
        if triage and not triage_issues(triage):
            scope = scope_after_triage(current, inferred_category=triage.inferred_category,
                printer_issue=triage.printer_issue, undocumented_system="undocumented_system" in flags,
                asset_type=enriched.asset["asset_type"] if enriched.asset else None)
            flags.extend(scope["flags"])
            sla = self.tools.sla(current, inferred_category=triage.inferred_category,
                                 category_conflict="category_conflict" in flags)
        preliminary = resolve_outcome(triage, flags=flags, in_scope=scope["in_pilot_scope"],
            call1_failure=call1_failure, top_score=hits[0].score, retrieval_floor=self.settings.retrieval_floor,
            confidence_threshold=self.settings.confidence_threshold, preflight=True)
        if preliminary.precedence_row == "3":
            resolution = self._template(current, triage, sla, enriched.asset, enriched.store)
        elif preliminary.precedence_row == "11" and scope["in_pilot_scope"] and triage.model_route in {"l1_guided", "l2_escalation"}:
            try:
                resolution = self.llm.request(ticket_run_id, "resolution", {
                    **evidence, "triage": triage.model_dump(mode="json"), "sla": sla})
            except ModelFailure as failure:
                call2_failure = failure.reason
                result["exit_code"] = failure.exit_code
                result["quota"] = failure.quota
                result["ticket_allowance_exhausted"] = failure.terminal
        if resolution:
            result["raw_resolution"] = resolution.model_dump(mode="json")
            result["model_work_note_unverified"] = resolution.work_note
            resolution, records = resolve_citations(resolution, labels, "resolution")
            result["citation_mappings"].extend(records)
            checked = check_resolution(resolution, route=preliminary.final_route, ticket=current,
                asset=enriched.asset, sla=sla, context=context.chunks, policy=self.policy,
                undocumented="undocumented_system" in flags, steps_already_tried=triage.steps_already_tried,
                triage=triage, store=enriched.store, task=task)
        outcome = resolve_outcome(triage, flags=flags, in_scope=scope["in_pilot_scope"],
            call1_failure=call1_failure, call2_failure=call2_failure, top_score=hits[0].score,
            retrieval_floor=self.settings.retrieval_floor, confidence_threshold=self.settings.confidence_threshold, guard=checked)
        questions = list(dict.fromkeys(scope["clarification_questions"] + (triage.clarification_questions if triage else [])))
        if outcome.final_route == "needs_clarification" and not questions:
            questions = ["Please confirm the affected asset ID, store and exact symptoms/error message."]
        draft = None
        if outcome.disposition == "draft_guidance" and checked:
            draft = {"requester_reply": checked.requester_text, "l1_work_note": checked.work_note}
        elif outcome.disposition == "draft_escalation" and checked:
            draft = {"escalation_package": checked.escalation, "l1_work_note": checked.work_note}
        elif outcome.disposition == "draft_clarification":
            draft = {"clarification_questions": questions}
        elif outcome.disposition == "draft_non_it_redirect":
            draft = {"redirect": "Please contact the appropriate HR/payroll team for this non-IT request."}
        proposals = self._proposals(outcome, draft, triage, scope)
        confirm_delivery(outcome, draft, proposals, checked)
        if self.simulate:
            proposals = self.itsm.propose(current.ticket_id, projection, proposals,
                                          run_id=self.run_id, backend=self.llm.backend)
        else:
            proposals = [{**p, "action_id": fingerprint([self.run_id, current.ticket_id, p])[:24],
                          "status": "pending", "backend": self.llm.backend} for p in proposals]
        result.update(projection=projection, ignored_fields=current.ignored_fields,
            enrichment={k: v for k, v in asdict(enriched).items() if k != "ticket"},
            scope=scope, sla=sla, triage=triage.model_dump(mode="json") if triage else None,
            retrieval={"raw_doc_ranking": self.retriever.doc_ranking(hits), "top_raw_score": hits[0].score,
                       "context_chunk_ids": [c.chunk_id for c in context.chunks], "forced_ids": context.forced_ids,
                       "dropped_ids": context.dropped_ids, "estimated_tokens": context.estimated_tokens},
            guard=clean(asdict(checked)) if checked else None, draft=draft, outcome=outcome.model_dump(),
            proposed_actions=proposals)
        result.setdefault("raw_resolution", None)
        return self._finish(result, start)

    def _finish(self, result, start):
        result["latency_seconds"] = time.monotonic()-start
        trace = write_trace(self.run_id, result["ticket_id"], result, self.settings.root)
        result["trace"] = str(trace)
        return result

    @staticmethod
    def _proposals(outcome, draft, triage, scope):
        proposals = []
        if draft:
            kind = {"draft_guidance": "reply_requester", "draft_escalation": "assign_l2",
                    "draft_clarification": "clarification", "draft_non_it_redirect": "redirect_non_it"}[outcome.disposition]
            proposals.append({"kind": kind, "content": draft})
        else:
            proposals.append({"kind": "work_note", "content": {
                "summary": "Human triage required" if outcome.disposition == "deferred_to_human" else "Out-of-scope triage only; no guidance",
                "final_route": outcome.final_route, "failure_reason": outcome.failure_reason}})
        if scope.get("proposed_work_note"):
            proposals.append({"kind": "recategorize", "content": scope["proposed_work_note"]})
        if "redirect_non_it" in outcome.extra_actions:
            proposals.append({"kind": "redirect_non_it", "content": "Please contact the appropriate HR/payroll team for the non-IT part of this request."})
        return proposals
