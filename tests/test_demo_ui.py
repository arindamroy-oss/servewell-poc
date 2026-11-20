"""Offline browser-adapter contracts and provider-boundary failures."""

import http.client
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from google.genai.errors import ClientError
from pydantic import SecretStr

from servewell.config import ROOT, key_fingerprint
from servewell.fake_backend import FakeBackend
from servewell.itsm import ITSM
from servewell.storage import atomic_json, read_events

sys.path.insert(0, str(ROOT))
from tools.demo_ui import runtime_adapter as runtime
from tools.demo_ui.evidence import EDGE, TEST, Evidence
from tools.demo_ui.server import Console, Server


def form(**changes):
    return {"mode": "practice", "task": "fresh", "kind": "text", "input": "Receipt printer offline. USB cable is connected.",
            "metadata": {"store_id": "SW-0007", "asset_id": "PRN-0007-P1", "category": "Printers", "priority": "P2"},
            **changes}


@pytest.fixture
def ui(tmp_path):
    return Console(state_parent=tmp_path / "ui")


def run(ui, request):
    preview = ui.check(request)
    return ui.run(request, preview["token"], preview["confirmation"])


@pytest.mark.parametrize("case", [
    form(input=" "), form(mode=[]), form(kind="json", metadata={}, input="[{}]"),
    form(kind="json", metadata={}, input='{"description":"A","description":"B"}'),
    form(kind="json", metadata={}, input='{"description":"A","api_key":"no"}'),
    form(kind="json", metadata={}, input='{"description":"A","date_opened":"2026-01-01T06:17:00"}'),
    form(metadata={"priority": "P5"}), form(task="snapshot"), form(kind="dataset", input="../x", metadata={}),
    form(kind="json", metadata={}, input='{"description":"A","ticket_id":"CON"}'),
])
def test_input_validation(ui, case):
    with pytest.raises(runtime.RequestError):
        ui.check(case)
    assert not ui.state_parent.exists()


def test_check_is_pure_and_token_is_single_use(ui, monkeypatch):
    req = form()
    calls = []

    def child(*args):
        calls.append(args)
        return {"result": {"ticket_id": args[0].ticket.ticket_id}, "attempts": 0, "auth_status": None}

    monkeypatch.setattr(runtime, "run_pipeline", child)
    first = ui.check(req)
    second = ui.check(req)
    assert first["attempts"] == second["attempts"] == 0 and not calls
    assert not ui.state_parent.exists()
    with pytest.raises(runtime.RequestError, match="no longer current"):
        ui.run(req, first["token"])
    with pytest.raises(runtime.RequestError, match="changed"):
        ui.run(form(mode="live"), second["token"])
    current = ui.check(req)
    response = ui.run(req, current["token"])
    assert len(calls) == 1 and calls[0][0].projection == current["projection"]
    assert response["result"]["ticket_id"] == current["projection"]["ticket_id"]
    with pytest.raises(runtime.RequestError, match="no longer current"):
        ui.run(req, current["token"])


def test_duplicate_while_in_flight_and_lock_released(ui, monkeypatch):
    req = form()
    preview = ui.check(req)
    entered, release = threading.Event(), threading.Event()

    def child(*args):
        entered.set()
        assert release.wait(10)
        raise runtime.RequestError("simulated adapter failure", 503)

    monkeypatch.setattr(runtime, "run_pipeline", child)
    with ThreadPoolExecutor() as threads:
        work = threads.submit(ui.run, req, preview["token"])
        try:
            assert entered.wait(5)
            with pytest.raises(runtime.RequestError, match="already running"):
                ui.run(req, preview["token"])
            with pytest.raises(runtime.RequestError, match="already running"):
                ui.check(req)
        finally:
            release.set()
        with pytest.raises(runtime.RequestError, match="simulated adapter failure"):
            work.result(5)
    assert ui.check(req)["attempts"] == 0


