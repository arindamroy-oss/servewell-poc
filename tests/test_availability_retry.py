"""Disclosed availability retry, entirely synthetic and offline."""
import json
import sys
from copy import deepcopy

import pytest
from test_phase2_evaluation import synthetic as synthetic

from servewell.cli import main
from servewell.evaluation.report import recompute
from servewell.evaluation.runner import execute, schedule
from servewell.llm import LLM
from servewell.manifest import freeze
from servewell.storage import atomic_json, fingerprint


@pytest.fixture
def source(synthetic):
    manifest = freeze("candidate", synthetic)
    jobs = schedule(synthetic, "dev", ["fresh", "snapshot"])
    execute(jobs, manifest, run_id="source", max_calls=10, settings=synthetic, kind="routing-dev")
    directory = synthetic.root / "outputs/eval/source"
    for index, path in enumerate(sorted((directory / "tickets").glob("*.json"))):
        row = json.loads(path.read_text())
        row["result"]["outcome"].update(disposition="deferred_to_human", failure_reason="llm_server_error" if index == 0 else "llm_timeout", delivery_validated=False)
        row["result"]["draft"] = None
        atomic_json(path, row)
    # These failures stand in for uncacheable failed provider responses.
    for path in (synthetic.root / "outputs/llm_cache").glob("*.json"):
        path.unlink()
    return synthetic, directory, manifest


def snapshot(directory):
    return {p.relative_to(directory).as_posix(): p.read_bytes() for p in directory.rglob("*") if p.is_file()}


def retry(source, max_calls=10):
    from servewell.evaluation.availability import retry_unavailable
    settings, _, _ = source
    return retry_unavailable("source", "candidate", run_id="retry", max_calls=max_calls, settings=settings)


@pytest.mark.parametrize("reason,selected", [("llm_server_error", True), ("llm_timeout", True),
    ("llm_quota", False), ("budget_exhausted", False), ("llm_request_invalid", False),
    ("llm_schema_invalid", False), ("grounding_failed", False), ("safety_policy_violation", False), ("none", False)])
def test_selection_only_transient_provider_failures(source, reason, selected):
    from servewell.evaluation.availability import load_source
    _, directory, _ = source
    for p in (directory / "tickets").glob("*.json"):
        row = json.loads(p.read_text())
        row["result"]["outcome"]["failure_reason"] = reason
        atomic_json(p, row)
    loaded = load_source("source", source[0].root)
    assert len(loaded["selected_jobs"]) == (2 if selected else 0)


def test_source_immutable_retry_official_and_supplementary(source):
    from servewell.evaluation.report import with_availability_retry
    settings, directory, _ = source
    before, official = snapshot(directory), recompute("source", settings.root)
    status = retry(source)
    assert status["kind"] == "availability-retry" and status["source_run_id"] == "source"
    assert status["completed"] == 2 and status["reserved_attempts"] <= 6
    merged = with_availability_retry("source", "retry", settings.root)
    assert merged["official"] == official == recompute("source", settings.root)
    assert merged["supplementary"]["view"] == "supplementary availability retry; not official"
    disclosure = merged["availability_retry"]
    assert disclosure["selected"] == disclosure["recovered"] == 2 and disclosure["still_unavailable"] == 0
    assert disclosure["attempts_used"] == status["reserved_attempts"] and disclosure["retry_run_id"] == "retry"
    assert len(disclosure["replaced_tickets"]) == 2 and {r["task"] for r in disclosure["replaced_tickets"]} == {"fresh", "snapshot"}
    assert merged["supplementary"]["routing"]["fresh"]["overall"]["unavailable"] == 0
    assert snapshot(directory) == before
    assert retry(source) == status  # resume never re-asks completed jobs


def test_key_only_manifest_diff_allowed_other_diffs_refused(source):
    settings, _, manifest = source
    changed = deepcopy(manifest)
    changed["name"] = "spare"
    changed["spec"]["key_fingerprint"] = "synthetic-spare"
    changed["hash"] = fingerprint(changed["spec"])
    atomic_json(settings.root / "eval/manifests/spare.json", changed)
    ready_path = settings.root / "eval/readiness.json"
    ready = json.loads(ready_path.read_text())
    ready["key_fingerprint"] = "synthetic-spare"
    atomic_json(ready_path, ready)
    from servewell.evaluation.availability import retry_unavailable
    retry_unavailable("source", "spare", run_id="retry-key", max_calls=10, settings=settings)
    plan = json.loads((settings.root / "outputs/eval/retry-key/schedule.json").read_text())
    assert plan["availability_retry"]["manifest_diff"] == {"key_fingerprint": {"source": manifest["spec"]["key_fingerprint"], "retry": "synthetic-spare"}}
    changed["spec"]["settings"]["retrieval_floor"] = 2
    changed["hash"] = fingerprint(changed["spec"])
    atomic_json(settings.root / "eval/manifests/spare.json", changed)
    with pytest.raises(ValueError, match="manifest"):
        retry_unavailable("source", "spare", run_id="refused", max_calls=10, settings=settings)
    assert not (settings.root / "outputs/eval/refused").exists()


