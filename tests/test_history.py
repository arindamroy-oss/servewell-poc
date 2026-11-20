from datetime import timedelta

from servewell.data import load_tickets
from servewell.history import History
from servewell.intake import project_ticket


def test_time_visibility_self_and_references():
    tickets = load_tickets()
    history = History(tickets)
    early = project_ticket(tickets["INC-00145"])
    late = project_ticket(tickets["INC-00278"])
    assert history.lookup(late.ticket_id, early)["status"] == "not_visible"
    assert history.lookup(early.ticket_id, late)["status"] == "visible"
    assert history.lookup(early.ticket_id, early)["status"] == "not_visible"
    assert history.lookup("INC-99999", early)["status"] == "not_found"
    assert early.ticket_id not in [t["ticket_id"] for t in history.related(early)]
    assert len(history.related(late)) <= 5
    late.related_tickets = [early.ticket_id, "INC-99999", late.ticket_id]
    assert len(history.referenced(late)) == 2
    for item in history.related(late):
        assert not {"status", "resolution_notes"} & item.keys()
        assert len(item["description"]) <= 300


def test_strict_boundary_and_future_history_removed():
    tickets = load_tickets()
    early = tickets["INC-00145"]
    current = project_ticket(tickets["INC-00278"], "fresh")
    current.observation_time = early.date_opened
    history = History(tickets)
    assert history.lookup(early.ticket_id, current)["status"] == "not_visible"
    current.observation_time = early.date_opened + timedelta(seconds=1)
    item = history.lookup(early.ticket_id, current)["ticket"]
    assert item["ticket_history"] == []