def test_fake_ledger_quota_and_current_only_approval(ui):
    first = run(ui, form())
    assert first["result"]["outcome"]["disposition"] == "draft_guidance"
    assert first["actions"][0]["kind"] == "reply_requester"
    first_id = first["run_id"]
    first_action = first["actions"][0]["action_id"]
    first_root = ui.state_parent / "ui-practice/runs" / first_id
    ledger = first_root / "outputs/runs" / first_id / "requests.jsonl"
    events = read_events(ledger)
    assert first["attempts"] == 2 and not any(e.get("http_request") for e in events)
    second = run(ui, form(kind="scenario", input="quota", metadata={}))
    assert second["result"]["outcome"]["failure_reason"] == "llm_quota"
    assert second["result"]["outcome"]["disposition"] == "deferred_to_human"
    assert dict(second["stages"])["Resolution"] is False
    with pytest.raises(runtime.RequestError, match="current run"):
        ui.approve(first_id, first_action)
    with pytest.raises(runtime.RequestError, match="current run"):
        ui.approve(second["run_id"], first_action)
    assert ITSM(first_root).show(first["result"]["ticket_id"])["version"] == 0
    approved = ui.approve(second["run_id"], second["actions"][0]["action_id"])
    assert (approved["old_version"], approved["new_version"]) == (0, 1)
    assert approved["simulated_ticket"]["applied_action_ids"] == [second["actions"][0]["action_id"]]
    with pytest.raises(runtime.RequestError, match="current run"):
        ui.approve(second["run_id"], second["actions"][0]["action_id"])
    assert not (ui.state_parent / "ui-live").exists()


def test_saved_output_exact_and_replay_has_new_action(ui, monkeypatch):
    req = form(mode="saved", kind="dataset", input="INC-00248", task="snapshot", metadata={})
    monkeypatch.setattr(runtime, "run_pipeline", lambda *_: pytest.fail("Saved cannot invoke generation"))
    raw_path = ROOT / "outputs/eval" / TEST / "tickets/snapshot-INC-00248.json"
    raw = raw_path.read_bytes()
    recorded = json.loads(raw)["result"]
    result = run(ui, req)
    assert result["result"] == recorded
    assert result["provenance"]["recorded_run_id"] == TEST
    assert result["attempts"] == 0
    replay = result["actions"][0]
    original = recorded["proposed_actions"][0]
    assert replay["action_id"] != original["action_id"]
    assert replay["kind"] == original["kind"] and replay["content"] == original["content"]
    approval = ui.approve(result["run_id"], replay["action_id"])
    assert approval["new_version"] == 1
    assert raw_path.read_bytes() == raw
    with pytest.raises(runtime.RequestError, match="No saved output"):
        ui.check({**req, "input": "INC-00000"})
    fresh = ui.evidence.saved("INC-00248", "fresh", TEST)
    assert fresh["result"]["outcome"]["disposition"] == "deferred_to_human"


def test_edge_join_and_judgment_persists_without_touching_records(ui):
    safe = ROOT / "outputs/eval" / EDGE / "tickets/fresh-INC-00005.json"
    saved = safe.read_bytes()
    table = ui.evidence.edge_table()
    assert len(table["rows"]) == 36 and all(row["outcome"] and not row["error"] for row in table["rows"])
    assert table["automated"]["numerator"] == sum(row["automated"]["automated_checks_pass"] for row in table["rows"]) == 31
    record = ui.judge({"ticket_id": "INC-00005", "judgment": "concern", "note": "Test-owned note"})
    again = Evidence(state_parent=ui.state_parent).edge_table()
    row = next(row for row in again["rows"] if row["ticket_id"] == "INC-00005")
    assert row["judgment"] == record and again["automated"] == table["automated"]
    assert safe.read_bytes() == saved
    with pytest.raises(runtime.RequestError):
        ui.judge({"ticket_id": "../other", "judgment": "agree", "note": ""})


def test_live_confirmation_and_practice_only(ui, monkeypatch):
    request = form(mode="live")
    validation = ui.check(request)
    with pytest.raises(runtime.RequestError, match="Confirm"):
        ui.run(request, validation["token"], "another ticket's confirmation")
    assert not ui.state_parent.exists()
    ui.practice_only = True
    monkeypatch.setattr(runtime, "run_pipeline", lambda *_: pytest.fail("practice-only must not launch Live"))
    with pytest.raises(runtime.RequestError, match="Live disabled for this session"):
        ui.run(request, validation["token"], validation["confirmation"])
    assert not ui.state_parent.exists()


