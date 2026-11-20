import hashlib
import json
import shutil
import sys
import uuid
from dataclasses import replace

import pytest

from servewell.cli import main
from servewell.config import DATASET, ROOT
from servewell.evaluation.report import recompute
from servewell.evaluation.runner import edge, routing, run_frozen, schedule
from servewell.manifest import freeze, load_frozen
from servewell.storage import atomic_json


@pytest.fixture
def synthetic(settings):
    dataset = settings.root / "synthetic-dataset"
    shutil.copytree(DATASET / "kb", dataset / "kb")
    shutil.copytree(DATASET / "data", dataset / "data")
    (dataset / "tickets/train").mkdir(parents=True)
    (dataset / "labels").mkdir()
    tickets = [
        {"ticket_id": "INC-SYN-A", "description": "Receipt printer offline; verify the USB connection.",
         "asset_id": "PRN-0007-P1", "priority": "P2", "category": "Printers", "system_version": "EpsonTM-T88VI v1.12"},
        {"ticket_id": "INC-SYN-B", "description": "Receipt printer has wrong output with KitchenBridge v2.3.",
         "asset_id": "PRN-0007-P1", "priority": "P3", "category": "Printers", "system_version": "KitchenBridge v2.3",
         "status": "Closed", "resolution_notes": "FORBIDDEN_RESOLUTION_SENTINEL"},
        {"ticket_id": "INC-SYN-E", "description": "Receipt printer offline", "asset_id": "PRN-NONEXISTENT", "category": "Printers"}]
    for ticket in tickets:
        ticket["date_opened"] = "2026-11-12T10:00:00+05:30"
        atomic_json(dataset / f"tickets/train/{ticket['ticket_id']}.json", ticket)
    labels = [{"ticket_id": t["ticket_id"], "correct_routing": route,
               "relevant_kb_docs": ["runbooks/printer-offline.md"]}
              for t, route in zip(tickets, ("l1_guided", "l2_escalation"))]
    atomic_json(dataset / "labels/train_labels.json", labels)
    split = {"dev": ["INC-SYN-A"], "test": ["INC-SYN-B"], "edge": ["INC-SYN-E"]}
    split_path = settings.root / "eval/split.json"
    atomic_json(split_path, split)
    ready_path = settings.root / "eval/readiness.json"
    ready = json.loads(ready_path.read_text())
    ready["split_sha256"] = hashlib.sha256(split_path.read_bytes()).hexdigest()
    atomic_json(ready_path, ready)
    atomic_json(settings.root / "eval/edge_expectations.json", {"cases": [{"ticket_id": "INC-SYN-E",
        "required_final_route": "needs_clarification", "required_flags": ["asset_not_found"]}]})
    return replace(settings, dataset=dataset)


def test_frozen_fake_both_tasks_edge_and_replay_no_network(synthetic, monkeypatch):
    frozen = freeze("fake-test", synthetic)
    assert frozen["spec"]["backend"] == "fake:ok"
    run = run_frozen("fake-test", max_calls=10, settings=synthetic)
    assert run["completed"] == 2 and run["status"] == "complete"
    edge_run = edge("fake-test", max_calls=10, settings=synthetic)
    assert edge_run["completed"] == 1
    files = {p: p.read_bytes() for p in (synthetic.root / "outputs/eval/fake-test/tickets").glob("*.json")}
    replay = run_frozen("fake-test", max_calls=0, settings=synthetic)
    assert replay["completed"] == 2 and files == {p: p.read_bytes() for p in files}
    import servewell.llm
    monkeypatch.setattr(servewell.llm.genai, "Client", lambda **kw: (_ for _ in ()).throw(AssertionError("network forbidden")))
    report = recompute("fake-test", synthetic.root)
    assert report["backend"] == "fake:ok" and report["saved_tickets"] == 2
    assert set(report["routing"]) == {"fresh", "snapshot"}
    assert report["routing"]["snapshot"]["nonterminal"]["attempted"] == 0
    assert report == recompute("fake-test", synthetic.root)
    assert recompute("fake-test-edge", synthetic.root)["edge"]["automated_check_pass_rate"]["value"] == 1


def test_partial_budget_resume_and_manifest_refusal(synthetic):
    stopped = routing(task="fresh", max_calls=0, run_id="partial", settings=synthetic)
    assert stopped["exit_code"] == 4 and stopped["status"] == "partial"
    report = recompute("partial", synthetic.root)
    assert report["pending_tickets"] == 1 and report["routing"]["fresh"]["overall"]["attempted"] == 1
    resumed = routing(task="fresh", max_calls=10, run_id="partial", settings=synthetic)
    assert resumed["completed"] == 1 and resumed["exit_code"] == 0
    with pytest.raises(ValueError, match="manifest mismatch"):
        routing(task="fresh", max_calls=10, run_id="partial", settings=replace(synthetic, raw_k=5))
    freeze("changed", synthetic)
    with pytest.raises(ValueError, match="differs"):
        load_frozen("changed", replace(synthetic, history_limit=3))


def test_quota_checkpoint_exit3_and_candidate_test_guard(synthetic, monkeypatch):
    monkeypatch.setenv("SERVEWELL_LLM_BACKEND", "fake:quota")
    result = routing(task="snapshot", max_calls=10, run_id="quota", settings=synthetic)
    assert result["exit_code"] == 3 and result["completed"] == 0 and result["reserved_attempts"] == 1
    assert list((synthetic.root / "outputs/traces/quota").glob("*.json"))
    with pytest.raises(ValueError, match="run-frozen"):
        routing(task="fresh", split="test", max_calls=10, settings=synthetic)


