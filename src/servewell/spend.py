"""Project-wide paid attempt reservations and conservative USD accounting."""
import math
import uuid
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

from .config import _setting
from .storage import FileLock, append_event, read_events

HARD_CAP_USD = Decimal("10")
PRICES = {"gemini-3.6-flash": {"input": .75, "output": 3.75},
          "gemini-3.1-flash-lite": {"input": .25, "output": 1.50}}


class SpendCapReached(Exception):
    reason = "spend_cap_reached"
    exit_code = 5


class SpendUnavailable(ValueError):
    pass


def money(value):
    try:
        if isinstance(value, bool): raise ValueError
        result = Decimal(str(value))
        if not result.is_finite() or result < 0: raise ValueError
        return result
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Invalid nonnegative finite USD value") from None


def validate_paid(ready):
    cap = money(ready.get("spend_cap_usd"))
    if not 0 < cap <= HARD_CAP_USD: raise ValueError("Paid spend_cap_usd must be >0 and <=10")
    prices = ready.get("price_per_million")
    if not isinstance(prices, dict) or set(prices) != {"input", "output"}:
        raise ValueError("Paid readiness requires input/output price_per_million")
    if any(money(value) <= 0 for value in prices.values()): raise ValueError("Paid prices must be positive")
    source = urlparse(ready.get("pricing_source") or "")
    if source.scheme != "https" or not source.netloc: raise ValueError("Paid pricing_source must be an HTTPS URL")
    try:
        checked = datetime.fromisoformat(ready["pricing_checked_at"]).date()
        if checked > date.today(): raise ValueError
    except (KeyError, TypeError, ValueError):
        raise ValueError("Paid pricing_checked_at must be an ISO date/time, not in the future") from None


def prices_for(ready, model):
    if model == ready["model"] and ready.get("tier") == "paid": return ready["price_per_million"]
    if model not in PRICES or date.today() > date(2026, 12, 31):
        raise ValueError("No current coordinator-approved price for this model")
    return PRICES[model]


def cost_usd(prompt_tokens, output_tokens, prices):
    return (Decimal(prompt_tokens)*money(prices["input"]) + Decimal(output_tokens)*money(prices["output"])) / Decimal(1_000_000)


def usage_cost(usage, prices):
    values = [usage.get("prompt_token_count"), usage.get("candidates_token_count"), usage.get("thoughts_token_count") or 0]
    if not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in values): return None
    return cost_usd(values[0], values[1] + values[2], prices)


class SpendLedger:
    def __init__(self, root, ready):
        self.ready = ready
        if ready.get("tier") == "paid": validate_paid(ready)
        platform = ready.get("platform", {})
        project = platform.get("project") if platform.get("name") == "vertex" else _setting("GOOGLE_CLOUD_PROJECT", root)
        if not isinstance(project, str) or not project.strip():
            raise SpendUnavailable("Spend unavailable: supply a project in Vertex readiness or local configuration")
        self.project_id = project
        self.cap = min(money(ready.get("spend_cap_usd", 10)), HARD_CAP_USD)
        self.path = root / "outputs/spend/ledger.jsonl"
        self.lock_path = self.path.parent / ".lock"

    def _records(self):
        reservations, completed = {}, {}
        for event in read_events(self.path):
            rid = event["reservation_id"]
            if event.get("project_id") != self.project_id: raise ValueError("Spend ledger project mismatch")
            if event["event"] == "spend_reserved" and rid not in reservations:
                money(event["reserved_usd"]); reservations[rid] = event
            elif event["event"] == "spend_completed" and rid in reservations and rid not in completed:
                money(event["charged_usd"]); completed[rid] = event
            else: raise ValueError("Invalid/duplicate spend ledger event; refusing paid generation")
        return reservations, completed

    def reserve(self, *, model, run_id, stage, system, content, max_output_tokens):
        if self.ready.get("tier") != "paid": return None
        if not isinstance(max_output_tokens, int) or isinstance(max_output_tokens, bool) or max_output_tokens <= 0:
            raise ValueError("Paid max_output_tokens must be a positive integer")
        prices = prices_for(self.ready, model)
        estimated_input = math.ceil((len(system) + len(content))*Decimal("0.3"))
        worst = cost_usd(estimated_input, max_output_tokens, prices)
        with FileLock(self.lock_path):
            reservations, completed = self._records()
            committed = sum((money(completed[r]["charged_usd"] if r in completed else e["reserved_usd"])
                             for r, e in reservations.items()), Decimal(0))
            if committed + worst > self.cap:
                raise SpendCapReached("spend_cap_reached: paid attempt refused before transport")
            rid = uuid.uuid4().hex
            append_event(self.path, {"event": "spend_reserved", "reservation_id": rid, "project_id": self.project_id,
                "platform": self.ready.get("platform", {"name": "gemini-api"})["name"],
                "model": model, "run_id": run_id, "stage": stage, "estimated_input_tokens": estimated_input,
                "max_output_tokens_including_thinking": max_output_tokens, "prices": prices,
                "reserved_usd": str(worst), "spend_cap_usd": str(self.cap)})
            return rid

    def complete(self, reservation_id, *, usage, http_status):
        if reservation_id is None: return
        with FileLock(self.lock_path):
            reservations, completed = self._records()
            if reservation_id in completed: return
            event = reservations[reservation_id]
            actual = usage_cost(usage, event["prices"])
            basis = "usage_metadata"
            if actual is None:
                if isinstance(http_status, int) and 500 <= http_status < 600:
                    actual, basis = Decimal(0), "unbilled_assumed"
                elif http_status == 429 and event.get("platform") == "vertex":  # the reservation's own platform
                    # Vertex AI pricing: only HTTP 200 responses are charged.
                    actual, basis = Decimal(0), "unbilled_vertex_non200"
                else: actual, basis = money(event["reserved_usd"]), "reserved_worst_case"
            append_event(self.path, {"event": "spend_completed", "reservation_id": reservation_id,
                "project_id": self.project_id, "charged_usd": str(actual), "billing_basis": basis,
                "http_status": http_status, "usage": usage})

    def report(self):
        with FileLock(self.lock_path):
            reservations, completed = self._records()
        def aggregate(items):
            charged = sum((money(completed[r]["charged_usd"]) for r, _ in items if r in completed), Decimal(0))
            pending = sum((money(e["reserved_usd"]) for r, e in items if r not in completed), Decimal(0))
            actual = sum((money(completed[r]["charged_usd"]) for r, _ in items
                          if r in completed and completed[r]["billing_basis"] == "usage_metadata"), Decimal(0))
            return {"actual_spend_usd": float(actual), "charged_usd": float(charged),
                "reserved_uncompleted_usd": float(pending), "request_count": len(items),
                "completed_request_count": sum(r in completed for r, _ in items)}
        result = aggregate(list(reservations.items()))
        for key in ("model", "run_id"):
            groups = defaultdict(list)
            for rid, event in reservations.items(): groups[event[key]].append((rid, event))
            result["per_" + ("run" if key == "run_id" else key)] = {name: aggregate(items) for name, items in groups.items()}
        result.update(project_id=self.project_id, spend_cap_usd=float(self.cap),
            remaining_usd=float(self.cap-sum((money(completed[r]["charged_usd"] if r in completed else e["reserved_usd"])
                                            for r, e in reservations.items()), Decimal(0))),
            unbilled_assumed_requests=sum(e["billing_basis"] == "unbilled_assumed" for e in completed.values()))
        result["scope"] = "Local POC-dispatched paid attempts only; reconcile untracked shared-project clients separately"
        return result
