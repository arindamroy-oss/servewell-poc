"""Direct unseen-ticket path across the dispatched offline modules."""
from servewell.data import load_tickets
from servewell.enrich import enrich
from servewell.history import History
from servewell.intake import accept_text, scope_after_triage
from servewell.kb import load_chunks
from servewell.retrieval import Retriever, build_query
from servewell.tools import Tools


def test_unseen_offline_path_and_failure_precursors():
    tools, history = Tools(), History(load_tickets())
    incoming = accept_text("My receipt printer is offline after checking the USB cable.",
                           asset_id="PRN-0007-P1", priority="P2")
    enriched = enrich(incoming, tools, history)
    retriever = Retriever(load_chunks())
    hits = retriever.rank(build_query(enriched.ticket))
    context = retriever.assemble(hits)
    assert context.chunks and context.estimated_tokens <= 6000
    scope = scope_after_triage(enriched.ticket, inferred_category="Printers", printer_issue=True,
                               asset_type=enriched.asset["asset_type"])
    assert scope["in_pilot_scope"] and not scope["clarification_questions"]
    sla = tools.sla(enriched.ticket, inferred_category="Printers")
    assert sla["available"] and sla["category_label"] == "SLA category inferred"
    assert "store_from_asset" in enriched.flags
    broken = enrich(accept_text("Printer broken", asset_id="PRN-DOES-NOT-EXIST",
                                system_version="KitchenBridge v2.3"), tools, history)
    assert {"asset_not_found", "undocumented_system"} <= set(broken.flags)
    # Phase 2 owns final override precedence; this test claims only the offline evidence flags.
    assert not scope_after_triage(broken.ticket, inferred_category="Printers", printer_issue=True,
                                 undocumented_system=True)["in_pilot_scope"]
