"""Terminal ticket allowance versus resumable run caps, and effective timeout."""
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from test_phase2_evaluation import synthetic as synthetic
from test_phase2_llm import manifest
from test_r01_fixes import quota_error
from test_schema_compatibility import no_network as no_network
from test_schema_compatibility import offline_real_boundary as offline_real_boundary

from servewell.config import Settings
from servewell.evaluation.report import recompute
from servewell.evaluation.runner import execute, schedule
from servewell.fake_backend import FakeBackend
from servewell.llm import LLM, BudgetExhausted, ModelFailure
from servewell.manifest import build_manifest
from servewell.storage import append_event, fingerprint, read_events


def test_r02_06_exhausted_ticket_is_written_once_then_next_ticket_progresses(synthetic, monkeypatch):
    spec = build_manifest(synthetic)
    frozen = {"name": "r02-resume", "spec": spec, "hash": fingerprint(spec)}
    jobs = [*schedule(synthetic, "dev", ["fresh"]), *schedule(synthetic, "test", ["fresh"])]
    fake, calls = FakeBackend("ok"), []
    def transport(stage, evidence, schema):
        tid = evidence["ticket"]["ticket_id"]
        calls.append((tid, stage))
        if tid == "INC-SYN-A" and stage == "resolution" and calls.count((tid, stage)) <= 2:
            raise quota_error("PerDay")
        return fake.generate(stage, evidence, schema)
    original = LLM.__enter__
    def enter(self):
        self.transport = transport
        return original(self)
    monkeypatch.setattr(LLM, "__enter__", enter)
    states = [execute(jobs, frozen, run_id="r02-resume", max_calls=100, settings=synthetic, kind="routing-dev") for _ in range(3)]
    assert [(s["exit_code"], s["completed"], s["reserved_attempts"]) for s in states] == [(3, 0, 2), (3, 1, 3), (0, 2, 4)]
    path = synthetic.root / "outputs/eval/r02-resume/tickets/fresh-INC-SYN-A.json"
    content = path.read_bytes()
    first = json.loads(content)["result"]
    assert first["outcome"]["failure_reason"] == "llm_quota" and first["ticket_allowance_exhausted"]
    assert first["outcome"]["disposition"] == "deferred_to_human"
    execute(jobs, frozen, run_id="r02-resume", max_calls=100, settings=synthetic, kind="routing-dev")
    assert path.read_bytes() == content and calls.count(("INC-SYN-A", "resolution")) == 2
    reservations = [e for e in read_events(path.parents[1] / "requests.jsonl") if e["event"] == "attempt_reserved"]
    assert sum(e["ticket_id"] == "fresh-INC-SYN-A" for e in reservations) == 3
    report = recompute("r02-resume", synthetic.root)
    assert report["pending_tickets"] == 0 and report["routing"]["fresh"]["overall"]["unavailable"] == 1


def test_r02_06_runwide_cap_still_resumes_without_reset(synthetic):
    spec = build_manifest(synthetic)
    frozen = {"name": "global-cap", "spec": spec, "hash": fingerprint(spec)}
    jobs = schedule(synthetic, "dev", ["fresh"])
    first = execute(jobs, frozen, run_id="global-cap", max_calls=1, settings=synthetic, kind="routing-dev")
    assert first["exit_code"] == 4 and first["completed"] == 0 and first["reserved_attempts"] == 1
    resumed = execute(jobs, frozen, run_id="global-cap", max_calls=100, settings=synthetic, kind="routing-dev")
    assert resumed["completed"] == 1 and resumed["exit_code"] == 0 and resumed["reserved_attempts"] == 2


def test_r02_06_existing_terminal_allowance_preserves_factual_failure(settings):
    run = settings.root / "terminal"
    for i, stage in enumerate(("triage", "resolution", "resolution"), 1):
        append_event(run / "requests.jsonl", {"event": "attempt_reserved", "ticket_id": "X", "stage": stage,
            "attempt": i, "retry": i == 3, "fingerprint": str(i), "at": 0, "backend": "fake:ok"})
        append_event(run / "requests.jsonl", {"event": "attempt_completed", "ticket_id": "X", "stage": stage,
            "attempt": i, "status": "ok" if i == 1 else "llm_quota", "quota": {"quota_class": "per_day"}})
    with LLM(run, manifest(settings), root=settings.root, max_calls=3) as llm:
        with pytest.raises(ModelFailure) as error:
            llm.request("X", "resolution", {})
        assert not isinstance(error.value, BudgetExhausted) and error.value.reason == "llm_quota"
        with pytest.raises(BudgetExhausted):
            llm.request("Y", "triage", {})
        assert len(llm.reserved) == 3


def test_live_08_timeout_default_and_override(monkeypatch, state_root):
    monkeypatch.delenv("SERVEWELL_HTTP_TIMEOUT_MS", raising=False)
    assert Settings().http_timeout_ms == 60000
    monkeypatch.setenv("SERVEWELL_HTTP_TIMEOUT_MS", "60000")
    configured = Settings(root=state_root)
    assert configured.http_timeout_ms == 60000
    current = build_manifest(configured)
    assert current["generation"]["timeout_ms"] == 60000
    assert fingerprint(current) != fingerprint(build_manifest(replace(configured, http_timeout_ms=30000)))


@pytest.mark.parametrize("value", ["0", "-1", "not-an-integer", "12.5"])
def test_live_08_invalid_timeout_is_controlled(monkeypatch, value):
    monkeypatch.setenv("SERVEWELL_HTTP_TIMEOUT_MS", value)
    with pytest.raises(ValueError, match="TIMEOUT_MS"):
        Settings()


def test_live_08_effective_timeout_reaches_sdk_and_ledger(settings, offline_real_boundary, monkeypatch):
    boundary, _ = offline_real_boundary
    configured = replace(settings, http_timeout_ms=60000)
    spec = build_manifest(configured)
    frozen = {"name": "timeout", "spec": spec, "hash": fingerprint(spec)}
    actual_client, values = boundary.genai.Client, []
    def client(**kwargs):
        values.append(kwargs["http_options"].timeout)
        return actual_client(**kwargs)
    monkeypatch.setattr(boundary.genai, "Client", client)
    response = {"inferred_category": "Printers", "printer_issue": True, "model_route": "l1_guided", "confidence": .9, "rationale": "fake"}
    monkeypatch.setattr(boundary, "generate_content", lambda *a, **kw: SimpleNamespace(text=json.dumps(response), usage_metadata=None))
    with LLM(settings.root / "timeout", frozen, root=settings.root, max_calls=1) as llm:
        llm.request("X", "triage", {})
        events = read_events(llm.ledger)
    assert values == [60000]
    assert all(e["http_timeout_ms"] == 60000 for e in events if e["event"] in {"attempt_reserved", "attempt_completed"})
