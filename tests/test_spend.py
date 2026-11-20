"""Paid accounting with synthetic credentials, prices, transports and state only."""
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from pydantic import SecretStr
from test_phase2_llm import answer

from servewell.manifest import build_manifest, readiness
from servewell.spend import SpendLedger
from servewell.storage import append_event, atomic_json, fingerprint, read_events


@pytest.fixture
def paid(settings, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-project")
    path = settings.root / "eval/readiness.json"
    record = json.loads(path.read_text())
    record.update(tier="paid", model="gemini-3.6-flash", spend_cap_usd=10,
                  price_per_million={"input": .75, "output": 3.75},
                  pricing_source="https://aistudio.google.com/docs/pricing", pricing_checked_at="2026-11-13",
                  thinking_budget=1024)
    atomic_json(path, record)
    return settings, record


def test_spend_project_uses_validated_vertex_readiness_then_local_settings(paid, monkeypatch):
    settings, record = paid
    (settings.root / ".env").write_text("GOOGLE_CLOUD_PROJECT=file-project\n", encoding="utf-8")
    assert SpendLedger(settings.root, readiness(settings.root)).project_id == "test-project"
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT")
    assert SpendLedger(settings.root, readiness(settings.root)).project_id == "file-project"
    record["platform"] = {"name": "vertex", "project": "vertex-project", "location": "global"}
    atomic_json(settings.root / "eval/readiness.json", record)
    assert SpendLedger(settings.root, readiness(settings.root)).project_id == "vertex-project"


def test_spend_ledger_rejects_events_for_another_project(paid):
    settings, ready = paid
    ledger = SpendLedger(settings.root, ready)
    append_event(ledger.path, {"event": "spend_reserved", "reservation_id": "other",
                              "project_id": "other-project", "reserved_usd": "0"})
    before = ledger.path.read_bytes()
    with pytest.raises(ValueError, match="Spend ledger project mismatch"):
        ledger.report()
    with pytest.raises(ValueError, match="Spend ledger project mismatch"):
        ledger.reserve(model=ready["model"], run_id="x", stage="triage", system="", content="", max_output_tokens=1)
    assert ledger.path.read_bytes() == before


@pytest.mark.parametrize("field,value", [("spend_cap_usd", None), ("spend_cap_usd", 0), ("spend_cap_usd", 11),
    ("spend_cap_usd", float("nan")), ("price_per_million", None), ("price_per_million", {"input": 1}),
    ("price_per_million", {"input": -1, "output": 1}), ("pricing_source", ""),
    ("pricing_source", "not-a-url"), ("pricing_checked_at", "not-a-date"),
    ("thinking_budget", -1), ("thinking_budget", True)])
def test_paid_readiness_refuses_invalid(paid, field, value):
    settings, ready = paid
    ready[field] = value
    atomic_json(settings.root / "eval/readiness.json", ready)
    with pytest.raises(ValueError):
        readiness(settings.root)


def test_paid_identity_and_free_shape(paid):
    settings, ready = paid
    spec = build_manifest(settings)
    assert spec["billing"]["tier"] == "paid" and spec["billing"]["spend_cap_usd"] == 10
    assert spec["generation"]["thinking_budget"] == 1024
    assert spec["generation"]["triage_max_output_tokens"] == 2048 + 1024
    free = deepcopy(ready)
    free["tier"] = "free"
    free.pop("thinking_budget")
    atomic_json(settings.root / "eval/readiness.json", free)
    free_spec = build_manifest(settings)
    assert "billing" not in free_spec and "thinking_budget" not in free_spec["generation"]
    assert "thinking_budget" not in free_spec["settings"]
    assert free_spec["generation"]["triage_max_output_tokens"] == 2048


def test_shared_reservations_settlement_and_resume(paid):
    from servewell.spend import SpendCapReached, SpendLedger
    settings, ready = paid
    ready["spend_cap_usd"] = .01
    ledger = SpendLedger(settings.root, ready)
    first = ledger.reserve(model=ready["model"], run_id="one", stage="triage", system="", content="", max_output_tokens=2000)
    with pytest.raises(SpendCapReached):
        SpendLedger(settings.root, ready).reserve(model=ready["model"], run_id="two", stage="triage", system="", content="", max_output_tokens=2000)
    assert ledger.report()["reserved_uncompleted_usd"] == pytest.approx(.0075)
    ledger.complete(first, usage={"prompt_token_count": 1000, "candidates_token_count": 100, "thoughts_token_count": 100}, http_status=200)
    ledger.complete(first, usage={}, http_status=200)  # settlement is idempotent
    report = SpendLedger(settings.root, ready).report()
    assert report["charged_usd"] == pytest.approx(.0015) and report["reserved_uncompleted_usd"] == 0
    assert report["request_count"] == report["completed_request_count"] == 1
    second = ledger.reserve(model=ready["model"], run_id="two", stage="resolution", system="", content="", max_output_tokens=2000)
    assert second != first and ledger.report()["request_count"] == 2


@pytest.mark.parametrize("status,expected,assumption", [(200, .00375, "reserved_worst_case"),
    (None, .00375, "reserved_worst_case"), (400, .00375, "reserved_worst_case"),
    (503, 0, "unbilled_assumed"), (504, 0, "unbilled_assumed")])
def test_missing_usage_failsafe_and_explicit_5xx_assumption(paid, status, expected, assumption):
    from servewell.spend import SpendLedger
    settings, ready = paid
    ledger = SpendLedger(settings.root, ready)
    reservation = ledger.reserve(model=ready["model"], run_id="missing", stage="triage", system="", content="", max_output_tokens=1000)
    ledger.complete(reservation, usage={}, http_status=status)
    assert ledger.report()["charged_usd"] == pytest.approx(expected)
    assert read_events(ledger.path)[-1]["billing_basis"] == assumption


def install_fake_sdk(paid, monkeypatch, usage=None):
    import servewell.llm as boundary
    _settings, ready = paid
    monkeypatch.setenv("SERVEWELL_LLM_BACKEND", "real")
    monkeypatch.setattr(boundary, "resolve_key", lambda root: SecretStr("synthetic"))
    monkeypatch.setattr(boundary, "key_fingerprint", lambda key: ready["key_fingerprint"])
    calls = []
    class Client:
        def __init__(self, **kwargs): self.models = self
        def close(self): pass
        def generate_content(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(text=json.dumps(answer()), usage_metadata=SimpleNamespace(model_dump=lambda **kw: usage) if usage is not None else None)
    monkeypatch.setattr(boundary.genai, "Client", Client)
    return boundary, calls


def test_cap_refuses_before_transport_and_sdk_thinking_reaches_boundary(paid, monkeypatch):
    from servewell.llm import LLM, ModelFailure
    settings, ready = paid
    _boundary, calls = install_fake_sdk(paid, monkeypatch, {"prompt_token_count": 100, "candidates_token_count": 10, "thoughts_token_count": 30})
    spec = build_manifest(settings)
    manifest = {"name": "paid", "spec": spec, "hash": fingerprint(spec)}
    with LLM(settings.root / "outputs/runs/paid", manifest, root=settings.root, max_calls=10) as llm:
        llm.request("X", "triage", {})
    assert calls[0]["config"].thinking_config.thinking_budget == 1024
    assert calls[0]["config"].max_output_tokens == 3072
    ready["spend_cap_usd"] = .00001
    atomic_json(settings.root / "eval/readiness.json", ready)
    spec = build_manifest(settings)
    manifest = {"name": "capped", "spec": spec, "hash": fingerprint(spec)}
    with LLM(settings.root / "outputs/runs/capped", manifest, root=settings.root, max_calls=10) as llm:
        with pytest.raises(ModelFailure) as error:
            llm.request("Y", "triage", {})
        assert error.value.reason == "spend_cap_reached" and error.value.exit_code == 5
        assert llm.reserved == []
    assert len(calls) == 1


def test_probe_reserves_and_settles_same_ledger(paid, monkeypatch):
    import servewell.probe as probe
    from servewell.probe import probe_models
    from servewell.spend import SpendLedger
    settings, ready = paid
    monkeypatch.setattr(probe, "resolve_key", lambda *a: SecretStr("synthetic"))
    monkeypatch.setattr(probe, "key_fingerprint", lambda key: ready["key_fingerprint"])
    class Client:
        def __init__(self, **kw): self.models = self
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def list(self): return []
        def generate_content(self, **kw):
            assert SpendLedger(settings.root, ready).report()["reserved_uncompleted_usd"] > 0
            return SimpleNamespace(text='{"ok":true}', usage_metadata=SimpleNamespace(model_dump=lambda **kw: {"prompt_token_count": 100, "candidates_token_count": 2, "thoughts_token_count": 5}))
    probe_models(Client, models=[ready["model"]], root=settings.root)
    report = SpendLedger(settings.root, ready).report()
    assert report["request_count"] == report["completed_request_count"] == 1
    assert report["charged_usd"] == pytest.approx((100*.75+7*3.75)/1e6)


def test_estimate_stage_arithmetic(paid):
    from servewell.evaluation.spend_estimate import estimate
    from servewell.storage import append_event
    settings, ready = paid
    path = settings.root / "outputs/eval/measured/requests.jsonl"
    for stage, prompt, candidates in (("triage", 1000, 100), ("resolution", 2000, 200)):
        append_event(path, {"event": "attempt_completed", "stage": stage, "status": "ok", "usage": {"prompt_token_count": prompt, "candidates_token_count": candidates, "thoughts_token_count": 0}})
    result = estimate(settings, run_kind="dev-snapshot", model=ready["model"], thinking=1000, from_runs=["measured"])
    expected = (66*(1000*.75+1100*3.75)+8*(2000*.75+1200*3.75))/1e6
    assert result["expected_usd"] == pytest.approx(expected)
    assert result["worst_case_usd"] >= result["expected_usd"]
    assert result["stage_counts"] == {"triage": 66, "resolution": 8}


def test_frozen_v4_free_identity_only_source_hash_changes(settings, monkeypatch):
    import servewell.manifest as manifest
    from servewell.config import ROOT
    original = json.loads((ROOT / "eval/manifests/frozen-v4-final.json").read_text())
    current = manifest.build_manifest(settings, backend=original["spec"]["backend"])
    # v6 deliberately changes guard/render/policy/prompt/schema identity; billing stays absent.
    assert "billing" not in current and "thinking_budget" not in current["settings"]
    assert current["prompts_version"] == "servewell-v3"
    assert {"guard", "render"} <= current.keys()
    # Old-file identity stays byte-for-byte intact. With its expected source hash,
    # strict load_frozen is valid; actual changed source is still refused.
    atomic_json(settings.root / "eval/manifests/v4.json", original)
    monkeypatch.setenv("SERVEWELL_LLM_BACKEND", original["spec"]["backend"])
    with pytest.raises(ValueError, match="source/configuration"):
        manifest.load_frozen("v4", settings)
    monkeypatch.setattr(manifest, "source_hash", lambda: original["spec"]["source_sha256"])
    with pytest.raises(ValueError, match="source/configuration"):
        manifest.load_frozen("v4", settings)  # matching source alone cannot bypass new guard/schema identity


def test_paid_lock_and_interrupted_attempt_conserve_budget(paid, monkeypatch):
    from servewell.llm import LLM
    from servewell.spend import SpendLedger
    from servewell.storage import FileLock
    settings, ready = paid
    _, calls = install_fake_sdk(paid, monkeypatch)
    ledger = SpendLedger(settings.root, ready)
    with FileLock(ledger.lock_path):
        with pytest.raises(ValueError, match="live process"):
            ledger.reserve(model=ready["model"], run_id="locked", stage="triage", system="", content="", max_output_tokens=1)
    spec = build_manifest(settings)
    manifest = {"name": "crash", "spec": spec, "hash": fingerprint(spec)}
    def crash(record): raise KeyboardInterrupt("offline kill point")
    with LLM(settings.root / "outputs/runs/crash", manifest, root=settings.root, max_calls=2, after_reserved=crash) as llm:
        with pytest.raises(KeyboardInterrupt):
            llm.request("X", "triage", {})
    assert calls == []
    report = SpendLedger(settings.root, ready).report()
    assert report["request_count"] == 1 and report["completed_request_count"] == 0
    assert report["reserved_uncompleted_usd"] > 0 and report["charged_usd"] == 0


def test_5xx_with_usage_is_charged_and_corruption_fails_closed(paid):
    from servewell.spend import SpendLedger
    settings, ready = paid
    ledger = SpendLedger(settings.root, ready)
    rid = ledger.reserve(model=ready["model"], run_id="503", stage="triage", system="", content="", max_output_tokens=1000)
    ledger.complete(rid, usage={"prompt_token_count": 1000, "candidates_token_count": 100, "thoughts_token_count": 0}, http_status=503)
    assert ledger.report()["charged_usd"] == pytest.approx(.001125)
    with ledger.path.open('a', encoding='utf-8') as stream:
        stream.write('{broken\n')
    with pytest.raises(ValueError):
        ledger.report()


def test_probe_cap_refusal_closes_client_and_calls_no_generation(paid, monkeypatch):
    import servewell.probe as probe
    from servewell.spend import SpendCapReached
    settings, ready = paid
    ready["spend_cap_usd"] = .00001
    atomic_json(settings.root / "eval/readiness.json", ready)
    monkeypatch.setattr(probe, "resolve_key", lambda *a: SecretStr("synthetic"))
    monkeypatch.setattr(probe, "key_fingerprint", lambda k: ready["key_fingerprint"])
    calls = []
    class Client:
        def __init__(self, **kw): self.models = self
        def __enter__(self): return self
        def __exit__(self, *a): calls.append("closed")
        def list(self): return []
        def generate_content(self, **kw): calls.append("HTTP forbidden")
    with pytest.raises(SpendCapReached):
        probe.probe_models(Client, models=[ready["model"]], root=settings.root)
    assert calls == ["closed"]


def test_estimate_and_spend_cli_offline(paid, monkeypatch, capsys):
    import sys

    import servewell.runtime_cli  # noqa: F401 - preload before replacing Settings
    from servewell.cli import main
    settings, ready = paid
    for stage in ("triage", "resolution"):
        append_event(settings.root / "outputs/runs/measured/requests.jsonl", {"event": "attempt_completed", "stage": stage, "status": "ok", "usage": {"prompt_token_count": 2000, "candidates_token_count": 100}})
    monkeypatch.setattr("servewell.config.Settings", lambda: settings)
    for argv in (["spend"], ["spend", "estimate", "--run-kind", "frozen", "--model", ready["model"], "--thinking", "1024", "--from-run", "measured"]):
        monkeypatch.setattr(sys, "argv", ["servewell", *argv])
        main()
        report = json.loads(capsys.readouterr().out)
        if "stage_counts" in report:
            assert report["stage_counts"] == {"triage": 308, "resolution": 52}
        else:
            assert report["charged_usd"] == 0 and report["remaining_usd"] == 10


def test_spend_cli_without_readiness_is_unavailable(settings, monkeypatch, capsys):
    import sys

    import servewell.runtime_cli  # noqa: F401 - preload before replacing Settings
    from servewell.cli import main
    (settings.root / "eval/readiness.json").unlink()
    monkeypatch.setattr("servewell.config.Settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["servewell", "spend"])
    main()
    assert json.loads(capsys.readouterr().out)["status"] == "unavailable"
    assert not (settings.root / "outputs/spend").exists()


def test_spend_stop_is_resumable_unavailable(paid, monkeypatch):
    from servewell.evaluation.report import recompute
    from servewell.evaluation.runner import execute
    from servewell.spend import SpendLedger
    settings, ready = paid
    ready["spend_cap_usd"] = .05
    atomic_json(settings.root / "eval/readiness.json", ready)
    install_fake_sdk(paid, monkeypatch, {"prompt_token_count": 100, "candidates_token_count": 10, "thoughts_token_count": 0})
    spec = build_manifest(settings)
    manifest = {"name": "resume-spend", "spec": spec, "hash": fingerprint(spec)}
    ledger = SpendLedger(settings.root, ready)
    rid = ledger.reserve(model=ready["model"], run_id="in-flight", stage="triage", system="", content="", max_output_tokens=13000)
    jobs = [{"ticket_id": "INC-00001", "task": "fresh", "gold": "l1_guided", "gold_docs": [], "baseline_history_route": "l1_guided", "pilot": False, "terminal_status": False}]
    first = execute(jobs, manifest, run_id="resume-spend", max_calls=10, settings=settings, kind="routing-dev")
    assert first["exit_code"] == 5 and first["completed"] == first["reserved_attempts"] == 0
    report = recompute("resume-spend", settings.root)
    assert report["pending_tickets"] == 1
    ledger.complete(rid, usage={"prompt_token_count": 0, "candidates_token_count": 0}, http_status=200)
    second = execute(jobs, manifest, run_id="resume-spend", max_calls=10, settings=settings, kind="routing-dev")
    assert second["completed"] == 1 and second["exit_code"] == 0


def test_paid_runs_accumulate_and_cache_adds_no_charge(paid, monkeypatch):
    from servewell.llm import LLM
    from servewell.spend import SpendLedger
    settings, ready = paid
    _, calls = install_fake_sdk(paid, monkeypatch, {"prompt_token_count": 100, "candidates_token_count": 10, "thoughts_token_count": 30})
    spec = build_manifest(settings)
    manifest = {"name": "shared", "spec": spec, "hash": fingerprint(spec)}
    for name, nonce in (("a", 1), ("b", 2), ("cache", 2)):
        with LLM(settings.root / "outputs/runs" / name, manifest, root=settings.root, max_calls=1) as llm:
            llm.request("X", "triage", {"nonce": nonce})
    report = SpendLedger(settings.root, ready).report()
    assert len(calls) == report["request_count"] == 2
    assert set(report["per_run"]) == {"a", "b"}
    assert report["actual_spend_usd"] == pytest.approx(2*(100*.75+40*3.75)/1e6)


def test_probe_cap_exit_code_is_not_redacted_as_generic_failure(monkeypatch, capsys):
    import sys

    import servewell.probe
    from servewell.cli import main
    from servewell.spend import SpendCapReached
    monkeypatch.setattr(servewell.probe, "probe_models", lambda **kw: (_ for _ in ()).throw(SpendCapReached()))
    monkeypatch.setattr(sys, "argv", ["servewell", "probe-model", "--model", "synthetic"])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 5
    assert json.loads(capsys.readouterr().out) == {"exit_code": 5, "stop_reason": "spend_cap_reached"}


def test_estimate_worst_case_arithmetic(paid):
    from servewell.evaluation.spend_estimate import estimate
    from servewell.storage import append_event
    settings, ready = paid
    path = settings.root / "outputs/eval/measured/requests.jsonl"
    for stage, prompt, candidates in (("triage", 1000, 100), ("resolution", 2000, 200)):
        append_event(path, {"event": "attempt_completed", "stage": stage, "status": "ok", "usage": {"prompt_token_count": prompt, "candidates_token_count": candidates}})
    report = estimate(settings, run_kind="dev-snapshot", model=ready["model"], thinking=1000, from_runs=["measured"])
    triage_cost = (1200*.75+3048*3.75)/1e6
    resolution_cost = (2400*.75+5096*3.75)/1e6
    expected = 66*triage_cost+8*resolution_cost+58*triage_cost+8*resolution_cost
    assert report["worst_case_usd"] == pytest.approx(expected)


def test_atomic_contenders_never_exceed_cap(paid):
    from concurrent.futures import ThreadPoolExecutor

    from servewell.spend import SpendCapReached, SpendLedger
    settings, ready = paid
    ready["spend_cap_usd"] = .0075
    def reserve(index):
        try:
            return SpendLedger(settings.root, ready).reserve(model=ready["model"], run_id=str(index), stage="triage", system="", content="", max_output_tokens=2000)
        except (SpendCapReached, ValueError):
            return None  # a live writer lock also refuses safely
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(reserve, (1, 2)))
    assert sum(r is not None for r in results) == 1
    report = SpendLedger(settings.root, ready).report()
    assert report["remaining_usd"] == 0 and report["request_count"] == 1
