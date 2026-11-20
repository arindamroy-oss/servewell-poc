"""Ordered availability retry chains using only disposable synthetic runs."""
import json
import sys
from copy import deepcopy

import pytest
from test_availability_retry import snapshot, stopped_source
from test_availability_retry import source as source
from test_phase2_evaluation import synthetic as synthetic

from servewell.cli import main
from servewell.evaluation.availability import manifest_difference, retry_unavailable
from servewell.evaluation.report import recompute, with_availability_retry
from servewell.fake_backend import FakeBackend
from servewell.llm import LLM
from servewell.storage import atomic_json, fingerprint


def first_round(source, monkeypatch):
    settings = source[0]
    original, fake = LLM.__enter__, FakeBackend("ok")
    def enter(self):
        def transport(stage, evidence, schema):
            if "ticket_history" in evidence["ticket"]:
                raise TimeoutError("offline provider spike")
            return fake.generate(stage, evidence, schema)
        self.transport = transport
        return original(self)
    with monkeypatch.context() as scoped:
        scoped.setattr(LLM, "__enter__", enter)
        status = retry_unavailable("source", "candidate", run_id="r1", max_calls=10, settings=settings)
    assert status["completed"] == 2
    return status


def test_chain_excludes_recovered_and_preserves_official(source, monkeypatch):
    settings, directory, _ = source
    official, before = recompute("source", settings.root), snapshot(directory)
    r1 = first_round(source, monkeypatch)
    first = with_availability_retry("source", "r1", settings.root)
    assert first["availability_retry"]["recovered"] == 1
    prior_bytes = snapshot(settings.root / "outputs/eval/r1")
    r2 = retry_unavailable("source", "candidate", run_id="r2", max_calls=10, settings=settings, priors=["r1"])
    plan = json.loads((settings.root / "outputs/eval/r2/schedule.json").read_text())
    assert [(j["task"], j["ticket_id"]) for j in plan["jobs"]] == [("snapshot", "INC-SYN-A")]
    assert [p["run_id"] for p in plan["availability_retry"]["prior_chain"]] == ["r1"]
    merged = with_availability_retry("source", ["r1", "r2"], settings.root)
    assert merged["official"] == official == recompute("source", settings.root)
    d = merged["availability_retry"]
    assert (d["selected"], d["recovered"], d["still_unavailable"]) == (2, 2, 0)
    assert d["selected_ticket_runs_total"] == 3
    assert [(r["selected"], r["recovered"], r["still_unavailable"]) for r in d["rounds"]] == [(2, 1, 1), (1, 1, 0)]
    assert d["attempts_used"] == r1["reserved_attempts"] + r2["reserved_attempts"]
    assert d["retry_run_ids"] == ["r1", "r2"]
    assert merged["supplementary"]["routing"]["fresh"] == first["supplementary"]["routing"]["fresh"]
    assert snapshot(directory) == before and snapshot(settings.root / "outputs/eval/r1") == prior_bytes
    with pytest.raises(ValueError):
        with_availability_retry("source", ["r2", "r1"], settings.root)
    with pytest.raises(ValueError):
        with_availability_retry("source", ["r1", "r1"], settings.root)


@pytest.mark.parametrize("damage", ["different_source", "incomplete", "wrong_kind"])
def test_bad_prior_refused_before_destination_write(source, monkeypatch, damage):
    settings = source[0]
    first_round(source, monkeypatch)
    directory = settings.root / "outputs/eval/r1"
    if damage == "different_source":
        p = directory / "schedule.json"
        d = json.loads(p.read_text())
        d["availability_retry"]["source_run_id"] = "other"
    elif damage == "incomplete":
        p = directory / "status.json"
        d = json.loads(p.read_text())
        d["status"] = "partial"
    else:
        p = directory / "schedule.json"
        d = json.loads(p.read_text())
        d["kind"] = "routing-dev"
    atomic_json(p, d)
    with pytest.raises(ValueError):
        retry_unavailable("source", "candidate", run_id="r2", max_calls=10, settings=settings, priors=["r1"])
    assert not (settings.root / "outputs/eval/r2").exists()


def test_coordinator_key_and_source_hash_allowance(source):
    settings, _, original = source
    candidate = deepcopy(original)
    candidate["name"] = "post-extension"
    candidate["spec"].update(key_fingerprint="synthetic-spare", source_sha256="post-extension-code")
    candidate["hash"] = fingerprint(candidate["spec"])
    atomic_json(settings.root / "eval/manifests/post-extension.json", candidate)
    p = settings.root / "eval/readiness.json"
    ready = json.loads(p.read_text())
    ready["key_fingerprint"] = "synthetic-spare"
    atomic_json(p, ready)
    retry_unavailable("source", "post-extension", run_id="r1", max_calls=10, settings=settings)
    diff = json.loads((settings.root / "outputs/eval/r1/schedule.json").read_text())["availability_retry"]["manifest_diff"]
    assert set(diff) == {"key_fingerprint", "source_sha256"}
    assert diff == manifest_difference(original, candidate)
    for key in ("model", "prompts_version", "policy", "schemas", "settings"):
        broken = deepcopy(candidate)
        broken["spec"][key] = "changed"
        broken["hash"] = fingerprint(broken["spec"])
        with pytest.raises(ValueError, match="manifest"):
            manifest_difference(original, broken)


def test_repeated_cli_prior_and_report_flags(source, monkeypatch, capsys):
    import servewell.runtime_cli  # noqa: F401 - preload before replacing Settings
    settings = source[0]
    first_round(source, monkeypatch)
    retry_unavailable("source", "candidate", run_id="r2", max_calls=10, settings=settings, priors=["r1"])
    capsys.readouterr()
    monkeypatch.setattr("servewell.config.Settings", lambda: settings)
    commands = [
        ["eval", "retry-unavailable", "--source", "source", "--manifest", "candidate", "--run-id", "r3", "--prior", "r1", "--prior", "r2", "--max-calls", "0"],
        ["eval", "report", "source", "--with-retry", "r1", "--with-retry", "r2", "--with-retry", "r3"]]
    for argv in commands:
        monkeypatch.setattr(sys, "argv", ["servewell", *argv])
        main()
        result = json.loads(capsys.readouterr().out)
        if "reports" in result:
            assert result["reports"][0]["availability_retry"]["retry_run_ids"] == ["r1", "r2", "r3"]
        else:
            assert result["completed"] == 0 and result["planned_tickets"] == 0


def test_chain_preserves_original_pending_reason(source, monkeypatch):
    settings = source[0]
    stopped_source(source)
    before = snapshot(source[1])
    first_round(source, monkeypatch)
    retry_unavailable("source", "candidate", run_id="r2", max_calls=10, settings=settings, priors=["r1"])
    plan = json.loads((settings.root / "outputs/eval/r2/schedule.json").read_text())
    assert [j["selection_reason"] for j in plan["jobs"]] == ["pending_at_quota_stop"]
    merged = with_availability_retry("source", ["r1", "r2"], settings.root)
    assert merged["official"]["pending_tickets"] == 1 and merged["supplementary"]["pending_tickets"] == 0
    assert merged["availability_retry"]["by_selection_reason"] == {
        "provider_unavailable": {"selected": 1, "recovered": 1, "still_unavailable": 0},
        "pending_at_quota_stop": {"selected": 1, "recovered": 1, "still_unavailable": 0}}
    assert snapshot(source[1]) == before
