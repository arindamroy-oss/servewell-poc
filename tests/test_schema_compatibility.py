"""Pinned SDK Developer API adaptation is an offline gate, not live API proof."""
import json
from types import SimpleNamespace

import pytest
from google import genai
from google.genai import _api_client, _transformers
from pydantic import BaseModel, SecretStr

from servewell.config import key_fingerprint
from servewell.evaluation.metrics import routing_metrics
from servewell.guardrails import validate_package
from servewell.llm import LLM, BudgetExhausted, ModelFailure
from servewell.manifest import build_manifest
from servewell.outcome import resolve_outcome
from servewell.probe import ProbeReply
from servewell.prompts import (
    EscalationPackage,
    Resolution,
    SlaDueTimes,
    Step,
    Triage,
    TriedStep,
)
from servewell.storage import atomic_json, fingerprint, read_events


@pytest.fixture
def no_network(monkeypatch):
    calls = []
    def blocked(*args, **kwargs):
        calls.append(1)
        raise AssertionError("Network forbidden in schema readiness test")
    monkeypatch.setattr(_api_client.BaseApiClient, "request", blocked)
    yield calls
    assert calls == []


@pytest.mark.parametrize("schema", [Triage, Resolution, EscalationPackage, SlaDueTimes, Step, TriedStep, ProbeReply])
def test_every_model_response_schema_converts_in_developer_mode(schema, no_network):
    def check_closed(value):
        if isinstance(value, dict):
            assert "additionalProperties" not in value
            for child in value.values():
                check_closed(child)
        elif isinstance(value, list):
            for child in value:
                check_closed(child)
    check_closed(schema.model_json_schema())
    with genai.Client(api_key="synthetic", enterprise=False) as client:
        converted = _transformers.t_schema(client, schema)
        assert converted is not None


class LegacyResolution(BaseModel):
    sla_due_times: dict[str, str]


def test_converter_gate_rejects_the_old_freeform_schema(no_network):
    with genai.Client(api_key="synthetic", enterprise=False) as client:
        with pytest.raises(ValueError, match="additionalProperties"):
            _transformers.t_schema(client, LegacyResolution)


@pytest.fixture
def offline_real_boundary(settings, monkeypatch, no_network):
    """Real SDK construction, synthetic credential and blocked network only."""
    import servewell.llm as boundary
    monkeypatch.setenv("SERVEWELL_LLM_BACKEND", "real")
    monkeypatch.setattr(boundary, "resolve_key", lambda root: SecretStr("synthetic"))
    path = settings.root / "eval/readiness.json"
    record = json.loads(path.read_text())
    record["key_fingerprint"] = key_fingerprint(SecretStr("synthetic"))
    atomic_json(path, record)
    spec = build_manifest(settings)
    manifest = {"name": "offline-sdk", "spec": spec, "hash": fingerprint(spec)}
    return boundary, manifest


@pytest.mark.parametrize("kind", ["schema", "type", "config"])
def test_presend_failure_is_not_retried_or_claimed_as_http(settings, offline_real_boundary, monkeypatch, kind):
    boundary, manifest = offline_real_boundary
    calls = []
    def adapter(client, **kwargs):
        calls.append(1)
        if kind == "type":
            raise TypeError("synthetic-secret-message")
        return _transformers.t_schema(client, LegacyResolution)
    monkeypatch.setattr(boundary, "generate_content", adapter)
    if kind == "config":
        manifest["spec"]["generation"]["triage_max_output_tokens"] = "not-an-integer"
        manifest["hash"] = fingerprint(manifest["spec"])
    with LLM(settings.root / "presend", manifest, root=settings.root, max_calls=1) as llm:
        with pytest.raises(ModelFailure) as error:
            llm.request("X", "triage", {})
        assert error.value.reason == "llm_request_invalid"
        assert len(llm.reserved) == 1
        with pytest.raises(BudgetExhausted):
            llm.request("Y", "triage", {})
        events = read_events(llm.ledger)
        assert len(events) == 2
        assert events[0]["http_request_planned"] and events[0]["http_request"] is None
        assert events[1]["http_request"] is False and events[1]["http_status"] is None
        assert events[1]["status"] == "llm_request_invalid"
        assert "synthetic-secret-message" not in llm.ledger.read_text()
    assert len(calls) == (0 if kind == "config" else 1)


def test_invalid_received_response_keeps_http200_and_schema_retry(settings, offline_real_boundary, monkeypatch):
    boundary, manifest = offline_real_boundary
    monkeypatch.setattr(boundary, "generate_content", lambda *a, **kw: SimpleNamespace(text="not json", usage_metadata=None))
    with LLM(settings.root / "response", manifest, root=settings.root, max_calls=3, sleeper=lambda seconds: None) as llm:
        with pytest.raises(ModelFailure) as error:
            llm.request("X", "triage", {})
        assert error.value.reason == "llm_schema_invalid" and len(llm.reserved) == 2
        completed = [e for e in read_events(llm.ledger) if e["event"] == "attempt_completed"]
        assert all(e["http_status"] == 200 and e["http_request"] is True for e in completed)


def test_request_invalid_is_unavailable_in_both_outcome_failure_paths():
    triage = Triage(inferred_category="Printers", printer_issue=True, model_route="l1_guided", confidence=.9, rationale="test")
    first = resolve_outcome(None, call1_failure="llm_request_invalid")
    second = resolve_outcome(triage, in_scope=True, top_score=10, call2_failure="llm_request_invalid")
    assert first.precedence_row == "2" and second.precedence_row == "9"
    metrics = routing_metrics([{"gold": "l1_guided", "outcome": outcome.model_dump()} for outcome in (first, second)])
    assert metrics["unavailable"] == 2 and metrics["accuracy"]["numerator"] == 0
    assert metrics["answered"] == 0 and metrics["delivery"]["numerator"] == 0


def test_r1_sla_unknown_missing_and_unavailable_are_distinct():
    from test_phase2_contracts import l2_package, ticket

    from servewell.kb import load_chunks
    from servewell.printer_policy import PrinterPolicy
    from servewell.tools import Tools
    chunks = load_chunks()
    package = l2_package((chunks, PrinterPolicy(chunks)))
    current = ticket()
    def validate(value, sla=None):
        candidate = package.model_copy(update={"sla_due_times": value})
        return validate_package(candidate, current, None, sla or Tools().sla(current), {c.chunk_id: c for c in chunks})
    errors, collect = validate(None)
    assert "missing:sla_due_times" in errors and not any("sla_due_times" in item for item in collect)
    errors, collect = validate(SlaDueTimes())
    assert "missing:sla_due_times.status" in errors
    errors, collect = validate(SlaDueTimes(status="unknown"))
    assert not errors and "collect before handoff: sla_due_times" in collect
    errors, _ = validate(SlaDueTimes(status="available"))
    assert any(error.startswith("missing:sla_due_times.") for error in errors)
    errors, _ = validate(SlaDueTimes(status="SLA unavailable"), {"available": False})
    assert not errors
    errors, _ = validate(SlaDueTimes(status="SLA unavailable"))
    assert "CSV/SOP SLA separation violated" in errors
