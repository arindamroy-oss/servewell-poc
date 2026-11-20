import json

import pytest

from servewell.agent import Runtime
from servewell.config import DATASET
from servewell.fake_backend import FakeBackend
from servewell.llm import LLM
from servewell.manifest import build_manifest
from servewell.storage import fingerprint


def runtime(settings, run_id="agent", mode="ok", max_calls=20, transport=None):
    import os
    os.environ["SERVEWELL_LLM_BACKEND"] = "fake:" + mode
    spec = build_manifest(settings)
    manifest = {"name": run_id, "spec": spec, "hash": fingerprint(spec)}
    return LLM(settings.root / "outputs/runs" / run_id, manifest, root=settings.root,
               max_calls=max_calls, transport=transport)


def test_unseen_missing_metadata_conflict_and_non_it(settings):
    with runtime(settings) as llm:
        app = Runtime(llm, settings=settings, run_id="agent")
        unseen = app.run_ticket({"description": "Receipt printer offline. Please check connection.",
                                 "store_id": "SW-0007", "asset_id": "PRN-0007-P1"})
        assert unseen["backend"] == "fake:ok" and unseen["projection"]["ticket_id"].startswith("NEW-")
        assert not unseen["sla"]["available"] and all(a["status"] == "pending" for a in unseen["proposed_actions"])
        assert app.itsm.show(unseen["ticket_id"])["version"] == 0
        missing = app.run_ticket({"description": "Receipt printer offline"})
        assert missing["outcome"]["final_route"] == "needs_clarification"
        conflict = app.run_ticket({"description": "Printer offline", "category": "POS", "subcategory": "Network",
                                   "asset_id": "PRN-0007-P1"})
        assert "category_conflict" in conflict["outcome"]["flags"]
        assert conflict["outcome"]["review_status"] == "needs_review"
        hr = app.run_ticket({"description": "My salary is missing"})
        assert hr["outcome"]["final_route"] == "non_it"
        mixed = app.run_ticket({"description": "Printer jammed and my salary is missing", "asset_id": "PRN-0007-P1"})
        assert any(a["kind"] == "redirect_non_it" for a in mixed["proposed_actions"])
        out = app.run_ticket({"description": "POS terminal offline", "category": "POS"})
        assert out["outcome"]["disposition"] == "triage_only_out_of_scope" and out["draft"] is None


@pytest.mark.parametrize("tid,route", [("INC-00089", "l2_escalation"), ("INC-00180", "needs_clarification")])
def test_required_dataset_edges(settings, tid, route):
    payload = json.loads((DATASET / f"tickets/train/{tid}.json").read_text())
    with runtime(settings) as llm:
        app = Runtime(llm, settings=settings, run_id="agent")
        result = app.run_ticket(payload)
        assert result["outcome"]["final_route"] == route
        if tid == "INC-00089":
            assert result["outcome"]["disposition"] == "draft_escalation"
            assert result["guard"]["package_valid"] and len(llm.reserved) == 1
        else:
            assert result["outcome"]["disposition"] == "draft_clarification"


@pytest.mark.parametrize("mode,reason", [("quota", "llm_quota"), ("timeout", "llm_timeout"), ("call2_fail", "llm_timeout")])
def test_fake_failures_force_safe_disposition(settings, mode, reason):
    with runtime(settings, mode=mode) as llm:
        app = Runtime(llm, settings=settings, run_id="agent")
        result = app.run_ticket({"description": "Receipt printer offline", "asset_id": "PRN-0007-P1"})
        assert result["outcome"]["failure_reason"] == reason
        assert result["outcome"]["disposition"] == "deferred_to_human" and result["draft"] is None
        assert len(llm.reserved) <= 3


def test_invalid_history_input_and_accounting_stop(settings):
    with runtime(settings, max_calls=0) as llm:
        app = Runtime(llm, settings=settings, run_id="agent")
        invalid = app.run_ticket({"description": "x", "date_opened": "2026-11-12T10:00:00+05:30",
                                 "ticket_history": [{"timestamp": "2026-11-12T10:01:00", "note": "naive"}]}, task="snapshot")
        assert invalid["outcome"]["failure_reason"] == "input_invalid" and not llm.reserved
        exhausted = app.run_ticket({"description": "Printer failed", "asset_id": "PRN-0007-P1"})
        assert exhausted["exit_code"] == 4 and exhausted["outcome"]["failure_reason"] == "budget_exhausted"


def test_actual_prompts_and_trace_exclude_forbidden_fields(settings):
    captured = []
    fake = FakeBackend("ok")
    def transport(stage, evidence, schema):
        captured.append(evidence)
        return fake.generate(stage, evidence, schema)
    with runtime(settings, transport=transport) as llm:
        app = Runtime(llm, settings=settings, run_id="agent")
        result = app.run_ticket({"description": "Receipt printer offline", "asset_id": "PRN-0007-P1",
            "status": "STATUS_SENTINEL", "resolution_notes": "RESOLUTION_SENTINEL",
            "ticket_history": [{"timestamp": "bad", "note": "HISTORY_SENTINEL"}], "escalation_flag": "bad"})
    text = json.dumps(captured) + open(result["trace"], encoding="utf-8").read()
    assert all(s not in text for s in ("STATUS_SENTINEL", "RESOLUTION_SENTINEL", "HISTORY_SENTINEL"))
