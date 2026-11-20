"""R09 review probes: meaningful positive delivery and adversarial negative boundaries."""
import pytest

from servewell.escalation_criteria import criterion_supported, filter_criteria
from servewell.facts import verify_tried_steps
from servewell.guardrails import it_approval_required
from servewell.impact import verified_impact
from servewell.intake import accept_json, accept_text
from servewell.kb import load_chunks
from servewell.power_sequence import repair_power
from servewell.printer_policy import PrinterPolicy
from servewell.prompts import Step, TriedStep


@pytest.mark.parametrize("text", ["Turn it back on", "Switch the printer on", "Turn it on", "Turn the printer off for 10 seconds, then back on", "Power off, then power on"])
def test_on_phrasings_need_no_redundant_restore(text):
    p=PrinterPolicy(load_chunks())
    steps=[Step(text=text),Step(text="Print a test receipt")]
    out,repaired,unresolved=repair_power("Power off",steps,[],p)
    assert not repaired and not unresolved and out==steps

@pytest.mark.parametrize("text", ["Lift the cover", "Wipe the thermal head", "Clean the roller", "Take out the roll", "Clean with isopropyl", "Reach inside", "Remove the roll", "Press the release lever"])
def test_physical_phrasings_get_explicit_off(text):
    p=PrinterPolicy(load_chunks())
    out,repaired,unresolved=repair_power("",[Step(text=text)],[],p)
    assert repaired and not unresolved and len(out)==3
    assert "off" in out[0].text.lower() or "shuts down" in out[0].text.lower()
    assert "power on" in out[-1].text.lower() or "startup" in out[-1].text.lower()
    assert out[0].citations[0] in p.chunks


def test_conditional_shutdown_does_not_suppress_needed_off():
    p=PrinterPolicy(load_chunks())
    out,repaired,unresolved=repair_power("",[Step(text="If it shuts down, contact IT"),Step(text="Lift the cover")],[],p)
    assert repaired and not unresolved and len(out)==4
    assert out[0].text.startswith("If it shuts down") and ("off" in out[1].text.lower() or "shuts down" in out[1].text.lower())
    out,repaired,unresolved=repair_power("",[Step(text="Disconnect the power cable"),Step(text="Print a test receipt")],[],p)
    assert repaired and not unresolved and len(out)==3 and "Plug in" in out[1].text

@pytest.mark.parametrize("text", ["No escalation required, just advice.", "We do not require on-site support yet.", "Escalation is not needed.", "Please do not escalate this.", "Without remote diagnostics please."])
def test_sop_does_not_invent_declined_request(text):
    p=PrinterPolicy(load_chunks())
    c=next(p.chunks[e.chunk_id] for e in p.entries if e.kind=="escalation")
    assert not filter_criteria([],accept_text(text),[],{},fallback_chunk=c)[0]

@pytest.mark.parametrize("text", ["Please escalate this to L2.", "Escalate this.", "Send a technician.", "We need an on-site visit.", "Request remote diagnostics."])
def test_sop_full_kb_fallback_independent_of_context(text):
    p=PrinterPolicy(load_chunks())
    c=next(p.chunks[e.chunk_id] for e in p.entries if e.kind=="escalation")
    kept,_=filter_criteria([],accept_text(text),[],{},fallback_chunk=c)
    assert kept==[Step(text="Customer requests escalation",citations=[c.chunk_id])]

@pytest.mark.parametrize("note", ["Confirmed asset under warranty. Advised store to restart the printer.", "Advised store to restart the printer. Confirmed asset under warranty.", "Requested that store restart the printer.", "Asked store to restart the printer.", "Store should restart the printer.", "Told to restart the printer."])
def test_advice_is_classified_where_the_copied_action_occurs(note):
    t=accept_json({"description":"Printer offline", "date_opened":"2026-01-01T10:00:00+05:30","ticket_history":[{"timestamp":"2026-01-01T11:00:00+05:30","note":note}]},task="snapshot")
    steps,rejected=verify_tried_steps(t,[TriedStep(text="restart the printer",source_kind="ticket_history",history_index=0)])
    assert not rejected and steps[0].status=="advised"


