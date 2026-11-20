"""Vertex AI platform selection, identity, 429 throttle backoff and non-200 billing."""
import json
from types import SimpleNamespace

import pytest
from google import genai
from google.genai import _transformers
from google.genai.errors import ClientError
from pydantic import SecretStr
from test_r01_fixes import quota_error

from servewell.config import client_options, platform, resolve_key
from servewell.llm import LLM, ModelFailure
from servewell.manifest import build_manifest
from servewell.prompts import Resolution, Triage
from servewell.spend import SpendLedger
from servewell.storage import atomic_json, fingerprint, read_events

VERTEX = {"name": "vertex", "project": "test-project", "location": "global"}


@pytest.fixture
def clean_env(monkeypatch):
    for name in ("GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION",
                 "GOOGLE_API_KEY", "GEMINI_API_KEY", "SERVEWELL_GEMINI_ENV_FILE"):
        monkeypatch.delenv(name, raising=False)


def write_env(root, **values):
    (root / ".env").write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")


def vertex_ready(settings, **extra):
    path = settings.root / "eval/readiness.json"
    record = json.loads(path.read_text()) | {"platform": VERTEX} | extra
    atomic_json(path, record)
    return record


def spec_for(settings, name="vertex"):
    spec = build_manifest(settings)
    return {"name": name, "spec": spec, "hash": fingerprint(spec)}


def test_platform_defaults_to_gemini_api_and_vertex_reads_local_env(settings, clean_env):
    assert platform(settings.root) == {"name": "gemini-api"} and client_options(settings.root) == {"enterprise": False}
    write_env(settings.root, GOOGLE_GENAI_USE_VERTEXAI="true", GOOGLE_CLOUD_PROJECT="test-project",
              GOOGLE_CLOUD_LOCATION="global", GOOGLE_API_KEY="vertex-test-key",
              SERVEWELL_GEMINI_ENV_FILE=str(settings.root / "absent.env"))
    assert platform(settings.root) == VERTEX
    assert client_options(settings.root) == {"enterprise": True}
    assert resolve_key(settings.root).get_secret_value() == "vertex-test-key"  # never the AI Studio source


@pytest.mark.parametrize("values,message", [
    ({"GOOGLE_CLOUD_PROJECT": "p", "GOOGLE_CLOUD_LOCATION": "us-central1"}, "global"),
    ({"GOOGLE_CLOUD_LOCATION": "global"}, "GOOGLE_CLOUD_PROJECT"),
])
def test_vertex_mode_refuses_incomplete_or_regional_config(settings, clean_env, values, message):
    write_env(settings.root, GOOGLE_GENAI_USE_VERTEXAI="true", **values)
    with pytest.raises(ValueError, match=message):
        platform(settings.root)


def test_vertex_mode_without_key_fails_fast(settings, clean_env):
    write_env(settings.root, GOOGLE_GENAI_USE_VERTEXAI="true", GOOGLE_CLOUD_PROJECT="p")
    with pytest.raises(ValueError, match="GOOGLE_API_KEY"):
        resolve_key(settings.root)


def test_developer_api_requires_explicit_key_source(settings, clean_env):
    with pytest.raises(ValueError, match="Gemini key source not configured"):
        resolve_key(settings.root)
    source = settings.root / "developer.env"
    source.write_text("GEMINI_API_KEY=synthetic-developer-key\n", encoding="utf-8")
    write_env(settings.root, SERVEWELL_GEMINI_ENV_FILE=source.as_posix())
    assert resolve_key(settings.root).get_secret_value() == "synthetic-developer-key"


def test_platform_is_manifest_identity_only_when_recorded(settings):
    before = build_manifest(settings)
    assert "platform" not in before
    vertex_ready(settings)
    after = build_manifest(settings)
    assert after["platform"] == VERTEX and fingerprint(after) != fingerprint(before)


def test_call_schemas_convert_for_vertex(clean_env):
    with genai.Client(api_key="synthetic", enterprise=True) as client:
        for schema in (Triage, Resolution):
            assert _transformers.t_schema(client, schema) is not None


def answer(*args):
    return {"inferred_category": "Printers", "printer_issue": True, "model_route": "l1_guided",
            "confidence": .8, "rationale": "fake"}


def throttle():
    return ClientError(429, {"error": {"code": 429, "message": "Resource exhausted", "status": "RESOURCE_EXHAUSTED"}})


def test_vertex_throttle_backs_off_without_spending_ticket_ceiling(settings):
    vertex_ready(settings)
    run, calls, waits = settings.root / "outputs/eval/throttle", [], []
    def transport(stage, *args):
        calls.append(stage)
        if len(calls) <= 2:
            raise throttle()
        if len(calls) == 3:
            raise TimeoutError()
        return answer() if stage == "triage" else {"steps": []}
    with LLM(run, spec_for(settings), root=settings.root, max_calls=10, evaluation=True,
             transport=transport, sleeper=waits.append) as llm:
        llm.request("X", "triage", {})          # 429, 429, timeout, retry ok
        llm.request("X", "resolution", {})      # still allowed: throttles did not use the ceiling
        assert len(llm.reserved) == 5 and len(llm._billable("X")) == 3
    assert waits == [2, 4]
    completed = [e for e in read_events(run / "requests.jsonl") if e["event"] == "attempt_completed"]
    assert [e["throttled"] for e in completed] == [True, True, False, False, False]
    assert len({e["attempt"] for e in completed}) == 5


