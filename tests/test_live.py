"""Not run in dispatch 02; retained for the coordinator's later live gate."""
import uuid

import pytest

from servewell.agent import Runtime
from servewell.config import ROOT
from servewell.llm import LLM
from servewell.manifest import backend_name, build_manifest
from servewell.storage import fingerprint


@pytest.mark.live
def test_live_unseen_printer_draft():
    assert backend_name() == "real", "Clear SERVEWELL_LLM_BACKEND for an explicit live acceptance run"
    name = "live-acceptance-" + uuid.uuid4().hex[:10]
    spec = build_manifest()
    manifest = {"name": name, "spec": spec, "hash": fingerprint(spec)}
    with LLM(ROOT / "outputs/runs" / name, manifest, max_calls=3) as llm:
        result = Runtime(llm, run_id=name, simulate=False).run_ticket({
            "description": "The receipt printer is powered on but is not detected by the POS. USB connection checked; please guide next checks.",
            "store_id": "SW-0007", "asset_id": "PRN-0007-P1", "category": "Printers", "priority": "P3"})
    assert result["backend"] == "real" and result["outcome"]["failure_reason"] == "none"
    assert result["outcome"]["disposition"] in {"draft_guidance", "draft_escalation"}
