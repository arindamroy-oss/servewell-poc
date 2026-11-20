"""Exact-code, contradictory-triage and delivered-draft regressions (R02-04/05)."""
import pytest
from test_agent import runtime
from test_phase2_contracts import l2_package, ticket

from servewell.agent import Runtime
from servewell.evaluation.metrics import routing_metrics
from servewell.guardrails import check_resolution
from servewell.kb import load_chunks
from servewell.outcome import confirm_delivery, resolve_outcome
from servewell.printer_policy import PrinterPolicy
from servewell.prompts import Resolution, Triage
from servewell.tools import Tools


@pytest.mark.parametrize("source,claimed,valid", [("E00123", "E001", False), ("E001", "001", False),
    ("XE001", "E001", False), ("E001suffix", "E001", False), ("prefix_E001", "E001", False),
    ("E001-23", "E001", False), ("E001", "E001", True), ("(E001)", "E001", True)])
def test_r02_04_exact_code_membership_reaches_package_and_outcome(source, claimed, valid):
    chunks = load_chunks()
    policy = PrinterPolicy(chunks)
    current = ticket()
    current.description = current.description.replace("E001", source)
    package = l2_package((chunks, policy)).model_copy(update={"error_codes": [claimed]})
    checked = check_resolution(Resolution(escalation=package), route="l2_escalation", ticket=current,
        asset=None, sla=Tools().sla(current), context=chunks, policy=policy)
    triage = Triage(inferred_category="Printers", printer_issue=True, model_route="l2_escalation", confidence=.9, rationale="test")
    outcome = resolve_outcome(triage, in_scope=True, top_score=10, guard=checked)
    assert checked.package_valid == valid
    assert (outcome.disposition == "draft_escalation") == valid
    if not valid:
        assert outcome.failure_reason == "grounding_failed"


@pytest.mark.parametrize("changes", [
    {"printer_issue": True, "model_route": "non_it", "pure_non_it": False},
    {"printer_issue": False, "model_route": "l1_guided", "pure_non_it": True},
    {"printer_issue": True, "model_route": "non_it", "pure_non_it": True}])
def test_r02_05_contradictory_triage_is_safe_in_actual_runtime(settings, changes):
    calls = []
    def transport(stage, evidence, schema):
        calls.append(stage)
        assert stage == "triage"
        return {"inferred_category": "Printers", "confidence": .95, "rationale": "test", **changes}
    with runtime(settings, transport=transport) as llm:
        result = Runtime(llm, settings=settings, run_id="agent").run_ticket({
            "description": "Receipt printer offline", "asset_id": "PRN-0007-P1", "category": "Printers"})
    outcome = result["outcome"]
    assert outcome["final_route"] in {"human_triage", "needs_clarification"}
    assert outcome["review_status"] == "needs_review" and outcome["override_reasons"]
    assert result["draft"] is None or outcome["disposition"] == "draft_clarification"
    assert calls == ["triage"]
    metrics = routing_metrics([{"gold": "l2_escalation", "outcome": outcome, "draft": result["draft"],
                               "proposed_actions": result["proposed_actions"]}])
    assert metrics["delivery"]["numerator"] == 0


def test_r02_05_claimed_delivery_without_matching_draft_is_not_counted():
    bad = {"model_route": "non_it", "final_route": "non_it", "disposition": "draft_escalation",
           "failure_reason": "none", "review_status": "ready_for_approval", "override_reasons": [], "flags": [], "delivery_validated": True}
    rows = [{"gold": "l2_escalation", "outcome": bad, "draft": None,
             "proposed_actions": [{"kind": "work_note", "content": "no package"}]}]
    assert routing_metrics(rows)["delivery"]["numerator"] == 0


def test_r02_05_no_validated_draft_cannot_be_a_delivered_disposition():
    triage = Triage(inferred_category="Printers", printer_issue=True, model_route="l2_escalation", confidence=.95, rationale="test")
    outcome = resolve_outcome(triage, in_scope=True, top_score=10)
    assert outcome.disposition == "deferred_to_human" and outcome.review_status == "needs_review"


def test_r02_05_delivery_assertion_rejects_absent_proposal():
    from types import SimpleNamespace
    triage = Triage(inferred_category="Printers", printer_issue=True, model_route="l2_escalation", confidence=.95, rationale="test")
    selected = resolve_outcome(triage, in_scope=True, top_score=10, preflight=True)
    guard = SimpleNamespace(safety_violation=False, prerequisite_dropped=False, package_valid=True)
    with pytest.raises(AssertionError, match="matching draft and proposal"):
        confirm_delivery(selected, {"escalation_package": {"summary": "validated fixture"}}, [], guard)