def test_compound_actions_must_each_have_support():
    t=accept_text("Printer offline")
    attempts=[TriedStep(text="power cycled the printer"),TriedStep(text="checked the paper and cover")]
    assert criterion_supported("Issue persists after power cycle and paper/cover checks",t,attempts)
    assert not criterion_supported("Issue persists once power cycle and driver reinstall",t,attempts)
    assert not criterion_supported("Issue persists after power cycle and paper/cover checks",t,attempts[:1])

@pytest.mark.parametrize("criterion", ["Printer LED is Red", "Multiple printers on the same network are affected", "Error code E010 persists", "Test print is completely blank"])
def test_state_claim_needs_visible_support(criterion):
    assert not criterion_supported(criterion,accept_text("Printer LED is green. Receipt is not blank. No error displayed."),[])

@pytest.mark.parametrize("text",["Reset the settings to defaults", "Change StarMC Print v2 encoding", "Modify StarMC Print v2 settings", "Restore Factory Settings"])
def test_it_gate_changes(text):assert it_approval_required(text)

@pytest.mark.parametrize("text",["Do not uninstall StarMC Print v2.","Do not change StarMC Print v2 encoding."])
def test_it_gate_preserves_prohibitions(text):assert not it_approval_required(text)

@pytest.mark.parametrize("text",["Customers could walk out.","This would stop dinner service.","This may affect orders."])
def test_modal_impact_is_not_asserted(text):assert verified_impact(text,text) is None


def test_jam_stop_only_when_relevant():
    p=PrinterPolicy(load_chunks())
    assert "do not force it" not in p.before({"faq/printers-faq.md"})
    assert "do not force it" in p.before(set(),[Step(text="Remove the paper")])
    assert "do not force it" not in p.before({"runbooks/printer-paper-jam.md"})


@pytest.mark.parametrize("claim,description",[("Printer LED is Red","The printer LED shows Red."),("Error code E010 persists","E010 displayed."),("Multiple printers on the same network are affected","Multiple printers are affected on the same network."),("Blank receipts persist","Receipts are blank.")])
def test_state_claim_positive_controls(claim,description):
    assert criterion_supported(claim,accept_text(description),[])


def test_agent_note_labels_are_distinct_and_not_duplicated():
    from servewell.guardrails import check_resolution
    from servewell.prompts import Resolution
    chunks=load_chunks()
    p=PrinterPolicy(chunks)
    src=next(c for c in chunks if c.doc_id=="faq/printers-faq.md")
    a="Restore Factory Settings"
    b="Install the printer driver"
    g=check_resolution(Resolution(steps=[Step(text=a,citations=[src.chunk_id]),Step(text=b,citations=[src.chunk_id])]),route="l1_guided",ticket=accept_text("Printer offline"),asset=None,sla={},context=chunks,policy=p)
    assert g.work_note.count(a)==1 and g.work_note.count(b)==1
    assert "IT approval required per faq/printers-faq.md" in g.work_note and "L1 agent only (audience rule)" in g.work_note


def test_render_removes_markdown_and_punctuation_spaces():
    from servewell.requester import render_reply
    t=accept_text("Printer offline")
    reply=render_reply(t,None,"Before you start\n- **do not force it** [doc#chunk]",[Step(text="Check connection [C1].",citations=["doc#chunk"])])
    assert "**" not in reply and " ." not in reply and "Check connection." in reply



def test_all29_replay_accounts_for_every_deferral_and_refuses_overwrite(tmp_path,monkeypatch):
    import importlib.util
    import json
    import sys
    from pathlib import Path
    script=Path(__file__).resolve().parents[1]/"tools/replay_v5_quality.py"
    spec=importlib.util.spec_from_file_location("r09_replay_tool",script)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    destination=tmp_path/"replay"
    monkeypatch.setattr(sys,"argv",[str(script),str(destination)])
    module.main()
    result=json.loads((destination/"pilot29.json").read_text())
    assert result["ten_delivered"]==9
    assert result["counts"]=={"L1":{"delivered":17,"deferred":1},"L2":{"delivered":7,"deferred":4}}
    deferred=[x for x in result["cases"] if x["after"]=="deferred_to_human"]
    assert len(deferred)==5 and all(x["justification"] for x in deferred)
    assert all("power_sequence_unresolved" not in x["flags"] for x in result["cases"])
    before=(destination/"README.md").read_bytes()
    with pytest.raises(FileExistsError):
        module.main()
    assert (destination/"README.md").read_bytes()==before
