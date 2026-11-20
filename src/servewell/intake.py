"""Validated unseen intake and visibility-safe current-ticket projection (F5/F1)."""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .data import HistoryEntry, Ticket

IST = timezone(timedelta(hours=5, minutes=30))
Task = Literal["fresh", "snapshot"]
CATEGORIES = {"POS", "Printers", "Wi-Fi / Network", "Online Orders", "Soft Serve", "Kiosks"}


class IncomingTicket(BaseModel):
    ticket_id: str
    date_opened: datetime
    observation_time: datetime
    subject: str = ""
    description: str = ""
    category: str = "unknown"
    subcategory: str = "unknown"
    priority: str = "unknown"
    store_id: str | None = None
    store_name: str | None = None
    asset_id: str | None = None
    system_version: str | None = None
    submitted_by: str | None = None
    contact_phone: str | None = None
    tags: list[str] = Field(default_factory=list)
    related_tickets: list[str] = Field(default_factory=list)
    ticket_history: list[HistoryEntry] = Field(default_factory=list)
    escalation_flag: bool | None = None
    flags: list[str] = Field(default_factory=list)
    ignored_fields: list[str] = Field(default_factory=list)

    @field_validator("date_opened", "observation_time")
    @classmethod
    def aware_time(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Timestamps must include a timezone")
        return value

    @model_validator(mode="after")
    def has_content(self):
        if not (self.subject.strip() or self.description.strip()):
            raise ValueError("A non-empty subject or description is required")
        return self

    def prompt_data(self, task: Task = "fresh") -> dict:
        result = self.model_dump(mode="json", exclude={"ignored_fields"})
        if task == "fresh":
            result.pop("ticket_history", None)
            result.pop("escalation_flag", None)
        return result


def accept_json(payload: dict, *, task: Task = "fresh", now: datetime | None = None) -> IncomingTicket:
    if task not in ("fresh", "snapshot"):
        raise ValueError("Task must be fresh or snapshot")
    now = now or datetime.now(IST)
    supplied = dict(payload)
    # These internal fields cannot be supplied to move the visibility boundary.
    internal = {"flags", "ignored_fields", "observation_time"}
    removed = {"status", "resolution_notes"} | internal
    known = set(IncomingTicket.model_fields) - internal
    clean = {k: v for k, v in supplied.items() if k in known and k not in removed and v is not None}
    if task == "fresh":
        clean.pop("ticket_history", None)
        clean.pop("escalation_flag", None)
    flags = []
    if not clean.get("date_opened"):
        clean["date_opened"] = now
        flags.append("opened_inferred")
    opened = clean["date_opened"]
    if isinstance(opened, str):
        opened = datetime.fromisoformat(opened)
    if not clean.get("ticket_id"):
        content = json.dumps(supplied, sort_keys=True, default=str) + now.isoformat()
        clean["ticket_id"] = f"NEW-{now.strftime('%Y%m%d%H%M%S')}-{hashlib.sha256(content.encode()).hexdigest()[:4]}"
    for key in ("category", "subcategory", "priority"):
        clean[key] = str(clean.get(key) or "unknown").strip() or "unknown"
    if clean["priority"] not in {"P1", "P2", "P3", "P4", "unknown"}:
        flags.append("priority_invalid")
        clean["priority"] = "unknown"
    history = [HistoryEntry.model_validate(h) for h in clean.get("ticket_history", [])]
    observed = max((h.timestamp for h in history), default=opened) if task == "snapshot" else opened
    clean["observation_time"] = observed
    clean["ticket_history"] = [h for h in history if h.timestamp <= observed] if task == "snapshot" else []
    if task == "fresh":
        clean.pop("escalation_flag", None)
    return IncomingTicket(**clean, flags=flags, ignored_fields=sorted(set(supplied)-known))


def accept_text(text: str, **metadata) -> IncomingTicket:
    return accept_json({"description": text, **metadata})


def project_ticket(ticket: Ticket, task: Task = "snapshot") -> IncomingTicket:
    return accept_json(ticket.model_dump(mode="json"), task=task)


def scope_after_triage(ticket: IncomingTicket, *, inferred_category: str,
                       printer_issue: bool, undocumented_system: bool = False,
                       asset_type: str | None = None) -> dict:
    if inferred_category not in CATEGORIES | {"General"}:
        raise ValueError("Invalid inferred category")
    in_scope = printer_issue and not undocumented_system
    compatible = (ticket.category in {"Printers", "unknown"} or
                  (ticket.category == "POS" and ticket.subcategory == "Printer Integration"))
    conflict = in_scope and not compatible
    return {"in_pilot_scope": in_scope, "flags": ["category_conflict"] if conflict else [],
            "asset_supports_printer_scope": asset_type == "Receipt Printer",
            "review_status": "needs_review" if conflict else "ready_for_approval",
            "proposed_work_note": "recategorize: printer issue inferred" if conflict else None,
            "clarification_questions": ["What is the printer asset ID?"] if in_scope and not ticket.asset_id else []}
