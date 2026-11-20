"""Undocumented-system L2 handoff: carry forward only source-verified facts (fake backend, offline)."""
import json

import pytest
from test_agent import runtime

from servewell.agent import Runtime
from servewell.config import DATASET
from servewell.fake_backend import FakeBackend
from servewell.impact import verified_impact
from servewell.intake import accept_json

FIELDS = ("executive_summary", "asset_id", "error_codes", "steps_already_tried", "store_impact", "priority",
          "sla_due_times", "escalation_criteria")
BASE = json.loads((DATASET / "tickets/train/INC-00089.json").read_text())
KEEP = {k: BASE[k] for k in ("store_id", "asset_id", "system_version", "priority", "category", "subcategory", "date_opened")}


def handoff(settings, payload, claimed=(), monkeypatch=None):
    # Tests emulate a model proposal explicitly; the production fake defaults to an empty quote.
    import re
    original = FakeBackend.generate
    def proposal():
        description = payload.get("description", "")
        for quote in ("This is affecting kitchen operations.", "Orders are delayed at the pass."):
            if quote in description:
                return quote
        if payload.get("ticket_id") in {"INC-00014", "INC-00298"}:
            return next((s for s in re.split(r"(?<=[.!?])\s+", description) if verified_impact(s, description)), "")
        return ""

    def generate(self, stage, evidence, schema):
        data = original(self, stage, evidence, schema)
        if stage == "triage":
            data["steps_already_tried"] = list(claimed)
            data["stated_impact_quote"] = proposal()
        return data
    from unittest.mock import patch
    patcher = patch.object(FakeBackend, "generate", generate)
    patcher.start()
    try:
        with runtime(settings) as llm:
            result = Runtime(llm, settings=settings, run_id="handoff").run_ticket(payload)
            assert len(llm.reserved) == 1  # fixed template: no resolution call
    finally:
        patcher.stop()
    assert result["outcome"]["final_route"] == "l2_escalation" and result["outcome"]["disposition"] == "draft_escalation"
    assert result["guard"]["package_valid"] and "undocumented_system" in result["outcome"]["flags"]
    assert [(a["kind"], a["status"]) for a in result["proposed_actions"]] == [("assign_l2", "pending")]
    package = result["draft"]["escalation_package"]
    missing = {name for name in FIELDS if package[name] == "unknown"}
    if package["sla_due_times"]["status"] == "unknown":
        missing.add("sla_due_times")
    assert package["collect_before_handoff"] == [f"collect before handoff: {name}" for name in FIELDS if name in missing]
    return result, package


def test_inc_00089_carries_requester_impact_but_not_symptom_or_diagnosis(settings):
    result, package = handoff(settings, BASE)
    assert package["store_impact"] == 'Requester states: "This is affecting kitchen operations."'
    assert not any(word in package["store_impact"].lower() for word in ("syncing", "garbled", "misaligned", "pos"))
    assert package["steps_already_tried"] == "unknown" and package["error_codes"] == "unknown"
    assert "collect before handoff: store_impact" not in package["collect_before_handoff"]
    assert result["outcome"]["review_status"] == "needs_review"


def test_verified_attempt_is_carried_and_unverified_claim_is_rejected(settings, monkeypatch):
    payload = dict(KEEP, subject="KitchenBridge v2.3 kitchen tickets misaligned",
                   description="KitchenBridge v2.3 kitchen printer prints order tickets with quantities cut off. "
                               "We already restarted the kitchen printer and it still happens. Orders are delayed at the pass.")
    claimed = [{"text": "restarted the kitchen printer", "source_kind": "ticket.description"},
               {"text": "updated the KitchenBridge firmware", "source_kind": "ticket.description"}]
    result, package = handoff(settings, payload, claimed, monkeypatch)
    assert package["steps_already_tried"] == [{"text": "restarted the kitchen printer", "source_kind": "ticket.description",
                                               "history_index": None, "status": "done"}]
    assert package["store_impact"] == 'Requester states: "Orders are delayed at the pass."'
    assert "tried_step_unverified" in result["outcome"]["flags"]
    assert package["collect_before_handoff"] == ["collect before handoff: error_codes"]


def test_missing_impact_and_attempts_stay_unknown_and_are_collected(settings):
    payload = dict(KEEP, subject="KitchenBridge v2.3 kitchen tickets misaligned",
                   description="KitchenBridge v2.3 kitchen printer prints order tickets with quantities misaligned.")
    _, package = handoff(settings, payload)
    assert package["store_impact"] == "unknown" and package["steps_already_tried"] == "unknown"
    assert {"collect before handoff: store_impact", "collect before handoff: steps_already_tried"} <= set(package["collect_before_handoff"])