def test_vertex_throttle_counts_against_max_calls(settings):
    vertex_ready(settings)
    with LLM(settings.root / "outputs/eval/budget", spec_for(settings), root=settings.root, max_calls=2,
             evaluation=True, transport=lambda *a: (_ for _ in ()).throw(throttle()), sleeper=lambda s: None) as llm:
        with pytest.raises(ModelFailure, match="budget_exhausted"):
            llm.request("X", "triage", {})
        assert len(llm.reserved) == 2


def test_vertex_throttle_gives_up_after_schedule(settings):
    vertex_ready(settings)
    waits = []
    with LLM(settings.root / "outputs/eval/stop", spec_for(settings), root=settings.root, max_calls=20,
             evaluation=True, transport=lambda *a: (_ for _ in ()).throw(throttle()), sleeper=waits.append) as llm:
        with pytest.raises(ModelFailure) as stop:
            llm.request("X", "triage", {})
        assert stop.value.reason == "llm_quota" and stop.value.exit_code == 3
        assert len(llm.reserved) == 6 and not llm._billable("X")
    assert waits == [2, 4, 8, 16, 32]
    with LLM(settings.root / "outputs/live/stop", spec_for(settings), root=settings.root, max_calls=20,
             transport=lambda *a: (_ for _ in ()).throw(throttle()), sleeper=waits.append) as llm:
        with pytest.raises(ModelFailure) as live:
            llm.request("Y", "triage", {})
        assert live.value.exit_code == 0 and len(llm.reserved) == 3


def test_vertex_per_day_quota_still_stops_and_gemini_api_unchanged(settings):
    def per_day(*args): raise quota_error("PerDay")
    with LLM(settings.root / "outputs/eval/free", spec_for(settings), root=settings.root, max_calls=5,
             evaluation=True, transport=lambda *a: (_ for _ in ()).throw(throttle())) as llm:
        with pytest.raises(ModelFailure) as free:
            llm.request("X", "triage", {})
        assert free.value.quota["quota_class"] == "unclassified" and len(llm.reserved) == 1
    vertex_ready(settings)
    with LLM(settings.root / "outputs/eval/day", spec_for(settings), root=settings.root, max_calls=5,
             evaluation=True, transport=per_day) as llm:
        with pytest.raises(ModelFailure) as day:
            llm.request("X", "triage", {})
        assert day.value.quota["quota_class"] == "per_day" and len(llm.reserved) == 1