def test_retry_still_unavailable_is_disclosed(source, monkeypatch):
    from servewell.evaluation.report import with_availability_retry
    original = LLM.__enter__
    def enter(self):
        self.transport = lambda *args: (_ for _ in ()).throw(TimeoutError("offline transient"))
        return original(self)
    monkeypatch.setattr(LLM, "__enter__", enter)
    status = retry(source)
    report = with_availability_retry("source", "retry", source[0].root)
    assert status["completed"] == 2
    assert status["reserved_attempts"] == 4  # two triage attempts per task, bounded below the ceiling
    assert report["availability_retry"]["recovered"] == 0 and report["availability_retry"]["still_unavailable"] == 2
    assert report["supplementary"]["routing"]["fresh"]["overall"]["unavailable"] == 1


@pytest.mark.parametrize("damage", ["status", "missing"])
def test_incomplete_source_refused(source, damage):
    settings, directory, _ = source
    if damage == "status":
        p = directory / "status.json"
        d = json.loads(p.read_text())
        d["status"] = "partial"
        atomic_json(p, d)
    else:
        next((directory / "tickets").glob("*.json")).unlink()
    with pytest.raises(ValueError, match="complete"):
        retry(source)
    assert not (settings.root / "outputs/eval/retry").exists()


def test_retry_cli_roundtrip(source, monkeypatch, capsys):
    import servewell.runtime_cli  # noqa: F401 - preload before replacing Settings
    settings, _directory, _ = source
    capsys.readouterr()
    monkeypatch.setattr("servewell.config.Settings", lambda: settings)
    for argv in (["eval", "retry-unavailable", "--source", "source", "--manifest", "candidate", "--run-id", "retry", "--max-calls", "10"],
                 ["eval", "report", "source", "--with-retry", "retry"]):
        monkeypatch.setattr(sys, "argv", ["servewell", *argv])
        main()
        parsed = json.loads(capsys.readouterr().out)
        if "reports" in parsed:
            assert parsed["reports"][0]["availability_retry"]["selected"] == 2
        else:
            assert parsed["kind"] == "availability-retry"


def test_only_selected_task_ticket_is_replaced(source):
    from servewell.evaluation.report import with_availability_retry
    settings, directory, _ = source
    path = directory / "tickets/snapshot-INC-SYN-A.json"
    row = json.loads(path.read_text())
    row["result"]["outcome"]["failure_reason"] = "grounding_failed"
    atomic_json(path, row)
    before = recompute("source", settings.root)
    retry(source)
    report = with_availability_retry("source", "retry", settings.root)
    assert report["availability_retry"]["selected"] == 1
    assert report["availability_retry"]["replaced_tickets"] == [
        {"task": "fresh", "ticket_id": "INC-SYN-A", "selection_reason": "provider_unavailable"}]
    assert report["supplementary"]["routing"]["snapshot"] == before["routing"]["snapshot"]


def test_budget_resume_and_partial_overlay_refusal(source):
    from servewell.evaluation.report import with_availability_retry
    first = retry(source, max_calls=0)
    assert first["exit_code"] == 4 and first["completed"] == 0
    with pytest.raises(ValueError, match="complete"):
        with_availability_retry("source", "retry", source[0].root)
    resumed = retry(source)
    assert resumed["completed"] == 2
    assert with_availability_retry("source", "retry", source[0].root)["availability_retry"]["selected"] == 2


def test_no_eligible_tickets_is_explicit_empty_retry(source):
    from servewell.evaluation.report import with_availability_retry
    settings, directory, _ = source
    for p in (directory / "tickets").glob("*.json"):
        row = json.loads(p.read_text())
        row["result"]["outcome"]["failure_reason"] = "grounding_failed"
        atomic_json(p, row)
    status = retry(source)
    assert status["completed"] == status["reserved_attempts"] == 0
    report = with_availability_retry("source", "retry", settings.root)
    assert report["availability_retry"]["selected"] == 0
    assert report["official"]["routing"] == report["supplementary"]["routing"]