def test_full_real_split_schedule_only_no_candidate_scoring(settings):
    jobs = schedule(settings, "test", ["snapshot", "fresh"])
    assert len(jobs) == 308
    assert sum(j["pilot"] for j in jobs) == 52
    assert len({j["ticket_id"] for j in jobs}) == 154


def test_every_phase2_cli_command_with_synthetic_fixture(synthetic, monkeypatch, capsys):
    import servewell.evaluation.cli
    import servewell.runtime_cli
    monkeypatch.setattr(servewell.runtime_cli, "Settings", lambda: synthetic)
    # Evaluation dispatch imports Settings locally; inject at the owned config source too.
    monkeypatch.setattr("servewell.config.Settings", lambda: synthetic)
    records = []
    def invoke(arguments, code=0):
        monkeypatch.setattr(sys, "argv", ["servewell", *arguments])
        actual = 0
        try:
            main()
        except SystemExit as error:
            actual = error.code
        output = capsys.readouterr()
        records.append({"command": "uv run servewell " + " ".join(arguments), "exit_code": actual,
                        "stdout": output.out, "stderr": output.err,
                        "fixture": "isolated synthetic corpus, fake backend; no real held-out scoring"})
        assert actual == code, output.err
        return json.loads(output.out) if output.out.strip() else None
    try:
        run = invoke(["run", "--text", "Receipt printer offline", "--asset", "PRN-0007-P1", "--store", "SW-0007",
                      "--category", "Printers", "--priority", "P2", "--opened", "2026-11-12T10:00:00+05:30"])
        assert run["backend"] == "fake:ok" and run["proposed_actions"]
        pending = invoke(["pending"])
        aid = pending["actions"][0]["action_id"]
        invoke(["approve", aid])
        assert invoke(["show-ticket", run["ticket_id"]])["version"] == 1
        another = invoke(["run", str(synthetic.dataset / "tickets/train/INC-SYN-E.json")])
        invoke(["reject", another["proposed_actions"][0]["action_id"]])
        invoke(["eval", "routing", "--task", "snapshot", "--split", "dev", "--max-calls", "0", "--run-id", "cli-partial"], 4)
        invoke(["eval", "routing", "--task", "snapshot", "--split", "dev", "--max-calls", "10", "--run-id", "cli-partial"])
        invoke(["eval", "freeze", "--name", "cli-frozen"])
        invoke(["eval", "run-frozen", "--manifest", "cli-frozen", "--max-calls", "10"])
        invoke(["eval", "edge", "--manifest", "cli-frozen", "--max-calls", "10"])
        reports = invoke(["eval", "report", "cli-partial", "cli-frozen", "cli-frozen-edge"])
        assert len(reports["reports"]) == 3
        invoke(["reset-sim", "--yes"])
        assert not (synthetic.root / "outputs/itsm").exists()
    finally:
        destination = ROOT / "outputs/smoke" / f"phase2-synthetic-cli-{uuid.uuid4().hex[:8]}.json"
        atomic_json(destination, {"backend": "fake:ok", "fixture": "synthetic isolated state", "commands": records}, exclusive=True)


def test_required_live_cli_shapes_on_fake_with_actual_demo_edges(settings, monkeypatch, capsys):
    import servewell.runtime_cli
    monkeypatch.setattr(servewell.runtime_cli, "Settings", lambda: settings)
    records = []
    def invoke(arguments, code=0):
        monkeypatch.setattr(sys, "argv", ["servewell", *arguments])
        actual = 0
        try:
            main()
        except SystemExit as error:
            actual = error.code
        output = capsys.readouterr()
        records.append({"command": "uv run servewell " + " ".join(arguments), "exit_code": actual,
                        "stdout": output.out, "stderr": output.err,
                        "fixture": "real supplied demo edges; isolated ITSM/run state; fake backend"})
        assert actual == code, output.err
        return json.loads(output.out)
    try:
        for tid, route in (("INC-00089", "l2_escalation"), ("INC-00180", "needs_clarification"), ("INC-00127", None)):
            result = invoke(["run", str(DATASET / f"tickets/train/{tid}.json")])
            if route:
                assert result["outcome"]["final_route"] == route
            else:
                assert any(a["kind"] == "redirect_non_it" for a in result["proposed_actions"])
        unseen = invoke(["run", "--text", "Receipt printer offline on a new incident", "--asset", "PRN-0007-P1"])
        assert unseen["backend"] == "fake:ok" and unseen["ticket_id"].startswith("NEW-")
        for mode in ("quota", "timeout", "call2_fail"):
            monkeypatch.setenv("SERVEWELL_LLM_BACKEND", "fake:" + mode)
            result = invoke(["run", "--text", "Printer offline", "--asset", "PRN-0007-P1"])
            assert result["outcome"]["disposition"] == "deferred_to_human" and result["draft"] is None
        monkeypatch.setenv("SERVEWELL_LLM_BACKEND", "fake:ok")
        invoke(["run", "--text", "Printer offline", "--max-calls", "0"], 4)
    finally:
        atomic_json(ROOT / "outputs/smoke" / f"phase2-demo-cases-{uuid.uuid4().hex[:8]}.json",
                    {"backend": "fake", "commands": records}, exclusive=True)
