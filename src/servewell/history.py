"""F1 history access: strict observation-time visibility, bounded output."""
import re

from .data import Ticket
from .intake import IncomingTicket

VISIBILITY_VERSION = "f1-v1"


class History:
    def __init__(self, tickets: dict[str, Ticket], limit: int = 5, referenced_limit: int = 2):
        self.tickets = tickets
        self.limit = min(max(limit, 0), 5)
        self.referenced_limit = min(max(referenced_limit, 0), 2)

    def _visible(self, historical: Ticket, current: IncomingTicket) -> bool:
        return (historical.ticket_id != current.ticket_id and
                historical.date_opened < current.observation_time)

    def _project(self, historical: Ticket, current: IncomingTicket) -> dict:
        return {"ticket_id": historical.ticket_id,
                "date_opened": historical.date_opened.isoformat(),
                "category": historical.category, "subcategory": historical.subcategory,
                "priority": historical.priority, "subject": historical.subject,
                "description": historical.description[:300],
                "ticket_history": [h.model_dump(mode="json") for h in historical.ticket_history
                                   if h.timestamp < current.observation_time]}

    def related(self, current: IncomingTicket) -> list[dict]:
        candidates = [t for t in self.tickets.values() if self._visible(t, current) and (
            (current.asset_id and t.asset_id == current.asset_id) or
            (current.store_id and t.store_id == current.store_id))]
        candidates.sort(key=lambda t: (t.asset_id == current.asset_id if current.asset_id else False,
                                       t.date_opened, t.ticket_id), reverse=True)
        return [self._project(t, current) for t in candidates[:self.limit]]

    def lookup(self, ticket_id: str, current: IncomingTicket) -> dict:
        historical = self.tickets.get(ticket_id)
        if historical is None:
            return {"ticket_id": ticket_id, "status": "not_found"}
        if not self._visible(historical, current):
            return {"ticket_id": ticket_id, "status": "not_visible"}
        return {"ticket_id": ticket_id, "status": "visible", "ticket": self._project(historical, current)}

    def referenced(self, current: IncomingTicket) -> list[dict]:
        ids = list(dict.fromkeys(current.related_tickets + re.findall(
            r"\bINC-\d+\b", current.subject + " " + current.description)))
        return [self.lookup(tid, current) for tid in ids[:self.referenced_limit]]