def test_vertex_429_is_unbilled_but_other_4xx_stay_fail_safe(settings, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", VERTEX["project"])
    ready = vertex_ready(settings, tier="paid", model="gemini-3.6-flash", spend_cap_usd=9,
                         price_per_million={"input": .75, "output": 3.75},
                         pricing_source="https://cloud.google.com/vertex-ai/generative-ai/pricing",
                         pricing_checked_at="2026-11-13")
    ledger = SpendLedger(settings.root, ready)
    def charge(status, ledger):
        rid = ledger.reserve(model="gemini-3.6-flash", run_id="r", stage="triage", system="", content="x" * 400,
                             max_output_tokens=1000)
        ledger.complete(rid, usage={}, http_status=status)
        return [e for e in read_events(ledger.path) if e.get("reservation_id") == rid]
    reserved, completed = charge(429, ledger)
    assert reserved["platform"] == "vertex"
    assert completed["billing_basis"] == "unbilled_vertex_non200" and float(completed["charged_usd"]) == 0
    _, forbidden = charge(403, ledger)
    assert forbidden["billing_basis"] == "reserved_worst_case" and float(forbidden["charged_usd"]) > 0
    ready.pop("platform")
    _, studio = charge(429, SpendLedger(settings.root, ready))
    assert studio["billing_basis"] == "reserved_worst_case"


def test_thinking_level_is_identity_reserves_output_and_reaches_sdk(settings, monkeypatch):
    import servewell.llm as boundary
    base = build_manifest(settings)
    ready = vertex_ready(settings, thinking_level="low", thinking_output_reserve=4096)
    spec = build_manifest(settings)
    assert spec["generation"]["thinking_level"] == "low" and fingerprint(spec) != fingerprint(base)
    assert spec["generation"]["triage_max_output_tokens"] == base["generation"]["triage_max_output_tokens"] + 4096
    assert spec["generation"]["resolution_max_output_tokens"] == base["generation"]["resolution_max_output_tokens"] + 4096
    monkeypatch.setenv("SERVEWELL_LLM_BACKEND", "real")
    monkeypatch.setattr(boundary, "platform", lambda root: VERTEX)
    monkeypatch.setattr(boundary, "client_options", lambda root: {"enterprise": True})
    monkeypatch.setattr(boundary, "resolve_key", lambda root: SecretStr("synthetic"))
    monkeypatch.setattr(boundary, "key_fingerprint", lambda key: ready["key_fingerprint"])
    calls = []
    class Client:
        def __init__(self, **kwargs):
            calls.append(kwargs)
            self.models = self
        def close(self): pass
        def generate_content(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(text=json.dumps(answer()), usage_metadata=None)
    monkeypatch.setattr(boundary.genai, "Client", Client)
    manifest = {"name": "level", "spec": build_manifest(settings)}
    manifest["hash"] = fingerprint(manifest["spec"])
    with LLM(settings.root / "outputs/runs/level", manifest, root=settings.root, max_calls=2) as llm:
        llm.request("X", "triage", {})
    assert calls[0]["enterprise"] is True
    config = calls[1]["config"]
    assert str(config.thinking_config.thinking_level).upper().endswith("LOW")
    assert config.thinking_config.thinking_budget is None and config.max_output_tokens == 2048 + 4096


@pytest.mark.parametrize("extra", [{"thinking_level": "turbo", "thinking_output_reserve": 10},
                                   {"thinking_level": "low"},
                                   {"thinking_level": "low", "thinking_output_reserve": 10, "thinking_budget": 5}])
def test_thinking_level_readiness_refuses_invalid(settings, extra):
    from servewell.manifest import readiness
    vertex_ready(settings, **extra)
    with pytest.raises(ValueError, match="thinking"):
        readiness(settings.root)


def test_mixed_daily_and_minute_quota_stops_on_vertex_without_backoff(settings):
    vertex_ready(settings)
    detail = {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [
        {"quotaMetric": "aiplatform.googleapis.com/generate_content_requests", "quotaId": "GenerateRequestsPerDayPerProjectPerModel"},
        {"quotaMetric": "aiplatform.googleapis.com/generate_content_requests", "quotaId": "GenerateRequestsPerMinutePerProjectPerModel"}]}
    mixed = ClientError(429, {"error": {"code": 429, "message": "synthetic", "details": [detail]}})
    waits = []
    with LLM(settings.root / "outputs/eval/mixed", spec_for(settings), root=settings.root, max_calls=10,
             evaluation=True, transport=lambda *a: (_ for _ in ()).throw(mixed), sleeper=waits.append) as llm:
        with pytest.raises(ModelFailure) as stop:
            llm.request("X", "triage", {})
        assert stop.value.exit_code == 3 and len(llm.reserved) == 1 and not waits
    completed = [e for e in read_events(settings.root / "outputs/eval/mixed/requests.jsonl") if e["event"] == "attempt_completed"]
    assert completed[0]["throttled"] is False


def test_unbilled_429_follows_the_reservation_platform_not_the_settling_ledger(settings, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", VERTEX["project"])
    paid = dict(tier="paid", model="gemini-3.6-flash", spend_cap_usd=9, price_per_million={"input": .75, "output": 3.75},
                pricing_source="https://cloud.google.com/vertex-ai/generative-ai/pricing", pricing_checked_at="2026-11-13")
    vertex = vertex_ready(settings, **paid)
    studio = {k: v for k, v in vertex.items() if k != "platform"}
    def settle(reserve_ready, complete_ready):
        rid = SpendLedger(settings.root, reserve_ready).reserve(model="gemini-3.6-flash", run_id="x", stage="triage",
            system="", content="x" * 400, max_output_tokens=1000)
        SpendLedger(settings.root, complete_ready).complete(rid, usage={}, http_status=429)
        return [e for e in read_events(settings.root / "outputs/spend/ledger.jsonl") if e.get("reservation_id") == rid][-1]
    assert settle(studio, vertex)["billing_basis"] == "reserved_worst_case"
    assert settle(vertex, studio)["billing_basis"] == "unbilled_vertex_non200"


def test_developer_api_endpoint_is_pinned_against_ambient_enterprise_flag(settings, clean_env, monkeypatch):
    import google.auth
    monkeypatch.setenv("GOOGLE_GENAI_USE_ENTERPRISE", "true")
    monkeypatch.setattr(google.auth, "default", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ADC used")))
    with genai.Client(api_key="synthetic", **client_options(settings.root)) as client:
        assert client.vertexai is False


@pytest.mark.parametrize("reserve", [None, 0, True, "4096"])
def test_settings_only_thinking_level_requires_valid_reserve(settings, reserve):
    from dataclasses import replace
    if reserve is not None:
        vertex_ready(settings, thinking_output_reserve=reserve)
    with pytest.raises(ValueError, match="thinking_output_reserve"):
        build_manifest(replace(settings, thinking_level="low"))
