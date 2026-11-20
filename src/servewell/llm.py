"""The generation boundary: durable attempts, bounded retries, pacing and cache."""
import json
import time
from pathlib import Path

from google import genai
from google.genai import types
from pydantic import ValidationError

from .config import ROOT, client_options, key_fingerprint, platform, resolve_key
from .fake_backend import FakeBackend
from .manifest import backend_name, bind_run, generation_readiness
from .prompts import Resolution, Triage, render
from .quota import classify_quota
from .spend import SpendLedger, SpendCapReached
from .storage import FileLock, append_event, atomic_json, fingerprint, read_events


class ModelFailure(Exception):
    def __init__(self, reason: str, *, quota=None, exit_code=0):
        super().__init__(reason)
        self.reason, self.quota, self.exit_code = reason, quota, exit_code
        self.terminal = False


class BudgetExhausted(ModelFailure):
    def __init__(self):
        super().__init__("budget_exhausted", exit_code=4)


class TicketAllowanceExhausted(ModelFailure):
    def __init__(self, reason: str, *, quota=None, exit_code=0):
        super().__init__(reason, quota=quota, exit_code=exit_code)
        self.terminal = True


# Vertex AI 429s are shared-capacity throttling (Dynamic Shared Quota) and are not billed.
# They are retried with backoff; each throttled attempt is still reserved, completed and
# counted against --max-calls, but not against the per-ticket ceiling of 3 billable attempts.
VERTEX_THROTTLE_BACKOFF = {"evaluation": (2, 4, 8, 16, 32), "live": (2, 4)}


def generate_content(client, **kwargs):
    """Probe and runtime both use this one SDK generation call site."""
    return client.models.generate_content(**kwargs)


