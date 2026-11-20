"""Read-only structured lookups, loaded once per run; explicit SLA sources."""
import re
from datetime import timedelta
from pathlib import Path

from .config import DATASET
from .data import load_table
from .intake import CATEGORIES, IncomingTicket

SLA_SOURCE = "data/sla_matrix.csv (intake wall-clock minutes from date_opened)"
L2_SOURCE = "sop/escalation-procedure.md / L2 Response SLAs (separate clock from escalation completion; business-hour arithmetic not computed)"


def normalized_version(value: str) -> str:
    return re.sub(r"[^a-z0-9.]", "", value.casefold())


class Tools:
    def __init__(self, dataset: Path = DATASET):
        self.stores = {r["store_id"]: r for r in load_table("stores", dataset)}
        self.assets = {r["asset_id"]: r for r in load_table("assets", dataset)}
        self.slas = {(r["priority"], r["category"]): r for r in load_table("sla", dataset)}
        self.versions = load_table("versions", dataset)

    def store(self, store_id: str | None) -> dict | None:
        row = self.stores.get(store_id)
        return dict(row) if row else None

    def asset(self, asset_id: str | None) -> dict | None:
        row = self.assets.get(asset_id)
        return dict(row) if row else None

    def version(self, value: str | None) -> dict | None:
        if not value:
            return None
        target = normalized_version(value)
        row = next((r for r in self.versions
                    if normalized_version(r["system"] + " " + r["version"]) == target), None)
        return dict(row) if row else None

    def sla(self, ticket: IncomingTicket, *, inferred_category: str | None = None,
            category_conflict: bool = False) -> dict:
        """Call after triage; priority is never inferred, and L2 clocks remain text only."""
        base = {"source": SLA_SOURCE, "l2_clock_source": L2_SOURCE}
        if ticket.priority not in {"P1", "P2", "P3", "P4"}:
            return {**base, "available": False, "reason": "SLA unavailable: priority unknown"}
        inferred = ticket.category not in CATEGORIES or category_conflict
        category = inferred_category if inferred else ticket.category
        if category not in CATEGORIES | {"General"}:
            return {**base, "available": False, "reason": "SLA unavailable: category unknown"}
        row = self.slas.get((ticket.priority, category))
        if not row:
            return {**base, "available": False, "reason": "SLA unavailable: matrix row absent"}
        due = {key.removesuffix("_minutes") + "_due":
               (ticket.date_opened + timedelta(minutes=int(row[key]))).isoformat()
               for key in ("first_response_minutes", "resolution_target_minutes", "escalation_to_l2_minutes")}
        return {**base, "available": True, "priority": ticket.priority, "category": category,
                "category_label": "SLA category inferred" if inferred else "SLA category supplied",
                "minutes": {k: int(v) for k, v in row.items() if k.endswith("_minutes")}, **due}
