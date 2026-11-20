from datetime import datetime, timedelta

from servewell.intake import accept_text
from servewell.tools import Tools


def test_lookups_and_versions():
    tools = Tools()
    assert tools.asset("POS-9177-T1") is None
    assert tools.version("KitchenBridge v2.3") is None
    assert tools.version("EpsonTM-T88VI v1.12")["version"] == "v1.12"
    assert tools.store("SW-0007")["store_id"] == "SW-0007"
    copied = tools.asset("PRN-0007-P1")
    copied["store_id"] = "changed"
    assert tools.asset("PRN-0007-P1")["store_id"] == "SW-0007"


def test_sla_source_due_times_unknown_priority_and_inference():
    tools = Tools()
    ticket = accept_text("Printer offline", date_opened="2026-11-12T10:00:00+05:30",
                         priority="P2", category="Printers")
    result = tools.sla(ticket)
    assert result["available"]
    assert "intake wall-clock" in result["source"]
    assert "separate clock" in result["l2_clock_source"]
    assert datetime.fromisoformat(result["first_response_due"]) == ticket.date_opened + timedelta(
        minutes=result["minutes"]["first_response_minutes"])
    ticket.priority = "unknown"
    assert not tools.sla(ticket)["available"]
    ticket.priority, ticket.category = "P3", "unknown"
    result = tools.sla(ticket, inferred_category="General")
    assert result["available"] and result["category_label"] == "SLA category inferred"
    ticket.category = "Wi-Fi / Network"
    assert tools.sla(ticket)["available"]
