import json
from dataclasses import replace

import pytest

from servewell.audit import write_trace
from servewell.llm import LLM, BudgetExhausted, ModelFailure, TicketAllowanceExhausted
from servewell.manifest import bind_run, build_manifest, readiness
from servewell.storage import fingerprint, read_events


def manifest(settings):
    spec = build_manifest(settings)
    return {"name": "test-run", "spec": spec, "hash": fingerprint(spec)}


def answer(*args):
    return {"inferred_category": "Printers", "printer_issue": True, "model_route": "l1_guided",
            "confidence": .8, "rationale": "fake"}


def test_readiness_missing_and_split_mismatch(settings):
    path = settings.root / "eval/readiness.json"
    ready = json.loads(path.read_text())
    path.unlink()
    with pytest.raises(ValueError, match="readiness"):
        readiness(settings.root)
    path.write_text(json.dumps(ready | {"split_sha256": "wrong"}))
    with pytest.raises(ValueError, match="split_sha256"):
        readiness(settings.root)


def test_accounting_kill_boundary_and_resume(settings):
    run, spec, calls = settings.root / "outputs/eval/kill", manifest(settings), []
    def kill(record):
        assert read_events(run / "requests.jsonl")[-1]["event"] == "attempt_reserved"
        raise KeyboardInterrupt("simulated kill before completion")
    with LLM(run, spec, root=settings.root, max_calls=1, after_reserved=kill, transport=lambda *a: calls.append(a)) as llm:
        with pytest.raises(KeyboardInterrupt):
            llm.request("INC-X", "triage", {"x": 1})
    assert not calls
    with LLM(run, spec, root=settings.root, max_calls=1, transport=answer) as llm:
        assert len(llm.reserved) == 1
        with pytest.raises(BudgetExhausted):
            llm.request("INC-X", "triage", {"x": 1})
    with LLM(run, spec, root=settings.root, max_calls=10, transport=answer) as llm:
        llm.request("INC-X", "triage", {"x": 1})
        assert llm.reserved[-1]["retry"]
        llm.request("INC-X", "resolution", {})
        assert len(llm.reserved) == 3  # call 1 + its retry + call 2; no extra retry
        with pytest.raises(TicketAllowanceExhausted):
            llm.request("INC-X", "resolution", {"fourth": True})


def test_third_allowed_only_as_retry_and_fourth_refused(settings):
    run, spec, calls = settings.root / "outputs/eval/ceil", manifest(settings), []
    def transport(stage, *args):
        calls.append(stage)
        if len(calls) == 2:
            raise TimeoutError()
        return answer() if stage == "triage" else {"steps": []}
    with LLM(run, spec, root=settings.root, max_calls=10, transport=transport) as llm:
        llm.request("INC-X", "triage", {})
        llm.request("INC-X", "resolution", {})
        assert len(llm.reserved) == 3 and llm.reserved[-1]["retry"]
        with pytest.raises(TicketAllowanceExhausted, match="llm_timeout"):
            llm.request("INC-X", "resolution", {"different": True})


def test_cache_free_and_changed_config_misses(settings):
    spec, calls = manifest(settings), []
    def transport(*args):
        calls.append(1)
        return answer()
    with LLM(settings.root / "run-a", spec, root=settings.root, max_calls=1, transport=transport) as llm:
        llm.request("X", "triage", {})
    with LLM(settings.root / "run-b", spec, root=settings.root, max_calls=0, transport=transport) as llm:
        llm.request("X", "triage", {})
        assert not llm.reserved
    changed = manifest(replace(settings, history_limit=4))
    assert changed["hash"] != spec["hash"]
    with LLM(settings.root / "run-c", changed, root=settings.root, max_calls=1, transport=transport) as llm:
        llm.request("X", "triage", {})
    assert len(calls) == 2
    assert manifest(replace(settings, raw_k=5))["hash"] != spec["hash"]
    other = dict(spec, hash="mismatch")
    with pytest.raises(ValueError, match="manifest mismatch"):
        bind_run(settings.root / "run-a", other)


def test_pacing_with_clock_and_one_retry(settings):
    now, delays = [100.0], []
    def sleep(seconds):
        delays.append(seconds)
        now[0] += seconds
    with LLM(settings.root / "pace", manifest(settings), root=settings.root, max_calls=4,
             transport=answer, clock=lambda: now[0], sleeper=sleep, pace_fake=True) as llm:
        llm.request("X", "triage", {})
        llm.request("Y", "triage", {"different": True})
    assert delays == [5.0]
    with LLM(settings.root / "timeout", manifest(settings), root=settings.root, max_calls=3,
             transport=lambda *a: (_ for _ in ()).throw(TimeoutError())) as llm:
        with pytest.raises(ModelFailure, match="llm_timeout"):
            llm.request("X", "triage", {"timeout_case": True})
        assert len(llm.reserved) == 2


