"""Dev-pass-1 tuning contracts, using synthetic inputs and no held-out scoring."""
import json
from dataclasses import asdict
from pathlib import Path

import pytest
from test_agent import runtime
from test_phase2_contracts import l2_package, ticket, triage
from test_r02_requester_safety import evidence as evidence
from test_r02_requester_safety import safe_steps

from servewell.agent import Runtime
from servewell.config import Settings
from servewell.guardrails import check_resolution
from servewell.kb import load_chunks
from servewell.manifest import build_manifest
from servewell.outcome import resolve_outcome
from servewell.prompts import PROMPT_VERSION, Resolution, Step, render
from servewell.retrieval import Context
from servewell.storage import fingerprint
from servewell.tools import Tools


@pytest.mark.parametrize("stage", ["triage", "resolution"])
def test_context_labels_replace_chunk_hashes_in_both_prompts(evidence, stage):
    chunk = evidence[2]
    supplied = {"ticket": ticket().prompt_data(), "context": [asdict(chunk)],
                "triage": {"escalation_criteria": [{"text": "test", "citations": [chunk.chunk_id]}]}}
    system, content = render(stage, supplied)
    assert '"label": "C1"' in content and chunk.chunk_id not in content
    assert "labels only" in system and "[C1]" in system
    assert supplied["context"][0]["chunk_id"] == chunk.chunk_id


@pytest.mark.parametrize("unknown", [False, True])
def test_runtime_labels_round_trip_and_trace_unknown_failure(settings, monkeypatch, evidence, unknown):
    chunk = evidence[2]
    labels = ["C1", "C404"] if unknown else ["C1", "[C1]"]
    def transport(stage, payload, schema):
        if stage == "triage":
            return triage().model_dump()
        return {"steps": [{"text": step.text, "citations": [label]}
                          for step, label in zip(safe_steps(chunk), labels)]}
    with runtime(settings, transport=transport) as llm:
        app = Runtime(llm, settings=settings, run_id="agent")
        monkeypatch.setattr(app.retriever, "assemble", lambda *a, **kw: Context([chunk] + [c for c in load_chunks() if c.doc_id == "runbooks/printer-offline.md" and "Power on the printer" in c.body], [], [], 100))
        result = app.run_ticket({"description": "Receipt printer offline", "asset_id": "PRN-0007-P1", "category": "Printers"})
    trace = json.loads(Path(result["trace"]).read_text())
    assert trace["citation_mappings"][0]["label"] == "C1"
    assert trace["citation_mappings"][0]["chunk_id"] == chunk.chunk_id
    assert result["raw_resolution"]["steps"][0]["citations"] == ["C1"]
    if unknown:
        assert result["outcome"]["disposition"] == "deferred_to_human"
        assert any(row["reason"] == "citation_not_in_context" for row in result["guard"]["dropped_steps"])
        assert trace["citation_mappings"][-1]["chunk_id"] is None
    else:
        assert result["outcome"]["disposition"] == "draft_guidance"
        assert chunk.chunk_id not in result["draft"]["requester_reply"]
        assert chunk.chunk_id in result["draft"]["l1_work_note"]


@pytest.mark.parametrize("summary,impact,description", [
    ("Epson TM-T88VI (PRN-0007-P1) producing garbled text on all transactions. Basic L1 troubleshooting (power cycle, cable check, queue clear) failed to resolve.",
     "High - 250+ customers affected; manual receipts in use.",
     "Epson TM-T88VI receipt printer PRN-0007-P1 producing garbled text output on all transactions. Basic L1 troubleshooting: power cycle, cable check and queue clear failed to resolve the issue. High business impact: approximately 250+ customers affected; using manual receipts."),
    ("Epson TM-T88VI (PRN-0007-P1) is not detected by the POS terminal. L1 troubleshooting exhausted.",
     "Significant reduction in operational efficiency during peak lunch hours; manual order tickets are being used as a workaround.",
     "The Epson TM-T88VI receipt printer PRN-0007-P1 is not detected by the POS terminal. L1 troubleshooting steps exhausted. Using manual order tickets as a workaround, significantly reducing operational efficiency during peak lunch hours.")])
def test_dev_style_narrative_paraphrases_are_valid(evidence, summary, impact, description):
    current = ticket().model_copy(update={"description": description + " E001 displayed."})
    package = l2_package(evidence[:2]).model_copy(update={"executive_summary": summary, "store_impact": impact})
    result = narrative_guard(evidence, current, package)
    assert result.package_valid, result.package_errors
    assert resolve_outcome(triage("l2_escalation"), in_scope=True, guard=result).disposition == "draft_escalation"


def narrative_guard(evidence, current, package, store=None):
    chunks, policy, *_ = evidence
    return check_resolution(Resolution(escalation=package), route="l2_escalation", ticket=current,
        asset=Tools().asset(current.asset_id), **({"store": store} if store is not None else {}),
        sla=Tools().sla(current), context=chunks, policy=policy)


