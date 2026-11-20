import pytest

from servewell.data import load_tickets
from servewell.intake import (
    accept_json,
    accept_text,
    project_ticket,
    scope_after_triage,
)


def test_unseen_text_and_missing_metadata():
    ticket = accept_text("Receipt printer stopped", store_id="SW-0007", asset_id="PRN-0007-P1")
    assert ticket.ticket_id.startswith("NEW-") and not ticket.ticket_id.startswith("INC-")
    assert ticket.priority == ticket.category == "unknown"
    assert ticket.date_opened.utcoffset().total_seconds() == 19800
    assert "opened_inferred" in ticket.flags
    assert accept_text("a").ticket_id != accept_text("b").ticket_id
    with pytest.raises(ValueError, match="non-empty"):
        accept_text("  ")


def test_projection_and_untrusted_internal_fields():
    original = load_tickets()["INC-00145"]
    for task in ("fresh", "snapshot"):
        ticket = project_ticket(original, task)
        output = ticket.prompt_data(task)
        assert "status" not in output and "resolution_notes" not in output
        assert ticket.observation_time >= original.date_opened
        if task == "fresh":
            assert "ticket_history" not in output and "escalation_flag" not in output
    ticket = accept_json({"description": "x", "status": "Closed", "made_up": "ignore",
                          "observation_time": "2099-01-01T00:00:00+05:30"})
    assert "made_up" in ticket.ignored_fields
    assert ticket.observation_time == ticket.date_opened
    with pytest.raises(ValueError, match="timezone"):
        accept_json({"subject": "x", "date_opened": "2026-01-01T00:00:00"})


def test_scope_and_missing_asset():
    ticket = accept_text("Printer offline", category="POS", subcategory="Network")
    result = scope_after_triage(ticket, inferred_category="Printers", printer_issue=True)
    assert result["in_pilot_scope"] and "category_conflict" in result["flags"]
    assert result["clarification_questions"] and result["proposed_work_note"]
    assert not scope_after_triage(ticket, inferred_category="General", printer_issue=False)["in_pilot_scope"]