class LLM:
    def __init__(self, run_dir: Path, manifest: dict, *, max_calls: int,
                 root: Path = ROOT, evaluation=False, transport=None,
                 clock=time.time, sleeper=time.sleep, after_reserved=None, pace_fake=False):
        if max_calls < 0:
            raise ValueError("max-calls must be nonnegative")
        self.root, self.run_dir, self.manifest = root, run_dir, manifest
        self.backend = backend_name()
        self.ready = generation_readiness(root, self.backend)
        if manifest["spec"]["backend"] != self.backend:
            raise ValueError("Backend differs from manifest")
        expected_billing = {key: self.ready[key] for key in ("tier", "spend_cap_usd", "price_per_million", "pricing_source", "pricing_checked_at")} if self.ready["tier"] == "paid" else None
        if manifest["spec"].get("billing") != expected_billing:
            raise ValueError("Paid/free readiness differs from frozen billing identity")
        self.vertex = self.ready.get("platform", {}).get("name") == "vertex"
        self.spend = SpendLedger(root, self.ready) if self.ready["tier"] == "paid" and self.backend == "real" else None
        self.max_calls, self.evaluation = max_calls, evaluation
        self.timeout_ms = manifest["spec"]["generation"]["timeout_ms"]
        self.clock, self.sleep, self.after_reserved = clock, sleeper, after_reserved
        self.pace_fake, self.client = pace_fake, None
        self.transport = transport
        self.ledger = run_dir / "requests.jsonl"
        self.cache = root / "outputs/llm_cache"
        self.lock = FileLock(run_dir / ".writer.lock")

    def __enter__(self):
        self.lock.__enter__()
        try:
            bind_run(self.run_dir, self.manifest)
            read_events(self.ledger)  # corrupted reservations must fail closed
            if self.backend == "real":
                if platform(self.root) != self.ready.get("platform", {"name": "gemini-api"}):
                    raise ValueError("Active Gemini platform differs from readiness; coordinator must revalidate")
                key = resolve_key(self.root)
                if key_fingerprint(key) != self.ready["key_fingerprint"]:
                    raise ValueError("Active key fingerprint differs from readiness; coordinator must revalidate")
                self.client = genai.Client(api_key=key.get_secret_value(), **client_options(self.root),
                    http_options=types.HttpOptions(timeout=self.timeout_ms, retry_options=types.HttpRetryOptions(attempts=1)))
            elif self.transport is None:
                self.transport = FakeBackend(self.backend.split(":")[1]).generate
            return self
        except BaseException:
            self.lock.__exit__()
            raise

    def __exit__(self, *args):
        try:
            if self.client:
                self.client.close()
        finally:
            self.lock.__exit__()

    @property
    def reserved(self) -> list[dict]:
        return [e for e in read_events(self.ledger) if e["event"] == "attempt_reserved"]

    def _billable(self, ticket_id: str) -> list[dict]:
        """This ticket's reservations that count toward its ceiling (throttled Vertex 429s excluded)."""
        events = read_events(self.ledger)
        throttled = {e["attempt"] for e in events if e["event"] == "attempt_completed"
                     and e["ticket_id"] == ticket_id and e.get("throttled")}
        return [e for e in events if e["event"] == "attempt_reserved" and e["ticket_id"] == ticket_id
                and e["attempt"] not in throttled]

    def _ticket_spent(self, ticket_id: str, stage: str) -> bool:
        records = self._billable(ticket_id)
        return len(records) >= 3 or (any(e["stage"] == stage for e in records) and any(e["retry"] for e in records))

    def _terminal(self, ticket_id: str, stage: str, *, exit_code=0):
        events = read_events(self.ledger)
        failures = [e for e in events if e["event"] == "attempt_completed" and e["ticket_id"] == ticket_id
                    and e.get("status", "").startswith("llm_")]
        last = failures[-1] if failures else {"status": "llm_interrupted", "quota": None}
        reason, quota = last["status"], last.get("quota")
        if not any(e["event"] == "ticket_allowance_exhausted" and e["ticket_id"] == ticket_id for e in events):
            append_event(self.ledger, {"event": "ticket_allowance_exhausted", "ticket_id": ticket_id,
                "stage": stage, "backend": self.backend, "failure_reason": reason, "quota": quota,
                "http_timeout_ms": self.timeout_ms})
        raise TicketAllowanceExhausted(reason, quota=quota, exit_code=exit_code)

    def request(self, ticket_id: str, stage: str, evidence: dict):
        if stage not in {"triage", "resolution"}:
            raise ValueError("Only triage and resolution stages are allowed")
        schema = Triage if stage == "triage" else Resolution
        system, content = render(stage, evidence)
        system += "\nExperiment fingerprint: " + self.manifest["hash"]
        max_tokens = self.manifest["spec"]["generation"][f"{stage}_max_output_tokens"]
        config = {"temperature": 0, "max_output_tokens": max_tokens, "thinking": "model default", "http_timeout_ms": self.timeout_ms}
        thinking = self.manifest["spec"]["generation"].get("thinking_budget")
        if thinking is not None: config["thinking_budget"] = thinking
        level = self.manifest["spec"]["generation"].get("thinking_level")
        if level is not None: config["thinking_level"] = level
        thinking_config = (types.ThinkingConfig(thinking_level=level.upper()) if level is not None
                           else types.ThinkingConfig(thinking_budget=thinking) if thinking is not None else None)
        key = fingerprint({"model": self.ready["model"], "config": config, "system": system,
                           "content": content, "schema": schema.model_json_schema()})
        cache_file = self.cache / f"{key}.json"
        if cache_file.exists():
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if cached["manifest_hash"] == self.manifest["hash"]:
                append_event(self.ledger, {"event": "cache_hit", "ticket_id": ticket_id, "stage": stage,
                                          "fingerprint": key, "backend": self.backend})
                return schema.model_validate(cached["response"])
        throttles = 0
        while True:
            reservations = self.reserved
            all_ticket_attempts = [e for e in reservations if e["ticket_id"] == ticket_id]
            ticket_attempts = self._billable(ticket_id)
            prior_stage = [e for e in ticket_attempts if e["stage"] == stage]
            retry = bool(prior_stage)
            if self._ticket_spent(ticket_id, stage):
                self._terminal(ticket_id, stage)
            if len(reservations) >= self.max_calls:
                raise BudgetExhausted()
            has_retry = any(e["retry"] for e in ticket_attempts)
            if len(ticket_attempts) == 2 and not retry and not has_retry:
                self._terminal(ticket_id, stage)
            if (self.backend == "real" or self.pace_fake) and reservations:
                remaining = self.ready["pacing_seconds"] - (self.clock()-reservations[-1]["at"])
                if remaining > 0:
                    self.sleep(remaining)
            attempt = len(all_ticket_attempts)+1
            spend_id = None
            if self.spend:
                try:
                    spend_id = self.spend.reserve(model=self.ready["model"], run_id=self.run_dir.name, stage=stage,
                        system=system, content=content, max_output_tokens=max_tokens)
                except SpendCapReached:
                    append_event(self.ledger, {"event": "spend_cap_reached", "ticket_id": ticket_id,
                        "stage": stage, "http_request": False, "backend": self.backend})
                    raise ModelFailure("spend_cap_reached", exit_code=5) from None
            reservation = {"event": "attempt_reserved", "fingerprint": key, "ticket_id": ticket_id,
                           "stage": stage, "attempt": attempt, "retry": retry, "at": self.clock(),
                           "backend": self.backend, "http_request_planned": self.backend == "real",
                           "http_request": None if self.backend == "real" else False, "http_timeout_ms": self.timeout_ms}
            append_event(self.ledger, reservation)
            if self.after_reserved:
                self.after_reserved(reservation)
            started, usage = self.clock(), {}
            failure, quota, http_status = None, None, None
            http_request = None if self.backend == "real" else False
            phase = "request_prepare"
            try:
                if self.transport:
                    raw = self.transport(stage, evidence, schema)
                    phase = "response_validation"
                    parsed = schema.model_validate(raw)
                else:
                    request_config = types.GenerateContentConfig(system_instruction=system, temperature=0,
                        max_output_tokens=max_tokens, response_mime_type="application/json", response_schema=schema,
                        **({"thinking_config": thinking_config} if thinking_config is not None else {}))
                    phase = "sdk_dispatch"
                    response = generate_content(self.client, model=self.ready["model"], contents=content, config=request_config)
                    http_status, http_request = 200, True
                    phase = "response_validation"
                    usage = response.usage_metadata.model_dump(mode="json", exclude_none=True) if response.usage_metadata else {}
                    parsed = schema.model_validate_json(response.text)
            except Exception as error:
                code = getattr(error, "code", None)
                if code is not None:
                    http_status = code
                    http_request = self.backend == "real"
                if code == 429:
                    quota = classify_quota(error)
                    failure = "llm_quota"
                elif phase != "response_validation" and isinstance(error, (ValueError, TypeError)):
                    failure, http_request = "llm_request_invalid", False
                elif isinstance(error, (ValidationError, json.JSONDecodeError)):
                    failure = "llm_schema_invalid"
                elif isinstance(error, TimeoutError) or "timeout" in type(error).__name__.lower():
                    failure = "llm_timeout"
                else:
                    failure = "llm_server_error"
            if self.spend:
                self.spend.complete(spend_id, usage=usage, http_status=http_status)
            # Any per-day evidence (even mixed with per-minute) is a daily stop, never a transient throttle.
            daily = quota is not None and (quota["quota_class"] == "per_day" or any(
                "perday" in str(value).lower() for item in quota["quota_fields"] for value in item.values()))
            throttled = self.vertex and failure == "llm_quota" and not daily
            append_event(self.ledger, {"event": "attempt_completed", "fingerprint": key, "ticket_id": ticket_id,
                "stage": stage, "attempt": attempt, "backend": self.backend, "throttled": throttled,
                "status": failure or "ok", "http_status": http_status, "http_request": http_request, "phase": phase,
                "http_timeout_ms": self.timeout_ms,
                "latency_seconds": self.clock()-started, "usage": usage, "quota": quota})
            if failure is None:
                if not cache_file.exists():
                    try:
                        atomic_json(cache_file, {"manifest_id": self.manifest["name"], "manifest_hash": self.manifest["hash"],
                                                "backend": self.backend, "response": parsed.model_dump(mode="json")}, exclusive=True)
                    except FileExistsError:
                        pass  # another run published this same fingerprint atomically
                return parsed
            already_retried = retry or any(e["retry"] for e in ticket_attempts)
            if throttled:
                schedule = VERTEX_THROTTLE_BACKOFF["evaluation" if self.evaluation else "live"]
                if throttles < len(schedule):
                    self.sleep(max(schedule[throttles], quota["retry_after_seconds"] or 0))
                    throttles += 1
                    continue
                raise ModelFailure(failure, quota=quota, exit_code=3 if self.evaluation else 0)
            if quota:
                kind = quota["quota_class"]
                if not self.evaluation:
                    raise ModelFailure(failure, quota=quota)
                if kind != "per_minute" or already_retried:
                    if self._ticket_spent(ticket_id, stage):
                        self._terminal(ticket_id, stage, exit_code=3)
                    raise ModelFailure(failure, quota=quota, exit_code=3)
                self.sleep(min(60, quota["retry_after_seconds"] or 60))
            elif failure == "llm_request_invalid" or already_retried or (http_status is not None and 400 <= http_status < 500):
                raise ModelFailure(failure)
