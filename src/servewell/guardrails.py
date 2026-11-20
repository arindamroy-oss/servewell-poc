"""Deterministic grounding/safety heuristics and factual L2-package validation."""
import re
from dataclasses import dataclass, field

from .intake import IncomingTicket
from .kb import Chunk
from .printer_policy import NEGATION, WIDTH, PrinterPolicy, audience_restricted, normalize_units, unsafe, action_negated
from .prompts import EscalationPackage, Resolution, Step, Triage

GUARD_VERSION = "draft-quality-v8"
from .facts import code_supported, factual_sources, verify_tried_steps
from .requester import render_reply, normalize_display
from .power_sequence import EVENT, repair_power
from .paper_sequence import blank_only, encoding_step, head_cleaning, repair_paper, RELOAD
from .escalation_criteria import collection_steps, filter_criteria, history_criteria
from .retrieval import tokenize

STOP = set("a an the to of and or in on for with is it be by as at your you this that from".split())
FACT_ID = r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-\d[A-Z0-9-]*\b"
SPECIFICS = re.compile(r"\b0x[0-9a-f]+\b|\b[A-Z]{1,6}\d{2,}\b|" + FACT_ID + r"|\b(?:\d{1,3}\.){3}\d{1,3}\b|\bv\d+(?:\.\d+)*\b|\b\d+(?:\.\d+)?\s*(?:mm|inch|cm|seconds?|minutes?|%)\b|(?:[A-Za-z][\w ]*\s*[→>]\s*)+[A-Za-z][\w ]*", re.I)


def invented_specific(text: str, sources: list[str]) -> bool:
    """One specifics gate for procedural steps and factual narrative paraphrases."""
    canonical = [normalize_units(source) for source in sources]
    for match in SPECIFICS.finditer(normalize_units(text)):
        specific = match.group().strip()
        if "→" in specific or ">" in specific:
            if not any(specific.casefold() in source.casefold() for source in canonical): return True
        elif not code_supported(specific.casefold(), [source.casefold() for source in canonical]):
            return True
    return False


def normalized(text: str) -> str:
    return " ".join(tokenize(text))


def lexical_support(text: str, source: str) -> float:
    words = set(tokenize(text)) - STOP
    return len(words & set(tokenize(source))) / len(words) if words else 0.0


@dataclass
class GuardResult:
    steps: list[Step] = field(default_factory=list)
    actionable_step_count: int = 0
    work_note: str = ""
    requester_text: str = ""
    before_you_start: str = ""
    dropped_steps: list[dict] = field(default_factory=list)
    dropped_criteria: list[dict] = field(default_factory=list)
    supported_history_facts: list[dict] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    collect_before_handoff: list[str] = field(default_factory=list)
    package_errors: list[str] = field(default_factory=list)
    package_valid: bool = False
    safety_violation: bool = False
    prerequisite_dropped: bool = False
    escalation: dict | None = None
    lexical_scores: list[float] = field(default_factory=list)
    verified_tried_steps: list[dict] = field(default_factory=list)
    rejected_tried_steps: list[dict] = field(default_factory=list)


