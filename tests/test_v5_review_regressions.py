"""Seen-case regressions: saved v5 outputs through new deterministic guards, never model evidence."""
import json
from pathlib import Path

import pytest

from servewell.config import DATASET
from servewell.guardrails import check_resolution
from servewell.intake import IncomingTicket
from servewell.kb import load_chunks
from servewell.outcome import resolve_outcome
from servewell.printer_policy import PrinterPolicy
from servewell.prompts import Resolution, Triage

FIXTURES = Path(__file__).parent / "fixtures/v5_review"


def replay(path):
    saved = json.loads(path.read_text(encoding="utf-8"))
    return replay_saved(saved)


def replay_saved(saved):
    ticket = IncomingTicket.model_validate(saved["projection"])
    all_chunks = load_chunks(DATASET)
    ids = saved["retrieval"]["context_chunk_ids"]
    context = [c for c in all_chunks if c.chunk_id in ids]
    # Saved raw_resolution uses local labels, resolved after the old trace snapshot.
    from dataclasses import asdict

    from servewell.citations import labels_for, resolve_citations
    resolution = Resolution.model_validate(saved["raw_resolution"])
    labels = labels_for([asdict(c) for cid in ids for c in context if c.chunk_id == cid])
    resolution, _ = resolve_citations(resolution, labels, "resolution")
    triage = Triage.model_validate(saved["triage"])
    guard = check_resolution(resolution, route=triage.model_route, ticket=ticket,
        asset=saved["enrichment"]["asset"], sla=saved["sla"], context=context,
        policy=PrinterPolicy(all_chunks), steps_already_tried=triage.steps_already_tried, triage=triage, task=saved.get("task", "snapshot" if "ticket_history" in saved["projection"] else "fresh"))
    outcome = resolve_outcome(triage, in_scope=True, top_score=100, guard=guard)
    return saved, ticket, context, guard, outcome


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.json")), ids=lambda p:p.stem)
def test_reviewed_drafts(path):
    saved, ticket, context, g, outcome = replay(path)
    expected = "draft_escalation" if saved["triage"]["model_route"] == "l2_escalation" else "draft_guidance"
    if path.stem in {"fresh-INC-00070"}:
        # 00070's factory reset gates the same-chunk StarMC close/reopen, so no requester action remains.
        assert outcome.disposition == "deferred_to_human"
        assert g.actionable_step_count == 0
        assert "reopen it" not in g.requester_text
    else:
        assert outcome.disposition == expected, (path.name, outcome, g.package_errors, g.flags)
    if saved["triage"]["model_route"] == "l1_guided":
        assert "#" not in g.requester_text and "[C" not in g.requester_text
        assert g.requester_text.endswith("and do not try further fixes.")
        assert "Pending human approval" in g.work_note
        # Reapplying to the final sequence must need no further repairs.
        from servewell.power_sequence import repair_power
        _, repaired, unresolved = repair_power(g.before_you_start, g.steps, context, PrinterPolicy(load_chunks(DATASET)))
        assert not repaired and not unresolved
        assert not any("restore factory" in s.text.lower() for s in g.steps)
    else:
        assert "L1 agent only" not in g.work_note
        assert g.dropped_criteria
        assert not any("after driver reinstall" in c["text"].lower() or "completely blank" in c["text"].lower() for c in g.escalation["escalation_criteria"])
    if ticket.ticket_id == "INC-00064":
        assert "Support previously suggested (not yet confirmed done)" in g.requester_text
        assert "no verified attempts recorded" in g.requester_text
    if ticket.ticket_id == "INC-00316":
        assert outcome.disposition == "draft_guidance"
        assert any("Verify the printer paper" in s.text and "Do not force" in s.text for s in g.steps)
    if ticket.ticket_id in {"INC-00248", "INC-00070"}:
        assert "Advised cleaning" not in g.work_note
        from servewell.printer_policy import WIDTH
        assert not WIDTH.search("\n".join(line for line in g.work_note.splitlines() if not line.startswith("Documentation conflict:")))


def test_supported_firmware_history_fact_not_invented_at_fresh_intake():
    _, ticket, context, guard, _ = replay(FIXTURES / "snapshot-INC-00206.json")
    assert guard.supported_history_facts == [{"text": "Device firmware version v1.12 confirmed current and up-to-date.",
        "source_kind": "ticket_history", "history_index": 1}]
    assert "v1.12 confirmed" in guard.work_note
    from servewell.prompts import Resolution
    from servewell.tools import Tools
    empty = check_resolution(Resolution(), route="l2_escalation", ticket=ticket.model_copy(update={"ticket_history": []}),
        asset=None, sla=Tools().sla(ticket), context=context, policy=PrinterPolicy(load_chunks(DATASET)))
    assert not empty.supported_history_facts and "firmware" not in empty.work_note