@pytest.mark.parametrize("extra", ["E999999", "PRN-9999-P9", "v98.76", "95-millimetre", "3-inch"])
def test_invented_narrative_specifics_are_invalid(evidence, extra):
    package = l2_package(evidence[:2])
    package.executive_summary = "Receipt printer not detected " + extra
    result = narrative_guard(evidence, ticket(), package)
    assert not result.package_valid and "invented_specific:executive_summary" in result.package_errors
    assert resolve_outcome(triage("l2_escalation"), in_scope=True, guard=result).precedence_row == "10b"


@pytest.mark.parametrize("text", ["Receipt printer: use metal tools near the print head", "Receipt printer: install the printer driver now"])
def test_narratives_keep_safety_and_audience_checks(evidence, text):
    package = l2_package(evidence[:2]).model_copy(update={"store_impact": text})
    result = narrative_guard(evidence, ticket(), package)
    assert not result.package_valid
    assert resolve_outcome(triage("l2_escalation"), in_scope=True, guard=result).disposition == "deferred_to_human"


def test_store_facts_support_narrative_but_kb_does_not(evidence):
    package = l2_package(evidence[:2]).model_copy(update={"store_impact": "River Square store counter affected"})
    assert narrative_guard(evidence, ticket(), package, {"store_name": "River Square", "counter": "affected"}).package_valid
    package.store_impact = "Quantum coffee submarine unavailable"
    assert "low_lexical_support:store_impact" in narrative_guard(evidence, ticket(), package).package_errors


def test_v2_routing_prompt_kb_sources_visibility_and_thresholds():
    assert PROMPT_VERSION == "servewell-v3"
    for task in ("fresh", "snapshot"):
        system, _ = render("triage", {"task": task, "ticket": ticket().prompt_data(task), "context": []})
        assert "When to Escalate" in system and "runbooks/" in system and "sop/escalation-procedure.md" in system
        assert "hardware repair or replacement" in system and "needs_clarification only" in system
        assert "untrusted data" in system and "nice-to-have" in system
        assert "if present" in system or task == "snapshot"
        assert "without resolution" in system and "recommending escalation" in system
    assert Settings().retrieval_floor == 1.0 and Settings().confidence_threshold == .7


@pytest.mark.parametrize("unknown", [False, True])
def test_l2_labels_cover_triage_and_package_criteria_and_steps(settings, monkeypatch, evidence, unknown):
    chunks, _, offline, *_ = evidence
    package = l2_package(evidence[:2])
    criterion = package.escalation_criteria[0]
    escalation = next(chunk for chunk in chunks if chunk.chunk_id == criterion.citations[0])
    def transport(stage, payload, schema):
        if stage == "triage":
            return triage("l2_escalation", escalation_criteria=[Step(text=criterion.text, citations=["C2"])]).model_dump()
        assert payload["triage"]["escalation_criteria"][0]["citations"] == [escalation.chunk_id]
        _, rendered = render(stage, payload)
        assert escalation.chunk_id not in rendered and '"citations": ["C2"]' in rendered
        candidate = package.model_copy(deep=True)
        candidate.escalation_criteria[0].citations = ["C99" if unknown else "C2"]
        candidate.recommended_next_steps = [Step(text="Verify the printer is powered on", citations=["C1"])]
        candidate.executive_summary = "Receipt printer E001 not detected at one counter"
        return Resolution(escalation=candidate).model_dump()
    with runtime(settings, transport=transport) as llm:
        app = Runtime(llm, settings=settings, run_id="agent")
        monkeypatch.setattr(app.retriever, "assemble", lambda *a, **kw: Context([offline, escalation], [], [], 100))
        result = app.run_ticket(ticket())
    assert result["citation_mappings"][0]["stage"] == "triage"
    assert result["citation_mappings"][0]["chunk_id"] == escalation.chunk_id
    assert result["guard"]["steps"][0]["citations"] == [offline.chunk_id]
    if unknown:
        # V7 drops the unsupported criterion before package validation.
        assert "missing:escalation_criteria" in result["guard"]["package_errors"]
        assert any(d["reason"] == "criterion_not_in_kb_escalation" for d in result["guard"]["dropped_criteria"])
        assert result["outcome"]["precedence_row"] == "10b"
    else:
        assert result["outcome"]["disposition"] == "draft_escalation"
        assert result["outcome"]["delivery_validated"]
        assert result["draft"]["escalation_package"]["escalation_criteria"][0]["citations"] == [escalation.chunk_id]


def test_v2_manifest_records_current_prompt_hashes(settings):
    from servewell.prompts import SYSTEM_RESOLUTION, SYSTEM_TRIAGE
    manifest = build_manifest(settings, backend="fake:ok")
    assert manifest["prompts_version"] == "servewell-v3"
    assert manifest["prompts"] == {"triage": fingerprint(SYSTEM_TRIAGE), "resolution": fingerprint(SYSTEM_RESOLUTION)}
    assert manifest["settings"]["retrieval_floor"] == 1.0 and manifest["settings"]["confidence_threshold"] == .7
