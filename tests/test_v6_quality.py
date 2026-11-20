"""Synthetic boundary cases, independent of the ten already-seen drafts."""
import pytest

from servewell.escalation_criteria import criterion_supported
from servewell.facts import verify_tried_steps
from servewell.guardrails import check_resolution
from servewell.impact import verified_impact
from servewell.intake import accept_json, accept_text
from servewell.kb import load_chunks
from servewell.outcome import resolve_outcome
from servewell.power_sequence import repair_power
from servewell.printer_policy import PrinterPolicy
from servewell.prompts import Resolution, Step, Triage, TriedStep


@pytest.mark.parametrize("quote,description", [
    ("Orders are delayed.", "We suspect orders are delayed."),
    ("Orders are delayed.", "Orders are delayed, according to the analyst."),
    ("orders are delayed", "We suspect the printer is broken and orders are delayed."),
    ("customers are waiting", "All shops report customers are waiting."),
    ("Orders are not delayed.", "Orders are not delayed."),
    ("We already restarted the printer.", "We already restarted the printer."),
    ("Customers are leaving.", "Printer is offline."),
])
def test_impact_veto_or_non_substring(quote, description):
    assert verified_impact(quote, description) is None


def test_impact_exact_whitespace_and_empty():
    assert verified_impact("Orders  are delayed.", "Printer offline. Orders are   delayed.") == 'Requester states: "Orders are delayed."'
    assert verified_impact("", "Orders are delayed.") is None


def test_history_advice_and_completed_status_are_derived_not_trusted():
    t = accept_json({"description": "Printer offline", "date_opened": "2026-01-01T10:00:00+05:30",
        "ticket_history": [{"timestamp": "2026-01-01T11:00:00+05:30", "note": "Initial troubleshooting advised: restart POS terminal."},
                           {"timestamp": "2026-01-01T12:00:00+05:30", "note": "We advised a restart; staff confirmed they restarted POS terminal."}]}, task="snapshot")
    steps, rejected = verify_tried_steps(t, [TriedStep(text="restart POS terminal", source_kind="ticket_history", history_index=0),
        TriedStep(text="restarted POS terminal", source_kind="ticket_history", history_index=1, status="advised")])
    assert not rejected and [s.status for s in steps] == ["advised", "done"]


def test_power_uses_full_kb_and_cannot_count_repairs_as_guidance():
    chunks = load_chunks()
    policy = PrinterPolicy(chunks)
    offline = next(c for c in chunks if "Verify the printer is powered on" in c.body and c.doc_id == "runbooks/printer-offline.md")
    t=accept_text("Printer offline", asset_id="PRN-0007-P1")
    r=Resolution(steps=[Step(text="Verify the printer is powered on", citations=[offline.chunk_id])])
    g=check_resolution(r, route="l1_guided", ticket=t, asset=None, sla={}, context=[offline], policy=policy)
    assert "power_sequence_repaired" in g.flags and len(g.steps)==2
    from types import SimpleNamespace
    assert repair_power("Power off",r.steps,[],SimpleNamespace(entries=[])) == ([],False,True)
    tr=Triage(inferred_category="Printers", printer_issue=True, model_route="l1_guided", confidence=.9, rationale="offline")
    assert resolve_outcome(tr, in_scope=True, top_score=10, guard=g).failure_reason == "grounding_failed"
    g=check_resolution(r, route="l1_guided", ticket=t, asset=None, sla={}, context=chunks, policy=policy)
    assert g.actionable_step_count==1 and len(g.steps)==2
    assert resolve_outcome(tr, in_scope=True, top_score=10, guard=g).disposition=="deferred_to_human"


@pytest.mark.parametrize("criterion", ["Persists after driver reinstall", "Garbled output after print density adjustment", "Test print remains completely blank after all Resolution steps", "Issue persists after completing all L1 Resolution steps"])
def test_unmet_criterion_conditions_fail(criterion):
    t=accept_text("Garbled receipts. We power cycled the printer.")
    assert not criterion_supported(criterion,t,[TriedStep(text="power cycled the printer")])


def test_completed_action_supports_criterion_but_advice_does_not():
    t=accept_text("Printer has a warning. We completed driver reinstall.")
    assert criterion_supported("Warning after driver reinstall",t,[TriedStep(text="completed driver reinstall")])
    assert not criterion_supported("Warning after driver reinstall",t,[TriedStep(text="completed driver reinstall",status="advised")])


def test_no_criterion_requires_explicit_request_and_contextual_sop():
    from servewell.escalation_criteria import filter_criteria
    chunks={c.chunk_id:c for c in load_chunks()}
    t=accept_text("Garbled receipts. Immediate escalation and on-site support are required.")
    kept,_dropped=filter_criteria([], t, [], chunks)
    assert len(kept)==1 and kept[0].text=="Customer requests escalation"
    assert not filter_criteria([],t,[],{})[0]
    assert not filter_criteria([],accept_text("Garbled receipts. Immediate attention needed."),[],chunks)[0]