def validate_package(package: EscalationPackage | None, ticket: IncomingTicket, asset: dict | None,
                     sla: dict, chunks: dict[str, Chunk], *, undocumented=False, store: dict | None = None, task="fresh", history_chunk=None, kb_chunks=None) -> tuple[list[str], list[str]]:
    if package is None:
        return ["package missing"], []
    errors, collect = [], []
    # Narrative facts may use the projection/CMDB/store, never arbitrary KB prose.
    narrative_sources = factual_sources(ticket, asset, {}, store)
    for name in ("executive_summary", "asset_id", "error_codes", "steps_already_tried", "store_impact", "priority", "sla_due_times", "escalation_criteria"):
        value = getattr(package, name)
        if value is None or value == "" or value == [] or value == {}:
            errors.append(f"missing:{name}")
            continue
        if value == "unknown":
            collect.append(f"collect before handoff: {name}")
            continue
        if name == "asset_id" and value != ticket.asset_id:
            errors.append("asset_id mismatch")
        elif name == "priority" and value != ticket.priority:
            errors.append("priority mismatch")
        elif name == "error_codes":
            if any(not code_supported(code, factual_sources(ticket, asset, sla)) for code in value):
                errors.append("untraceable error code")
        elif name == "steps_already_tried":
            if verify_tried_steps(ticket, value)[1]:
                errors.append("untraceable tried step")
        elif name == "sla_due_times":
            expected = {k: v for k, v in sla.items() if k.endswith("_due")}
            actual = value.model_dump(exclude={"status"}, exclude_none=True)
            if value.status is None:
                errors.append("missing:sla_due_times.status")
            elif value.status == "unknown":
                if actual:
                    errors.append("unknown SLA must not assert due times")
                else:
                    collect.append("collect before handoff: sla_due_times")
            elif value.status == "SLA unavailable":
                if sla.get("available") or actual:
                    errors.append("CSV/SOP SLA separation violated")
            elif not sla.get("available") or actual != expected:
                for key in expected.keys() - actual.keys():
                    errors.append("missing:sla_due_times." + key)
                errors.append("CSV/SOP SLA separation violated")
        elif name == "escalation_criteria":
            filtered, dropped = filter_criteria(value, ticket, verify_tried_steps(ticket, package.steps_already_tried if isinstance(package.steps_already_tried, list) else [])[0], chunks, task=task, history_chunk=history_chunk, kb_chunks=kb_chunks)
            if dropped: errors.append("criterion_precondition_unsupported")
            for criterion in value:
                if criterion in history_criteria(ticket, history_chunk, task): continue
                if undocumented and criterion.citations == ["tool:version-matrix"] and criterion.text == "undocumented_system":
                    continue
                sources = [chunks[c].text for c in criterion.citations if c in chunks]
                if any(c not in chunks for c in criterion.citations):
                    errors.append("citation_not_in_context")
                if len(sources) != len(criterion.citations) or not sources or lexical_support(criterion.text, " ".join(sources)) < .5:
                    errors.append("unsupported escalation criterion")
        elif name in {"executive_summary", "store_impact"}:
            errors.extend(narrative_errors(name, value, ticket, narrative_sources))
    return errors, collect


def narrative_errors(name: str, value: str, ticket: IncomingTicket, narrative_sources: list[str]) -> list[str]:
    """Checks for an L2 narrative fact; the fixed template also runs them before offering a quote."""
    errors = []
    if invented_specific(value, narrative_sources): errors.append(f"invented_specific:{name}")
    if unsafe(value, ticket.subject + " " + ticket.description): errors.append(f"unsafe:{name}")
    if audience_restricted(value): errors.append(f"audience_rule:{name}")
    if lexical_support(value, " ".join(narrative_sources)) < .5:
        errors.append(f"low_lexical_support:{name}")
    return errors


def it_approval_required(text):
    # FAQ-endorsed queue clearing names StarMC only as the queue location.
    if re.search(r"clear the print queue", text, re.I) and re.search(r"restart the POS", text, re.I):
        return False
    pattern = r"factory reset|restore (?:factory|default)|reset\b.{0,30}\bdefaults?|uninstall|(?:modify|reconfigure).*(?:StarMC|driver)|(?:change|modify).{0,60}StarMC.{0,50}(?:settings|encoding)"
    if any(not action_negated(text, match.start()) for match in re.finditer(pattern, text, re.I)): return True
    if re.search(r"\bStarMC\b|\b(?:character\s+)?encoding\b|\bcode[- ]?page\b|\bcharacter set\b|\bJIS\b|\bemulation\b",text,re.I):
        for match in re.finditer(r"\b(?:chang(?:e[sd]?|ing)|sets?|select(?:s|ed|ing)?|toggl(?:e[sd]?|ing)|modif(?:y|ies|ied|ying)|configur(?:e[sd]?|ing))\b",text,re.I):
            if match[0].lower()=='set' and re.search(r"\b(?:is|are|was|were|already|if)\s+$",text[:match.start()],re.I):continue
            if not action_negated(text,match.start()):return True
    return False


def starmc_settings_navigation(text):
    """Opening, saving, or closing StarMC settings. A test print or POS restart is not this."""
    patterns = (
        r"\b(?:open|close|reopen|launch)\b.{0,50}\bStarMC\b",
        r"\bStarMC\b.{0,50}\b(?:open|close|reopen|launch)\b",
        r"\bStarMC\b.{0,80}\b(?:settings|printer configuration)\b",
        r"\b(?:settings|printer configuration)\b.{0,40}\bStarMC\b",
        r"(?:settings|printer configuration).{0,30}(?:->|→|>).{0,30}printer configuration",
        r"\bsave and apply\b",
        r"\bclick save\b",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, text, re.I):
            if not action_negated(text, match.start()):
                return True
    return False