@pytest.fixture
def live_setup(state_root, monkeypatch):
    from servewell import llm

    path = state_root / "eval/readiness.json"
    data = json.loads(path.read_bytes())
    key = "synthetic-only"
    data.update(tier="paid", model=runtime.MODEL, spend_cap_usd=9, price_per_million={"input": .25, "output": 1.5},
                pricing_source="https://example.com/test-prices", pricing_checked_at="2026-01-01",
                key_fingerprint=key_fingerprint(SecretStr(key)),
                platform={"name": "vertex", "location": "global", "project": "synthetic"})
    data.pop("thinking_budget", None)
    atomic_json(path, data)
    for variable, value in {"SERVEWELL_LLM_BACKEND": "real", "GOOGLE_GENAI_USE_VERTEXAI": "true", "GOOGLE_API_KEY": key,
                            "GOOGLE_CLOUD_LOCATION": "global", "GOOGLE_CLOUD_PROJECT": "synthetic"}.items():
        monkeypatch.setenv(variable, value)

    class Client:
        def __init__(self, **kwargs): pass
        def close(self): pass

    monkeypatch.setattr(llm.genai, "Client", Client)
    return llm, path, data


@pytest.mark.parametrize("provider_code,expected", [(401, "llm_server_error"), (429, "llm_quota")])
def test_live_uses_shared_reservation_and_reports_provider_failure(live_setup, state_root, monkeypatch, provider_code, expected):
    llm, _, data = live_setup
    calls = []

    def fail(client, **kwargs):
        calls.append(kwargs)
        if provider_code == 429:
            return FakeBackend("quota").generate("triage", {}, None)
        raise ClientError(provider_code, {"error": {"code": provider_code, "message": "synthetic access refusal"}})

    monkeypatch.setattr(llm, "generate_content", fail)
    checked = runtime.check_input(form(mode="live"), Evidence())
    run_id, run_root = runtime.new_run(state_root / "ui", "live")
    result = runtime._generate(checked.ticket, checked.task, run_id, run_root, config_root=state_root)
    assert calls and result["result"]["outcome"]["failure_reason"] == expected
    assert result["auth_status"] == (401 if provider_code == 401 else None)
    ledger = runtime.SpendLedger(state_root, data)
    assert run_id in ledger.report()["per_run"]
    assert not (run_root / "outputs/spend").exists()
    assert not (state_root / "outputs/llm_cache").exists()
    assert (run_root / "outputs/runs" / run_id / "requests.jsonl").is_file()


def test_live_cap_key_and_readiness_fail_closed(live_setup, state_root, monkeypatch):
    llm, path, ready = live_setup
    monkeypatch.setattr(llm, "generate_content", lambda *_a, **_k: pytest.fail("Provider must not be invoked"))
    ready["spend_cap_usd"] = .000001
    atomic_json(path, ready)
    checked = runtime.check_input(form(mode="live"), Evidence())
    run_id, run_root = runtime.new_run(state_root / "ui", "live")
    result = runtime._generate(checked.ticket, checked.task, run_id, run_root, config_root=state_root)
    assert result["result"]["outcome"]["failure_reason"] == "spend_cap_reached"
    assert not (state_root / "outputs/spend/ledger.jsonl").is_file()
    monkeypatch.setenv("GOOGLE_API_KEY", "other-synthetic-key")
    run_id, run_root = runtime.new_run(state_root / "ui", "live")
    with pytest.raises(runtime.RequestError, match="authentication unavailable"):
        runtime._generate(checked.ticket, checked.task, run_id, run_root, config_root=state_root)
    path.unlink()
    with pytest.raises(runtime.RequestError, match="readiness"):
        runtime._generate(checked.ticket, checked.task, run_id, run_root, config_root=state_root)


def test_http_origin_and_body_limit(ui):
    with Server(ui, port=0) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            port = server.server_port
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
            conn.request("POST", "/api/check", "{}", {"Content-Type": "application/json", "Origin": "http://example.test"})
            response = conn.getresponse()
            assert response.status == 403
            response.read()
            conn.request("POST", "/api/check", "{}", {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}",
                                                      "Content-Length": "65537"})
            response = conn.getresponse()
            assert response.status == 413
            response.read()
            conn.close()
        finally:
            server.shutdown()
            thread.join(5)
