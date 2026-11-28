"""Paid accounting with synthetic credentials, prices, transports and state only."""
import json
import sys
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
    record.update(tier="paid", model="gemini-3.6-flash",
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


@pytest.mark.parametrize("field,value", [("price_per_million", None), ("price_per_million", {"input": 1}),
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
    assert spec["billing"] == {key: ready[key] for key in ("tier", "price_per_million", "pricing_source", "pricing_checked_at")}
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


@pytest.mark.parametrize("legacy_cap", [None, 0, .00001, 100, "retired"])
def test_legacy_cap_does_not_affect_billing_identity(paid, legacy_cap):
    settings, ready = paid
    spec = build_manifest(settings)
    atomic_json(settings.root / "eval/readiness.json", {**ready, "spend_cap_usd": legacy_cap})
    assert build_manifest(settings) == spec


def test_shared_reservations_settlement_and_resume(paid):
    settings, ready = paid
    ready["spend_cap_usd"] = .01
    ledger = SpendLedger(settings.root, ready)
    first = ledger.reserve(model=ready["model"], run_id="one", stage="triage", system="", content="", max_output_tokens=2000)
    second = SpendLedger(settings.root, ready).reserve(model=ready["model"], run_id="two", stage="triage",
        system="", content="", max_output_tokens=2000)
    assert ledger.report()["reserved_uncompleted_usd"] == pytest.approx(.015)
    ledger.complete(first, usage={"prompt_token_count": 1000, "candidates_token_count": 100, "thoughts_token_count": 100}, http_status=200)
    ledger.complete(first, usage={}, http_status=200)  # settlement is idempotent
    report = SpendLedger(settings.root, ready).report()
    assert report["charged_usd"] == pytest.approx(.0015)
    assert report["reserved_uncompleted_usd"] == pytest.approx(.0075)
    assert report["request_count"] == 2 and report["completed_request_count"] == 1
    assert second != first and report["per_run"]["two"]["reserved_uncompleted_usd"] == pytest.approx(.0075)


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


def install_fake_sdk(paid, monkeypatch, usage=None, respond=answer):
    import servewell.llm as boundary
    _settings, ready = paid
    monkeypatch.setenv("SERVEWELL_LLM_BACKEND", "real")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false")
    monkeypatch.setattr(boundary, "resolve_key", lambda root: SecretStr("synthetic"))
    monkeypatch.setattr(boundary, "key_fingerprint", lambda key: ready["key_fingerprint"])
    calls = []
    class Client:
        def __init__(self, **kwargs): self.models = self
        def close(self): pass
        def generate_content(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(text=json.dumps(respond()), usage_metadata=SimpleNamespace(model_dump=lambda **kw: usage) if usage is not None else None)
    monkeypatch.setattr(boundary.genai, "Client", Client)
    return boundary, calls


def test_sdk_thinking_reaches_boundary(paid, monkeypatch):
    from servewell.llm import LLM
    settings, ready = paid
    _boundary, calls = install_fake_sdk(paid, monkeypatch, {"prompt_token_count": 100, "candidates_token_count": 10, "thoughts_token_count": 30})
    spec = build_manifest(settings)
    manifest = {"name": "paid", "spec": spec, "hash": fingerprint(spec)}
    with LLM(settings.root / "outputs/runs/paid", manifest, root=settings.root, max_calls=10) as llm:
        llm.request("X", "triage", {})
    assert calls[0]["config"].thinking_config.thinking_budget == 1024
    assert calls[0]["config"].max_output_tokens == 3072
    assert len(calls) == 1


def test_probe_reserves_and_settles_same_ledger(paid, monkeypatch):
    import servewell.probe as probe
    from servewell.probe import probe_models
    from servewell.spend import SpendLedger
    settings, ready = paid
    ready["spend_cap_usd"] = .00001
    atomic_json(settings.root / "eval/readiness.json", ready)
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false")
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


def test_paid_lock_and_interrupted_attempt_preserve_accounting(paid, monkeypatch):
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


def test_estimate_and_spend_cli_offline(paid, monkeypatch, capsys):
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
            assert "scenario_fits_remaining_cap" not in report
        else:
            assert report["charged_usd"] == 0 and report["application_spend_policy"] == "uncapped"
        assert "remaining_usd" not in report and "spend_cap_usd" not in report


def test_spend_cli_without_readiness_is_unavailable(settings, monkeypatch, capsys):
    import servewell.runtime_cli  # noqa: F401 - preload before replacing Settings
    from servewell.cli import main
    (settings.root / "eval/readiness.json").unlink()
    monkeypatch.setattr("servewell.config.Settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["servewell", "spend"])
    main()
    assert json.loads(capsys.readouterr().out)["status"] == "unavailable"
    assert not (settings.root / "outputs/spend").exists()


def test_unseen_cli_reaches_provider_with_exhausted_legacy_cap(paid, seed_legacy_spend, monkeypatch, capsys):
    from servewell.cli import main

    settings, ready = paid
    ready["spend_cap_usd"] = 9
    atomic_json(settings.root / "eval/readiness.json", ready)
    original = seed_legacy_spend(ready, project="test-project", platform="gemini-api")
    usage = {"prompt_token_count": 100, "candidates_token_count": 10, "thoughts_token_count": 30}
    _, calls = install_fake_sdk(paid, monkeypatch, usage,
        respond=lambda: {**answer(), "printer_issue": False, "inferred_category": "POS"})
    monkeypatch.setattr("servewell.runtime_cli.Settings", lambda: settings)
    description = "The POS froze while closing the first order at the west counter."
    monkeypatch.setattr(sys, "argv", ["servewell", "run", "--text", description,
        "--store", "SW-0007", "--category", "POS", "--priority", "P2", "--run-id", "uncapped-cli"])
    main()
    result = json.loads(capsys.readouterr().out)
    assert result["ticket_id"].startswith("NEW-") and result["exit_code"] == 0
    assert result["outcome"]["disposition"] == "triage_only_out_of_scope"
    assert len(calls) == 1 and description in calls[0]["contents"]

    ledger = SpendLedger(settings.root, ready)
    assert ledger.path.read_bytes().startswith(original)
    report = ledger.report()
    assert report["request_count"] == 3 and report["completed_request_count"] == 2
    assert report["reserved_uncompleted_usd"] == pytest.approx(.01)
    actual = (100*.75 + 40*3.75)/1e6
    assert report["actual_spend_usd"] == report["per_run"]["uncapped-cli"]["actual_spend_usd"] == pytest.approx(actual)
    assert report["charged_usd"] == pytest.approx(12 + actual)
    assert "spend_cap_usd" not in read_events(ledger.path)[-2]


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


def test_concurrent_writer_can_retry_without_losing_reservations(paid, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    import servewell.spend as spend

    settings, ready = paid
    ready["spend_cap_usd"] = .0075
    ledger = SpendLedger(settings.root, ready)
    entered, release = Event(), Event()

    def pause_first_append(path, event):
        if event.get("run_id") == "one":
            entered.set()
            assert release.wait(5)
        append_event(path, event)

    def reserve(run_id):
        return SpendLedger(settings.root, ready).reserve(model=ready["model"], run_id=run_id,
            stage="triage", system="", content="", max_output_tokens=2000)

    monkeypatch.setattr(spend, "append_event", pause_first_append)
    with ThreadPoolExecutor() as pool:
        first = pool.submit(reserve, "one")
        try:
            assert entered.wait(5)
            with pytest.raises(ValueError, match="held by a live process"):
                reserve("two")
        finally:
            release.set()
        first_id = first.result()
    second_id = reserve("two")
    assert first_id != second_id and not ledger.lock_path.exists()
    report = SpendLedger(settings.root, ready).report()
    assert report["reserved_uncompleted_usd"] == pytest.approx(.015)
    assert report["request_count"] == 2 and report["completed_request_count"] == 0
    assert set(report["per_run"]) == {"one", "two"}
