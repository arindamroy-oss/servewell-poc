"""Once-per-ticket read-only enrichment and deterministic evidence flags."""
from dataclasses import dataclass
from datetime import date

from .history import History
from .intake import IncomingTicket
from .tools import Tools, normalized_version


@dataclass(frozen=True)
class Enrichment:
    ticket: IncomingTicket
    store: dict | None
    asset: dict | None
    version: dict | None
    history: list[dict]
    referenced_tickets: list[dict]
    flags: list[str]
    warranty_status: str
    sla_note: str = "Compute SLA after triage using Tools.sla; priority is never inferred"


def enrich(ticket: IncomingTicket, tools: Tools, history: History) -> Enrichment:
    flags = list(ticket.flags)
    asset = tools.asset(ticket.asset_id)
    current = ticket.model_copy(deep=True)
    if ticket.asset_id and asset is None:
        flags.append("asset_not_found")
    elif not ticket.asset_id:
        flags.append("asset_missing")
    if asset:
        if not current.store_id:
            current.store_id = asset["store_id"]
            flags.append("store_from_asset")
        elif current.store_id != asset["store_id"]:
            flags.append("asset_store_mismatch")
        expected = {"POS": "POS Terminal", "Printers": "Receipt Printer",
                    "Wi-Fi / Network": "Network Router", "Soft Serve": "Soft Serve Machine",
                    "Kiosks": "Self-Order Kiosk"}.get(current.category)
        if expected and asset["asset_type"] != expected:
            flags.append("asset_type_mismatch")
        if current.system_version and normalized_version(current.system_version) != normalized_version(asset["system_version"]):
            flags.append("version_mismatch_vs_cmdb")
    store = tools.store(current.store_id)
    if current.store_id and store is None:
        flags.append("store_not_found")
    version = tools.version(current.system_version)
    if current.system_version and version is None:
        flags.append("undocumented_system")
    references = history.referenced(current)
    flags.extend(f"referenced_ticket_{r['status']}" for r in references if r["status"] != "visible")
    warranty = "unknown"
    if asset and asset.get("warranty_expiry"):
        warranty = "active" if date.fromisoformat(asset["warranty_expiry"]) >= current.observation_time.date() else "expired"
    flags = sorted(set(flags))
    current.flags = flags
    return Enrichment(current, store, asset, version, history.related(current), references, flags, warranty)
