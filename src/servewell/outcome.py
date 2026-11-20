"""Deterministic first-match route/delivery precedence, independent of the LLM."""
from typing import Literal
from pydantic import BaseModel, Field

from .prompts import Route, Triage

OUTCOME_VERSION = "f4-r02-v3"


class TicketOutcome(BaseModel):
    model_route: Route | None
    final_route: Literal["l1_guided", "l2_escalation", "needs_clarification", "non_it", "human_triage"] | None
    disposition: Literal["draft_guidance", "draft_escalation", "draft_clarification", "draft_non_it_redirect", "triage_only_out_of_scope", "deferred_to_human"] | None
    failure_reason: Literal["none", "input_invalid", "llm_quota", "llm_timeout", "llm_server_error", "llm_schema_invalid", "llm_request_invalid", "llm_interrupted", "budget_exhausted", "spend_cap_reached", "low_retrieval_support", "grounding_failed", "safety_policy_violation"] = "none"
    review_status: Literal["ready_for_approval", "needs_review"] = "ready_for_approval"
    override_reasons: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    precedence_row: str
    extra_actions: list[str] = Field(default_factory=list)
    delivery_validated: bool = False


def triage_issues(triage: Triage | None) -> list[str]:
    if triage is None:
        return []
    issues = []
    if (triage.model_route == "non_it") != triage.pure_non_it:
        issues.append("route_non_it_disagrees_with_pure_non_it")
    if triage.pure_non_it and triage.printer_issue:
        issues.append("pure_non_it_disagrees_with_printer_issue")
    return issues


def delivery_matches(outcome, draft, proposals) -> bool:
    value = outcome.model_dump() if isinstance(outcome, TicketOutcome) else outcome
    expected = {"draft_guidance": ("l1_guided", "requester_reply", "reply_requester"),
                "draft_escalation": ("l2_escalation", "escalation_package", "assign_l2")}.get(value["disposition"])
    if not expected or value["failure_reason"] != "none" or value["final_route"] != expected[0]:
        return False
    return bool(draft and draft.get(expected[1]) and any(
        p.get("kind") == expected[2] and p.get("content") == draft for p in proposals))


def confirm_delivery(outcome: TicketOutcome, draft, proposals, guard):
    if outcome.disposition not in {"draft_guidance", "draft_escalation"}:
        return
    valid = guard is not None and not (guard.safety_violation or guard.prerequisite_dropped)
    valid = valid and (guard.package_valid if outcome.final_route == "l2_escalation" else getattr(guard, "actionable_step_count", len(guard.steps)) >= 2)
    if not valid or not delivery_matches(outcome, draft, proposals):
        raise AssertionError("Delivered disposition requires a validated matching draft and proposal")
    outcome.delivery_validated = True


def resolve_outcome(triage: Triage | None, *, flags=(), in_scope=False,
                    input_invalid=False, call1_failure=None, call2_failure=None,
                    top_score=0.0, retrieval_floor=1.0, confidence_threshold=.7, guard=None, preflight=False) -> TicketOutcome:
    route = triage.model_route if triage else None
    marked = sorted(set(flags) | set(guard.flags if guard else []))
    row, final, disposition, failure = "11", route, "draft_guidance" if route == "l1_guided" else "draft_escalation", "none"
    if input_invalid:
        row, final, disposition, failure = "1", None, None, "input_invalid"
    elif call1_failure or triage is None:
        row, final, disposition, failure = "2", "human_triage", "deferred_to_human", call1_failure or "llm_schema_invalid"
    elif triage_issues(triage):
        row, final, disposition = "triage_invariant", "human_triage", "deferred_to_human"
    elif "undocumented_system" in marked:
        row, final, disposition = "3", "l2_escalation", "draft_escalation"
    elif set(marked) & {"asset_not_found", "asset_store_mismatch"} or (in_scope and "asset_missing" in marked):
        row, final, disposition = "4", "needs_clarification", "draft_clarification"
    elif triage.pure_non_it:
        row, final, disposition = "5", "non_it", "draft_non_it_redirect"
    elif route == "needs_clarification":
        row, final, disposition = "6", route, "draft_clarification"
    elif not in_scope:
        row, disposition = "7", "triage_only_out_of_scope"
    elif route == "l1_guided" and top_score < retrieval_floor:
        row, final, disposition, failure = "8", "human_triage", "deferred_to_human", "low_retrieval_support"
    elif call2_failure:
        row, disposition, failure = "9", "deferred_to_human", call2_failure
    elif guard and (guard.safety_violation or guard.prerequisite_dropped):
        row, disposition, failure = "10", "deferred_to_human", "safety_policy_violation"
    elif guard and route == "l1_guided" and (getattr(guard, "actionable_step_count", len(guard.steps)) < 2 or guard.prerequisite_dropped or "power_sequence_unresolved" in guard.flags):
        row, disposition, failure = "10a", "deferred_to_human", "grounding_failed"
    elif guard and route == "l2_escalation" and not guard.package_valid:
        row, disposition, failure = "10b", "deferred_to_human", "grounding_failed"
    if disposition in {"draft_guidance", "draft_escalation"} and not preflight:
        if guard and (guard.safety_violation or guard.prerequisite_dropped):
            row, disposition, failure = "10", "deferred_to_human", "safety_policy_violation"
        elif guard is None or (final == "l2_escalation" and not guard.package_valid) or (final == "l1_guided" and getattr(guard, "actionable_step_count", len(guard.steps)) < 2):
            row, disposition, failure = "10b" if final == "l2_escalation" else "10a", "deferred_to_human", "grounding_failed"
    overrides = [f"precedence:{row}"] if row != "11" else []
    if row == "triage_invariant":
        overrides.extend("triage_invariant:" + reason for reason in triage_issues(triage))
    review_flags = {"category_conflict", "polarity_ambiguity", "version_mismatch_vs_cmdb",
                    "asset_type_mismatch", "kb_conflict_paper_width", "kb_conflict_ipa_concentration", "paper_sequence_repaired", "tried_step_unverified", "history_basis", "criterion_dropped", "power_sequence_repaired"}
    review = bool(overrides or set(marked) & review_flags or (triage and triage.confidence < confidence_threshold)
                  or (guard and (guard.dropped_steps or guard.collect_before_handoff)))
    extra = ["redirect_non_it"] if triage and triage.non_it_content and not triage.pure_non_it else []
    return TicketOutcome(model_route=route, final_route=final, disposition=disposition,
                         failure_reason=failure, review_status="needs_review" if review else "ready_for_approval",
                         override_reasons=overrides, flags=marked, precedence_row=row, extra_actions=extra)
