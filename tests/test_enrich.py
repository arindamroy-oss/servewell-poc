import ast

from servewell.config import ROOT
from servewell.data import dataset_hashes, load_tickets
from servewell.enrich import enrich
from servewell.history import History
from servewell.intake import accept_text, project_ticket
from servewell.tools import Tools


def test_known_edges_and_unseen_asset_store_metadata():
    tickets = load_tickets()
    before = dataset_hashes()
    tools, history = Tools(), History(tickets)
    assert "asset_not_found" in enrich(project_ticket(tickets["INC-00180"]), tools, history).flags
    assert "undocumented_system" in enrich(project_ticket(tickets["INC-00089"]), tools, history).flags
    unseen = accept_text("New receipt printer failure", asset_id="PRN-0007-P1", category="Printers")
    result = enrich(unseen, tools, history)
    assert result.ticket.store_id == "SW-0007" and "store_from_asset" in result.flags
    assert unseen.store_id is None  # Input is not mutated.
    conflicting = accept_text("Printer stopped", asset_id="PRN-0007-P1", store_id="SW-0008",
                              category="POS", system_version="KitchenBridge v2.3")
    flags = enrich(conflicting, tools, history).flags
    assert {"asset_store_mismatch", "asset_type_mismatch", "version_mismatch_vs_cmdb", "undocumented_system"} <= set(flags)
    missing = enrich(accept_text("It broke"), tools, history)
    assert "asset_missing" in missing.flags and missing.asset is None
    assert before == dataset_hashes()


def test_runtime_modules_do_not_import_labels_or_evaluation():
    for path in (ROOT / "src/servewell").glob("*.py"):
        if path.name == "cli.py":  # CLI dispatch is the evaluation entrypoint.
            continue
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert "evaluation" not in (node.module or ""), path
            if isinstance(node, ast.Import):
                assert all("evaluation" not in alias.name for alias in node.names), path
        assert "train_labels" not in source, path