@pytest.mark.parametrize("description,expected", [
    ("Printer prints blank receipts.", None),
    ("Receipts are blank. This is affecting checkout operations!", 'Requester states: "This is affecting checkout operations!"'),
    # R07-01 counterexamples: technical status, a guess, an attempt, analyst/wider claims and negation are never impact.
    ("Kitchen printer prints blank receipts. The print queue is stuck.", None),
    ("Kitchen printer prints blank receipts. We suspect a driver fault affecting the print queue.", None),
    ("Analyst notes: this is affecting all stores; the requester says only this printer is down.", None),
    ("Terminal drops connection. Not affecting orders immediately.", None),
    ("The issue began approximately 2 hours ago during the lunch rush.", None),
    ("Guest Wi-Fi shows SSID 'ServeWell-Business' dropping.", None),
    # Explicit consequences without generic cue words are kept, clause by clause.
    ("Kitchen printer prints blank receipts. Card payments are blocked and customers are leaving.",
     'Requester states: "Card payments are blocked and customers are leaving."'),
    ("Unable to close shift.", 'Requester states: "Unable to close shift."'),
    ("Terminal is freezing. Staff can't keep up with customers. Restart helps temporarily.",
     "Requester states: \"Staff can't keep up with customers.\""),
    ("We already cleared the print queue and reinstalled the printer driver. Orders are delayed at the pass.",
     'Requester states: "Orders are delayed at the pass."'),
    ("The kiosk shows calibration drift affecting customer interactions.",
     'Requester states: "affecting customer interactions."'),
    # R07 recheck: another source, a guess or a wider scope anywhere in the sentence disqualifies every clause of it.
    ("Analyst says all stores are affected, and customers cannot make card payments.", None),
    ("We suspect the printer is broken and orders are delayed.", None),
    ("The device is showing an error, preventing normal operation.", None),
    ("No customers are waiting.", None),
    # R07 recheck 2: doubt, plans/tests, wider-scope reports and third-party estimates are not requester assertions.
    ("We doubt that orders are delayed.", None),
    ("We plan to delay orders to test the system.", None),
    ("All shops report customers are waiting.", None),
    ("We tested by delaying orders and making customers wait.", None),
    ("Store manager estimates loss of approximately 15-20 orders per hour.", None),
    ("Orders are not delayed.", None),
    ("Cashiers cannot take card payments.", 'Requester states: "Cashiers cannot take card payments."'),
    ("The kitchen cannot process the incoming online orders.",
     'Requester states: "The kitchen cannot process the incoming online orders."'),
    ("This is impacting peak dinner service (18:00–20:00 IST).",
     'Requester states: "This is impacting peak dinner service (18:00–20:00 IST)."'),
    ("Customer is waiting and kitchen has no visibility of the order.", 'Requester states: "Customer is waiting"'),
])
def test_stated_impact_quotes_only_requester_impact_sentences(description, expected):
    if expected:
        quote = expected.removeprefix('Requester states: "').removesuffix('"')
        assert verified_impact(quote, description) == expected
    else:
        assert verified_impact("", description) is None
        # Attribution/guess/attempt/negation veto is tested with actual proposed spans below.


def test_stated_impact_ignores_analyst_history():
    ticket = accept_json({"description": "Kitchen printer misaligned.", "date_opened": "2026-03-09T11:21:00+05:30",
                          "ticket_history": [{"timestamp": "2026-03-09T11:30:00+05:30",
                                              "note": "Analyst: affecting all stores"}]}, task="snapshot")
    assert verified_impact("Analyst: affecting all stores", ticket.description) is None


def test_attempt_plus_impact_description_stays_a_specialist_draft(settings):
    payload = dict(KEEP, subject="KitchenBridge v2.3 kitchen printer",
                   description="Kitchen printer prints blank receipts. We already cleared the print queue and reinstalled "
                               "the printer driver. Orders are delayed at the pass.")
    _, package = handoff(settings, payload)  # R07-01: this previously deferred on audience_rule:store_impact
    assert package["store_impact"] == 'Requester states: "Orders are delayed at the pass."'


def test_template_drops_a_quote_that_fails_package_checks_instead_of_deferring(settings, monkeypatch):
    import servewell.agent as agent
    monkeypatch.setattr(agent, "verified_impact", lambda quote, description: 'Requester states: "reinstall the printer driver"')
    _, package = handoff(settings, BASE)
    assert package["store_impact"] == "unknown"
    assert "collect before handoff: store_impact" in package["collect_before_handoff"]


@pytest.mark.parametrize("ticket_id", ["INC-00014", "INC-00089", "INC-00298"])
def test_every_shipped_undocumented_system_ticket_delivers_the_specialist_draft(settings, ticket_id):
    payload = json.loads((DATASET / f"tickets/train/{ticket_id}.json").read_text())
    _, package = handoff(settings, payload)
    assert package["store_impact"].startswith('Requester states: "')
