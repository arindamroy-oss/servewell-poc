"""Offline reproductions of smoke-05 negation and tried-step source evidence."""
from datetime import timedelta

import pytest
from test_agent import runtime
from test_phase2_contracts import l2_package, ticket
from test_r02_requester_safety import evidence as evidence
from test_r02_requester_safety import safe_steps, triage

from servewell.agent import Runtime
from servewell.data import HistoryEntry
from servewell.guardrails import check_resolution
from servewell.intake import accept_text
from servewell.kb import load_chunks
from servewell.outcome import resolve_outcome
from servewell.printer_policy import unsafe
from servewell.prompts import Resolution, Step, TriedStep
from servewell.requester import render_reply
from servewell.retrieval import Context
from servewell.tools import Tools

LIVE_DESCRIPTION = "Front counter receipt printer stopped printing after lunch rush. Green light is on but receipts come out blank. We already turned it off and on once."
LIVE_STEP = "Inspect the thermal head area for any debris or torn paper fragments. Use a soft, dry cloth if necessary. Do not touch the thermal head with your skin or use sharp objects."


@pytest.mark.parametrize("text,violation", [(LIVE_STEP, False),
    ("Never use water or sharp tools on the head", False),
    ("Do not touch the head nor use sharp objects", False),
    ("Don't pull forcefully; use scissors to cut the jam", True),
    ("Use metal tools near the print head, no need to wait", True),
    ("Do not unplug the printer and use metal tools near the print head", True),
    ("Do not touch the head, use sharp objects", True),
    ("Do not touch the head. Use sharp objects", True),
    ("Use sharp tools on the head", True)])
def test_coordinated_negation_and_r02_controls(evidence, text, violation):
    chunks, policy, offline, jam, *_ = evidence
    cites = [c.chunk_id for c in chunks if c.chunk_id in {
        "runbooks/printer-wrong-output.md#33320ed81a1a-1", "faq/printers-faq.md#6b3fb47d050a-1"}]
    current = ticket()
    checked = check_resolution(Resolution(steps=[*safe_steps(offline), Step(text=text, citations=cites or [jam.chunk_id])]),
        route="l1_guided", ticket=current, asset=Tools().asset(current.asset_id), sla=Tools().sla(current), context=chunks, policy=policy)
    outcome = resolve_outcome(triage(), in_scope=True, top_score=10, guard=checked)
    assert unsafe(text) == violation and checked.safety_violation == violation
    assert (outcome.failure_reason == "safety_policy_violation") == violation
    if text == LIVE_STEP:
        assert any(step.text == text for step in checked.steps)
        assert outcome.disposition == "draft_guidance"


def test_source_schema_is_constrained():
    schema = TriedStep.model_json_schema()
    assert "source" not in schema["properties"]
    variants = schema["properties"]["source_kind"]["anyOf"]
    assert next(item["enum"] for item in variants if "enum" in item) == ["ticket.description", "ticket.subject", "ticket_history"]
    assert "history_index" in schema["properties"]


def test_live_triage_fallback_is_recorded_in_runtime(settings, monkeypatch, evidence):
    offline = evidence[2]
    tried = {"text": "We already turned it off and on once.", "source": LIVE_DESCRIPTION}
    def transport(stage, payload, schema):
        if stage == "triage":
            return {**triage().model_dump(), "steps_already_tried": [tried]}
        return {"steps": [step.model_dump() for step in safe_steps(offline)]}
    with runtime(settings, transport=transport) as llm:
        app = Runtime(llm, settings=settings, run_id="agent")
        monkeypatch.setattr(app.retriever, "assemble", lambda *a, **kw: Context([offline] + [c for c in load_chunks() if c.doc_id == "runbooks/printer-offline.md" and "Power on the printer" in c.body], [], [], 100))
        result = app.run_ticket({"description": LIVE_DESCRIPTION, "asset_id": "PRN-0007-P1", "category": "Printers"})
    assert tried["text"] in result["draft"]["requester_reply"]
    matched = result["triage"]["steps_already_tried"][0]
    assert matched["source_kind"] == "ticket.description" and matched["history_index"] is None
    assert result["tried_step_verification"]["verified"][0] == matched


def test_subject_history_and_unmatched_tried_text():
    import servewell.facts as facts
    current = accept_text("We already turned it off and on once.", subject="Restart attempted", date_opened="2026-11-12T10:00:00+05:30")
    current.ticket_history = [HistoryEntry(timestamp=current.observation_time-timedelta(minutes=1), note="USB reseated."),
                              HistoryEntry(timestamp=current.observation_time+timedelta(minutes=1), note="Firmware replaced.")]
    steps = [TriedStep(text="Restart attempted", source="INC-WRONG"),
             TriedStep(text="usb reseated", source="wrong"),
             TriedStep(text="Firmware replaced.", source="ticket_history[1]"),
             TriedStep(text="Reinstalled the operating system", source="ticket.description")]
    verified, rejected = facts.verify_tried_steps(current, steps)
    assert [(step.source_kind, step.history_index) for step in verified] == [("ticket.subject", None), ("ticket_history", 0)]
    assert len(rejected) == 2
    reply = render_reply(current, None, "Before you start", [], tried=steps)
    assert "Restart attempted" in reply and "usb reseated" in reply
    assert "Firmware replaced" not in reply and "Reinstalled the operating system" not in reply


@pytest.mark.parametrize("invented", [False, True])
def test_package_uses_same_source_fallback_and_rejects_invention(evidence, invented):
    chunks, policy, *_ = evidence
    current = ticket()
    current.description += " We already turned it off and on once."
    text = "Power cycle (off for 10 seconds, then on)" if invented else "we already turned it off and on once"
    package = l2_package((chunks, policy)).model_copy(update={"steps_already_tried": [TriedStep(text=text, source=current.ticket_id)]})
    checked = check_resolution(Resolution(escalation=package), route="l2_escalation", ticket=current,
        asset=None, sla=Tools().sla(current), context=chunks, policy=policy)
    assert checked.package_valid != invented
    if invented:
        assert "untraceable tried step" in checked.package_errors
    else:
        matched = checked.escalation["steps_already_tried"][0]
        assert matched["source_kind"] == "ticket.description" and matched["history_index"] is None