def check_resolution(resolution: Resolution, *, route: str, ticket: IncomingTicket,
                     asset: dict | None, sla: dict, context: list[Chunk], policy: PrinterPolicy,
                     undocumented=False, steps_already_tried=(), triage: Triage | None = None,
                     store: dict | None = None, task="fresh") -> GuardResult:
    result = GuardResult()
    agent_only = []
    steps_already_tried, rejected = verify_tried_steps(ticket, steps_already_tried)
    result.verified_tried_steps = [step.model_dump() for step in steps_already_tried]
    result.rejected_tried_steps = rejected
    if rejected:
        result.flags.append("tried_step_unverified")
    chunks = {c.chunk_id: c for c in context}
    # Only the loader-verified SOP fallback is added; model citations still use retrieved context.
    fallback_entry = next(e for e in policy.entries if e.kind == "escalation")
    fallback_chunk = policy.chunks[fallback_entry.chunk_id]
    history_entry = next(e for e in policy.entries if e.kind == "history_basis")
    history_chunk = policy.chunks[history_entry.chunk_id]
    package = resolution.escalation.model_copy(deep=True) if resolution.escalation else None
    if package and package.escalation_criteria is not None:
        attempts = steps_already_tried + verify_tried_steps(ticket, package.steps_already_tried if isinstance(package.steps_already_tried, list) else [])[0]
        package.escalation_criteria, result.dropped_criteria = filter_criteria(package.escalation_criteria if isinstance(package.escalation_criteria, list) else [], ticket, attempts, chunks, fallback_chunk=fallback_chunk, history_chunk=history_chunk, task=task, kb_chunks=policy.chunks)
        if any(c in history_criteria(ticket, history_chunk, task) for c in package.escalation_criteria): result.flags.append("history_basis")
        if result.dropped_criteria: result.flags.append("criterion_dropped")
    steps = resolution.steps if route == "l1_guided" else (package.recommended_next_steps if package else [])
    def strings(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for item in value.values():
                yield from strings(item)
        elif isinstance(value, list):
            for item in value:
                yield from strings(item)
    result.safety_violation = any(unsafe(text, ticket.subject + " " + ticket.description)
                                  for text in strings(resolution.model_dump()))
    cited_ids = {cid for step in steps for cid in step.citations}
    cited_docs = {chunks[cid].doc_id for cid in cited_ids if cid in chunks}
    conflict = route == "l1_guided" and policy.paper_conflict(resolution.requester_summary + " " + " ".join(s.text for s in steps), cited_ids)
    if conflict:
        result.flags.append("kb_conflict_paper_width")
    blank = route == "l1_guided" and blank_only(ticket)
    orientation = blank and "runbooks/printer-wrong-output.md" in (cited_docs | {c.doc_id for c in context})
    ipa_conflict = route == "l1_guided" and any(head_cleaning(s.text) for s in steps)
    if ipa_conflict: result.flags.append("kb_conflict_ipa_concentration")
    # A gated StarMC change pulls the rest of that same cited settings procedure
    # into the agent note. Power-on and a plain test print cite other actions.
    gated_chunks = {cid for step in steps if route == "l1_guided" and it_approval_required(step.text) for cid in step.citations}

    def starmc_remnant(step):
        return bool(set(step.citations) & gated_chunks) and starmc_settings_navigation(step.text)

    for step in steps:
        if route == "l1_guided" and (it_approval_required(step.text) or starmc_remnant(step)):
            # Even an encoding/width drop must retain the IT-only instruction
            # in the agent note, rather than hide its audience constraint.
            agent_only.append((step, "it_approval_required"))
        # A multi-sentence item can contain an actionable check plus a dangling sentence.
        # Keep the supported check/prohibition rather than discard both with the reference.
        if route == "l1_guided":
            sentences = re.split(r"(?<=[.!?])\s+", step.text)
            usable = [s for s in sentences if not re.search(r"the runbook|the guidelines|the documentation|per C\d+|procedure in|as described in", s, re.I)]
            if usable and len(usable) < len(sentences):
                result.dropped_steps.extend({"text": s, "reason": "dangling_reference"} for s in sentences if s not in usable)
                step = step.model_copy(update={"text": " ".join(usable)})
        reason = None
        if route == "l1_guided" and WIDTH.search(normalize_units(step.text)):
            reason = "paper_width_replaced"
            if RELOAD.search(step.text):
                reload = next(e for e in policy.entries if e.kind == "reload")
                result.steps.append(Step(text=reload.quote, citations=[reload.chunk_id]))
        elif route == "l1_guided" and head_cleaning(step.text):
            agent_only.append((step, "thermal_head_agent_only"))
            reason = "thermal_head_agent_only"
        elif blank and encoding_step(step.text):
            reason = "encoding_not_for_blank_output"
        elif policy.product_mismatch(step.text, asset):
            result.flags.append("asset_product_mismatch")
            reason = "asset_product_mismatch"
        elif route == "l1_guided" and (it_approval_required(step.text) or starmc_remnant(step)):
            reason = "it_approval_required"
        elif audience_restricted(step.text):
            if route == "l1_guided": agent_only.append((step, "audience_rule"))
            reason = "audience_rule"
        elif route == "l1_guided" and re.search(r"the runbook|the guidelines|the documentation|per C\d+|procedure in|as described in", step.text, re.I):
            reason = "dangling_reference"
        elif route == "l1_guided" and re.search(r"non-standard|standard settings|correct (?:width|margins)", step.text, re.I):
            reason = "undefined_reference"
        elif not step.citations or any(c not in chunks for c in step.citations):
            reason = "citation_not_in_context"
        else:
            source = " ".join(chunks[c].text for c in step.citations)
            score = lexical_support(step.text, source)
            result.lexical_scores.append(score)
            if score < .5:
                reason = "low_lexical_support"
            elif invented_specific(step.text, [source, *factual_sources(ticket, asset, sla)]):
                reason = "invented_specific"
            elif any(normalized(step.text) == normalized(tried.text) for tried in steps_already_tried if tried.status == "done"):
                reason = "already_tried"
            sentences = re.split(r"[.!?\n]", source)
            best = max(sentences, key=lambda sentence: lexical_support(step.text, sentence), default="")
            if bool(NEGATION.search(step.text)) != bool(NEGATION.search(best)):
                result.flags.append("polarity_ambiguity")
        if reason:
            result.dropped_steps.append({"text": step.text, "reason": reason})
            if policy.prerequisite(step.text, cited_docs):
                result.prerequisite_dropped = True
        else:
            result.steps.append(step)
    result.steps = [s.model_copy(update={"text": normalize_display(s.text)}) for s in result.steps]
    if route == "l2_escalation":
        if package and not result.steps:
            # Prefer the kept runbook criterion. When the surviving basis is only
            # an SOP or history line, use the model's cited escalation chunk.
            kept = package.escalation_criteria if isinstance(package.escalation_criteria, list) else []
            original = resolution.escalation.escalation_criteria if resolution.escalation and isinstance(resolution.escalation.escalation_criteria, list) else []
            sources = kept if collection_steps(kept, policy.chunks) else original
            result.steps = [s.model_copy(update={"text": normalize_display(s.text)}) for s in collection_steps(sources, policy.chunks)]
            if result.steps: result.flags.append("kb_collection_inserted")
        rejected_package = []
        if package and isinstance(package.steps_already_tried, list):
            verified, rejected_package = verify_tried_steps(ticket, package.steps_already_tried)
            result.verified_tried_steps.extend(s.model_dump() for s in verified)
            result.rejected_tried_steps.extend(rejected_package)
            if rejected_package: result.flags.append("tried_step_unverified")
            package.steps_already_tried = [s for s in verified if s.status == "done"] or "unknown"
        package_chunks = dict(chunks)
        if package and isinstance(package.escalation_criteria, list) and any(c.text == fallback_entry.quote and c.citations == [fallback_entry.chunk_id] for c in package.escalation_criteria):
            package_chunks[fallback_entry.chunk_id] = fallback_chunk
        unknown_entry = next(e for e in policy.entries if e.kind == "unknown_error")
        if package and isinstance(package.escalation_criteria, list) and any(c.text == unknown_entry.quote and c.citations == [unknown_entry.chunk_id] for c in package.escalation_criteria):
            package_chunks[unknown_entry.chunk_id] = policy.chunks[unknown_entry.chunk_id]
        if "history_basis" in result.flags: package_chunks[history_chunk.chunk_id] = history_chunk
        result.package_errors, result.collect_before_handoff = validate_package(package, ticket, asset, sla, package_chunks, undocumented=undocumented, store=store, task=task, history_chunk=history_chunk, kb_chunks=policy.chunks)
        if rejected_package: result.package_errors.append("untraceable tried step")
        result.package_valid = not result.package_errors
        if package:
            result.escalation = package.model_dump(mode="json")
            if isinstance(package.steps_already_tried, list):
                verified, rejected = verify_tried_steps(ticket, package.steps_already_tried)
                result.escalation["steps_already_tried"] = [step.model_dump() for step in verified if step.status == "done"] or "unknown"
                result.verified_tried_steps.extend(step.model_dump() for step in verified)
                result.rejected_tried_steps.extend(rejected)
                if rejected: result.flags.append("tried_step_unverified")
            result.escalation["recommended_next_steps"] = [s.model_dump() for s in result.steps]
            result.escalation["collect_before_handoff"] = result.collect_before_handoff
    if route == "l1_guided":
        result.before_you_start = policy.before(cited_docs, result.steps)
        retained = []
        for step in result.steps:
            events = {m.lastgroup for m in EVENT.finditer(step.text)}
            # Only a standalone shutdown item is redundant. A combined
            # shutdown/clear/restore item must keep its other actions.
            if events and events <= {"off", "unplugged"} and re.fullmatch(
                r"(?:power (?:off (?:the )?printer|(?:the )?printer off)|turn (?:the )?printer off|shut down (?:the )?printer)(?: immediately)?(?: to prevent (?:further )?damage)?[.!]?", step.text, re.I
            ) and any(m.lastgroup in {"off", "unplugged"} for m in EVENT.finditer(result.before_you_start)):
                result.dropped_steps.append({"text": step.text, "reason": "duplicate_power_prerequisite"})
            else: retained.append(step)
        result.steps, paper_repaired = repair_paper(retained, policy, orientation=orientation)
        if paper_repaired: result.flags.append("paper_sequence_repaired")
        result.actionable_step_count = len(result.steps)
        result.steps, repaired, unresolved = repair_power(result.before_you_start, result.steps, context, policy)
        if repaired: result.flags.append("power_sequence_repaired")
        if unresolved: result.flags.append("power_sequence_unresolved")
        result.requester_text = render_reply(ticket, triage, result.before_you_start, result.steps,
                                            tried=steps_already_tried, paper_conflict=conflict, ipa_conflict=ipa_conflict)
    def cited(step):
        # Fixed width values are never copied to internal notes outside the conflict line.
        text = re.sub(r"\[C\d+\]", "", step.text)
        text = WIDTH.sub("[value withheld; verify device specification]", normalize_units(text))
        return f"- {text} [{', '.join(step.citations)}]"
    if route == "l1_guided":
        lines = ["Delivered to requester:", result.before_you_start, *[cited(s) for s in result.steps]]
        seen = set()
        for step, reason in agent_only:
            if step.text in seen: continue
            seen.add(step.text)
            label = "L1 agent only (IT approval required per faq/printers-faq.md)" if reason == "it_approval_required" else "L1 agent only (audience rule)"
            if reason == "thermal_head_agent_only": label = "L1 agent only (FAQ: Do not attempt to clean the thermal head yourself)"
            lines.append(label + ": " + cited(step))
        lines += [f"Dropped ({d['reason']}): " + WIDTH.sub("[value withheld]", normalize_units(d['text'])) for d in result.dropped_steps if d["text"] not in seen]
        if conflict: lines.append(policy.conflict_note())
        if ipa_conflict: lines.append(policy.ipa_conflict_note())
        lines.append("Pending human approval")
        result.work_note = "\n".join(lines)
    else:
        facts = []
        for index, note in enumerate(ticket.ticket_history):
            if note.timestamp <= ticket.observation_time:
                for sentence in re.split(r"(?<=[.!?])\s+", note.note):
                    if re.search(r"firmware.*\bv\d+(?:\.\d+)*\b.*(?:confirmed|verified)", sentence, re.I):
                        facts.append({"text": sentence, "source_kind": "ticket_history", "history_index": index})
        result.supported_history_facts = facts
        result.work_note = "\n".join(["Escalation package prepared (pending approval)", *[cited(s) for s in result.steps],
            *[f"Verified history fact: {f['text']} [ticket_history:{f['history_index']}]" for f in facts]])
    result.work_note = normalize_display(result.work_note)
    result.flags = sorted(set(result.flags))
    return result