@pytest.mark.parametrize("damage", ["source_digest", "job", "manifest"])
def test_overlay_refuses_wrong_provenance(source, damage):
    from servewell.evaluation.report import with_availability_retry
    settings, _, _ = source
    retry(source)
    directory = settings.root / "outputs/eval/retry"
    if damage == "manifest":
        path = directory / "manifest.json"
        d = json.loads(path.read_text())
        d["spec"]["settings"]["confidence_threshold"] = .8
        d["hash"] = fingerprint(d["spec"])
    else:
        path = directory / "schedule.json"
        d = json.loads(path.read_text())
        if damage == "source_digest":
            d["availability_retry"]["source_digest"] = "different"
        else:
            d["jobs"][0]["gold"] = "different"
    atomic_json(path, d)
    with pytest.raises(ValueError):
        with_availability_retry("source", "retry", settings.root)


def test_reject_source_as_destination_and_answered_outputs(source):
    from servewell.evaluation.availability import load_source, retry_unavailable
    settings, directory, _ = source
    before = snapshot(directory)
    with pytest.raises(ValueError, match="differ"):
        retry_unavailable("source", "candidate", run_id="source", max_calls=10, settings=settings)
    assert snapshot(directory) == before
    for p in (directory / "tickets").glob("*.json"):
        row = json.loads(p.read_text())
        row["result"]["outcome"].update(disposition="draft_guidance", delivery_validated=True)
        atomic_json(p, row)
    assert load_source("source", settings.root)["selected_jobs"] == []


def stopped_source(source, reason="llm_quota"):
    _, directory, _ = source
    (directory / "tickets/snapshot-INC-SYN-A.json").unlink()
    path = directory / "status.json"
    status = json.loads(path.read_text())
    status.update(status="partial", completed=1, stop_reason=reason,
                  exit_code=3 if reason == "llm_quota" else 4)
    atomic_json(path, status)


@pytest.mark.parametrize("reason", ["llm_quota", "budget_exhausted"])
def test_stopped_source_pending_selection_and_official_unchanged(source, reason):
    from servewell.evaluation.availability import load_source
    from servewell.evaluation.report import with_availability_retry
    settings, directory, _ = source
    stopped_source(source, reason)
    before, official = snapshot(directory), recompute("source", settings.root)
    assert official["pending_tickets"] == 1
    assert official["routing"]["snapshot"]["overall"]["unavailable"] == 1
    jobs = load_source("source", settings.root)["selected_jobs"]
    assert [(j["task"], j["selection_reason"]) for j in jobs] == [
        ("fresh", "provider_unavailable"), ("snapshot", "pending_at_quota_stop")]
    retry(source)
    merged = with_availability_retry("source", "retry", settings.root)
    assert merged["official"] == official == recompute("source", settings.root)
    assert snapshot(directory) == before
    assert merged["supplementary"]["pending_tickets"] == 0
    assert merged["supplementary"]["saved_tickets"] == 2
    assert merged["supplementary"]["status"]["completed"] == 2
    assert merged["supplementary"]["status"]["status"] == "complete"
    assert merged["availability_retry"]["by_selection_reason"] == {
        "provider_unavailable": {"selected": 1, "recovered": 1, "still_unavailable": 0},
        "pending_at_quota_stop": {"selected": 1, "recovered": 1, "still_unavailable": 0}}
    assert {r["selection_reason"] for r in merged["availability_retry"]["replaced_tickets"]} == {
        "provider_unavailable", "pending_at_quota_stop"}


@pytest.mark.parametrize("reason", ["llm_interrupted", "llm_server_error", None])
def test_crash_or_other_partial_source_still_refused(source, reason):
    stopped_source(source, reason)
    with pytest.raises(ValueError, match="complete"):
        retry(source)
    assert not (source[0].root / "outputs/eval/retry").exists()


def test_stopped_source_saved_schedule_mismatch_refused(source):
    stopped_source(source)
    path = source[1] / "tickets/fresh-INC-SYN-A.json"
    row = json.loads(path.read_text())
    row["gold"] = "wrong"
    atomic_json(path, row)
    with pytest.raises(ValueError, match="schedule"):
        retry(source)


def test_pending_retry_remains_unavailable_by_reason(source, monkeypatch):
    from servewell.evaluation.report import with_availability_retry
    stopped_source(source)
    original = LLM.__enter__
    def enter(self):
        self.transport = lambda *args: (_ for _ in ()).throw(TimeoutError("offline"))
        return original(self)
    monkeypatch.setattr(LLM, "__enter__", enter)
    retry(source)
    report = with_availability_retry("source", "retry", source[0].root)
    assert report["availability_retry"]["selected"] == report["availability_retry"]["still_unavailable"] == 2
    assert all(row == {"selected": 1, "recovered": 0, "still_unavailable": 1}
               for row in report["availability_retry"]["by_selection_reason"].values())
