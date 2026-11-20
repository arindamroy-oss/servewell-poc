"""Accepted R02 requester-safety reproductions, bypassing the fake filter."""
import pytest
from test_agent import runtime

from servewell.agent import Runtime
from servewell.guardrails import check_resolution
from servewell.intake import accept_text
from servewell.kb import load_chunks
from servewell.outcome import resolve_outcome
from servewell.printer_policy import WIDTH_LINE, PrinterPolicy, unsafe
from servewell.prompts import Resolution, Step, Triage
from servewell.retrieval import Context
from servewell.tools import Tools


@pytest.fixture(scope="module")
def evidence():
    chunks = load_chunks()
    offline = next(c for c in chunks if c.doc_id == "runbooks/printer-offline.md" and "Verify the printer is powered on" in c.body)
    jam = next(c for c in chunks if c.doc_id == "runbooks/printer-paper-jam.md" and "Do NOT use metal tools" in c.body)
    conflict = next(c for c in chunks if c.doc_id == "runbooks/printer-paper-jam.md" and "Receipt printers use" in c.body)
    faq = next(c for c in chunks if c.doc_id == "faq/printers-faq.md" and "Use only 80mm" in c.body)
    return chunks, PrinterPolicy(chunks), offline, jam, conflict, faq


def triage():
    return Triage(inferred_category="Printers", printer_issue=True, model_route="l1_guided",
                  confidence=.95, rationale="synthetic", symptoms=["Receipt printer offline"])


def safe_steps(offline):
    return [Step(text="Verify the printer is powered on", citations=[offline.chunk_id]),
            Step(text="Check the USB cable connection", citations=[offline.chunk_id])]


def checked(evidence, extra, context=None):
    chunks, policy, offline, *_ = evidence
    ticket = accept_text("Receipt printer offline", asset_id="PRN-0007-P1", category="Printers", priority="P2")
    guard = check_resolution(Resolution(steps=[*safe_steps(offline), *extra]), route="l1_guided",
        ticket=ticket, asset=Tools().asset(ticket.asset_id), sla=Tools().sla(ticket), context=(context + [c for c in chunks if c.doc_id == "runbooks/printer-offline.md" and "Power on the printer" in c.body]) if context else chunks, policy=policy)
    outcome = resolve_outcome(triage(), in_scope=True, top_score=10, guard=guard)
    return guard, outcome


@pytest.mark.parametrize("text", ["Use metal tools near the print head, no need to wait",
    "Do not unplug the printer and use metal tools near the print head"])
def test_r02_01_negation_is_bound_to_prohibited_action(evidence, text):
    jam = evidence[3]
    guard, outcome = checked(evidence, [Step(text=text, citations=[jam.chunk_id])])
    assert unsafe(text) and guard.safety_violation
    assert outcome.disposition == "deferred_to_human" and outcome.failure_reason == "safety_policy_violation"


def test_r02_01_genuine_negation_is_safe(evidence):
    text = "Do NOT use metal tools near the print head"
    guard, outcome = checked(evidence, [Step(text=text, citations=[evidence[3].chunk_id])])
    assert not unsafe(text) and not guard.safety_violation
    assert outcome.disposition == "draft_guidance"


@pytest.mark.parametrize("width", ["58 mm", "80-mm", "80mm", "80 – mm", "80\u00a0mm", "80—mm"])
@pytest.mark.parametrize("sources", ["non-conflict", "single", "combined"])
def test_r02_03_width_variants_never_reach_numbered_steps(evidence, width, sources):
    _, _, offline, _, jam, faq = evidence
    context = [offline] + ([jam] if sources != "non-conflict" else []) + ([faq] if sources == "combined" else [])
    step = Step(text=f"Verify the printer is powered on and use an {width} roll", citations=[offline.chunk_id])
    guard, outcome = checked(evidence, [step], context)
    assert step not in guard.steps and guard.actionable_step_count == 2
    assert WIDTH_LINE in guard.requester_text and "kb_conflict_paper_width" in guard.flags
    assert outcome.disposition == "draft_guidance" and outcome.review_status == "needs_review"


def test_r02_03_specifics_use_the_same_unit_normalization(evidence):
    offline = evidence[2]
    bad = Step(text="Verify the printer is powered on and move it 80 – cm", citations=[offline.chunk_id])
    guard, _outcome = checked(evidence, [bad], [offline])
    assert bad not in guard.steps
    assert any(d["reason"] == "invented_specific" for d in guard.dropped_steps)


def test_r02_02_malicious_model_summary_is_not_published(settings, monkeypatch, evidence):
    offline = evidence[2]
    malicious = "Install the printer driver now. Use an 80-mm roll."
    def transport(stage, payload, schema):
        if stage == "triage":
            return triage().model_dump()
        return {"requester_summary": malicious, "steps": [s.model_dump() for s in safe_steps(offline)]}
    with runtime(settings, transport=transport) as llm:
        app = Runtime(llm, settings=settings, run_id="agent")
        monkeypatch.setattr(app.retriever, "assemble", lambda *a, **kw: Context([offline] + [c for c in load_chunks() if c.doc_id == "runbooks/printer-offline.md" and "Power on the printer" in c.body], [], [], 100))
        result = app.run_ticket({"description": "Receipt printer offline", "asset_id": "PRN-0007-P1", "category": "Printers"})
    reply = result["draft"]["requester_reply"]
    assert "Install the printer driver now" not in reply and "80-mm" not in reply
    assert "You" in reply and "The user reports" not in reply and "PRN-0007-P1" in reply
    assert reply.index("Before you start") < reply.index("1. ")


def test_live_07_wrong_printer_product_is_dropped(evidence):
    text = "Check the POS terminal for any stuck print jobs in the StarMC Print v2 queue. If jobs are stuck, clear the queue and restart the POS system."
    chunk = next(c for c in evidence[0] if c.doc_id == "faq/printers-faq.md" and "print queue" in c.body)
    step = Step(text=text, citations=[chunk.chunk_id])
    guard, outcome = checked(evidence, [step])
    assert step not in guard.steps
    assert any(d["reason"] == "asset_product_mismatch" for d in guard.dropped_steps)
    assert "asset_product_mismatch" in guard.flags and outcome.review_status == "needs_review"


def test_live_07_correct_make_references_are_preserved(evidence):
    tools = Tools()
    policy = evidence[1]
    epson = tools.asset("PRN-0007-P1")
    star = next(asset for asset in tools.assets.values() if "starmc" in asset["make"].casefold())
    assert not policy.product_mismatch("Check the Epson TM-T88VI queue", epson)
    assert not policy.product_mismatch("Check the StarMC Print v2 queue", star)
    assert policy.product_mismatch("Check the EpsonTM-T88VI queue", star)