def test_runtime_shared_quota_parser_and_trace_redaction(settings):
    from test_r01_fixes import quota_error
    def transport(*args): raise quota_error("PerDay")
    with LLM(settings.root / "quota", manifest(settings), root=settings.root, max_calls=3,
             evaluation=True, transport=transport) as llm:
        with pytest.raises(ModelFailure) as failure:
            llm.request("X", "triage", {})
        assert failure.value.quota["quota_class"] == "per_day" and failure.value.exit_code == 3
        assert len(llm.reserved) == 1
    assert "synthetic-secret" not in (settings.root / "quota/requests.jsonl").read_text()
    trace = write_trace("test", "X", {"backend": "fake:ok", "api_key": "synthetic-secret", "nested": {"correct_routing": "leak"}}, settings.root)
    assert "synthetic-secret" not in trace.read_text() and "correct_routing" not in trace.read_text()


def test_minute_quota_waits_once_and_unknown_stops(settings):
    from google.genai.errors import ClientError
    from test_r01_fixes import quota_error
    calls, waits = [], []
    def transport(*args):
        calls.append(1)
        if len(calls) == 1:
            raise quota_error("PerMinute")
        return answer()
    with LLM(settings.root / "minute", manifest(settings), root=settings.root, max_calls=3,
             evaluation=True, transport=transport, sleeper=waits.append) as llm:
        llm.request("X", "triage", {"minute": True})
    assert waits == [60] and len(calls) == 2
    def unknown(*args): raise ClientError(429, {"error": {"message": "synthetic-secret"}})
    with LLM(settings.root / "unknown", manifest(settings), root=settings.root, max_calls=3,
             evaluation=True, transport=unknown) as llm:
        with pytest.raises(ModelFailure) as error:
            llm.request("X", "triage", {"unknown": True})
        assert error.value.quota["quota_class"] == "unclassified" and error.value.exit_code == 3
        assert len(llm.reserved) == 1


def test_kb_change_changes_request_cache(settings):
    kb = settings.root / "mini/kb"
    kb.mkdir(parents=True)
    path = kb / "example.md"
    path.write_text("# Example\nFirst version", encoding="utf-8")
    configured = replace(settings, dataset=kb.parent)
    before = manifest(configured)
    with LLM(settings.root / "kb-a", before, root=settings.root, max_calls=1, transport=answer) as llm:
        llm.request("X", "triage", {"kb": True})
    path.write_text("# Example\nSecond version", encoding="utf-8")
    after = manifest(configured)
    assert before["hash"] != after["hash"]
    with LLM(settings.root / "kb-b", after, root=settings.root, max_calls=1, transport=answer) as llm:
        llm.request("X", "triage", {"kb": True})
        assert len(llm.reserved) == 1


@pytest.mark.parametrize("kind,reason", [("schema", "llm_schema_invalid"), ("server", "llm_server_error")])
def test_schema_and_server_retry_once(settings, kind, reason):
    from google.genai.errors import ServerError
    def transport(*args):
        if kind == "server":
            raise ServerError(503, {"error": {"message": "synthetic-secret"}})
        return {"missing_required_fields": True}
    with LLM(settings.root / kind, manifest(settings), root=settings.root, max_calls=3, transport=transport) as llm:
        with pytest.raises(ModelFailure) as error:
            llm.request("X", "triage", {kind: True})
        assert error.value.reason == reason and len(llm.reserved) == 2
        assert "synthetic-secret" not in llm.ledger.read_text()
        with pytest.raises(ValueError, match="Only triage and resolution"):
            llm.request("X", "third-stage", {})


def test_successful_stage_after_call1_retry_stays_within_three(settings):
    calls = []
    def transport(stage, *args):
        calls.append(stage)
        if len(calls) == 1:
            raise TimeoutError()
        return answer() if stage == "triage" else {"steps": []}
    with LLM(settings.root / "triage-retry", manifest(settings), root=settings.root, max_calls=3, transport=transport) as llm:
        llm.request("X", "triage", {})
        llm.request("X", "resolution", {})
        assert calls == ["triage", "triage", "resolution"] and len(llm.reserved) == 3
        assert sum(record["retry"] for record in llm.reserved) == 1
