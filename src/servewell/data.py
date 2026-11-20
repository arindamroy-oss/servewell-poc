"""Read-only dataset loaders. Evaluation labels do not belong here."""
import csv
import hashlib
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import DATASET


class HistoryEntry(BaseModel):
    timestamp: datetime
    actor: str = "unknown"
    note: str

    @field_validator("timestamp")
    @classmethod
    def aware_timestamp(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Timestamps must include a timezone")
        return value


class Ticket(BaseModel):
    model_config = ConfigDict(extra="ignore")
    ticket_id: str
    date_opened: datetime
    subject: str = ""
    description: str = ""
    category: str = "unknown"
    subcategory: str = "unknown"
    priority: str = "unknown"
    store_id: str | None = None
    store_name: str | None = None
    submitted_by: str | None = None
    contact_phone: str | None = None
    asset_id: str | None = None
    system_version: str | None = None
    tags: list[str] = Field(default_factory=list)
    related_tickets: list[str] = Field(default_factory=list)
    ticket_history: list[HistoryEntry] = Field(default_factory=list)
    escalation_flag: bool | None = None
    status: str | None = None
    resolution_notes: str | None = None


def load_tickets(dataset: Path = DATASET) -> dict[str, Ticket]:
    return {t.ticket_id: t for p in sorted((dataset / "tickets/train").glob("*.json"))
            if (t := Ticket.model_validate_json(p.read_text(encoding="utf-8")))}


def load_table(name: str, dataset: Path = DATASET) -> list[dict[str, str]]:
    paths = {"stores": "data/stores.csv", "assets": "data/assets.csv",
             "sla": "data/sla_matrix.csv", "versions": "kb/system-specs/version-matrix.csv"}
    with (dataset / paths[name]).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def is_pilot(ticket: Ticket) -> bool:
    return ticket.category == "Printers" or (
        ticket.category == "POS" and ticket.subcategory == "Printer Integration")


def dataset_hashes(dataset: Path = DATASET) -> dict[str, str]:
    return {p.relative_to(dataset).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(dataset.rglob("*")) if p.is_file()}
