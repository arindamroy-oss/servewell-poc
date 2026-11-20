"""R10 classes A–G: synthetic behavior checks, no ticket-ID decision rules."""
import json
from pathlib import Path

import pytest

from servewell.escalation_criteria import (
    collection_steps,
    criterion_supported,
    filter_criteria,
)
from servewell.guardrails import check_resolution, it_approval_required
from servewell.intake import accept_text
from servewell.kb import chunk_document, load_chunks
from servewell.manifest import fingerprint
from servewell.outcome import resolve_outcome
from servewell.paper_sequence import repair_paper
from servewell.printer_policy import PrinterPolicy
from servewell.prompts import SYSTEM_RESOLUTION, SYSTEM_TRIAGE, Resolution, Step, Triage
from servewell.requester import normalize_display, render_reply


@pytest.fixture(scope="module")
def kb():
    return load_chunks()


def guard(kb, description, steps, *, subject="Printer issue", symptoms=()):
    ticket = accept_text(description).model_copy(update={"subject": subject})
    triage = Triage(inferred_category="Printers", printer_issue=True, model_route="l1_guided", confidence=.95, rationale="procedure", symptoms=list(symptoms))
    result = check_resolution(Resolution(steps=steps), route="l1_guided", ticket=ticket,
        asset=None, sla={}, context=kb, policy=PrinterPolicy(kb), triage=triage)
    return result, resolve_outcome(triage, in_scope=True, top_score=100, guard=result)


def step(kb, doc, text):
    source = next(c for c in kb if c.doc_id==doc and text.replace("**", "") in c.body.replace("**", ""))
    return Step(text=text,citations=[source.chunk_id])


def test_a_criterion_must_come_from_escalation_lines():
    chunks = chunk_document("runbooks/example.md", "# Printer\n## Troubleshooting\n- Manual clearance failed; printer remains non-functional\n## When to Escalate\n- Visible print head damage\n## Information to Collect Before Escalating\n- Manual clearance failed; printer remains non-functional")
    data = {c.chunk_id:c for c in chunks}
    t = accept_text("Manual clearance failed; printer remains non-functional. Visible print head damage.")
    for c in chunks:
        if "Manual clearance failed" in c.body:
            kept, dropped = filter_criteria([Step(text="Manual clearance failed; printer remains non-functional",citations=[c.chunk_id])], t, [], data)
            assert not kept and dropped[0]['reason']=="criterion_not_in_kb_escalation"
    source = next(c for c in chunks if c.heading=="When to Escalate")
    assert filter_criteria([Step(text="Visible print head damage",citations=[source.chunk_id])],t,[],data)[0]


@pytest.mark.parametrize("claim",["Printer does not power on", "LED indicators non-functional", "LEDs not lit", "Self-test fails to print"])
def test_a_failure_states_require_actual_failure(claim):
    assert not criterion_supported(claim,accept_text("Printer powers on normally. No error lights. We have not run a self-test."),[])
    assert criterion_supported(claim,accept_text(claim),[])


def test_b_blank_orientation_precedes_test_and_encoding_is_withheld(kb):
    test = step(kb,"runbooks/printer-wrong-output.md","Run test print (Diagnosis Step 5)")
    encoding = step(kb,"runbooks/printer-wrong-output.md","If set to **UTF-8** or **ASCII**: change to **JIS** (Japanese Industrial Standard)")
    g,o=guard(kb,"Receipts are completely blank with no text.",[test,encoding])
    text="\n".join(s.text for s in g.steps)
    assert text.index('shiny side down') < text.index('Run test print')
    assert 'JIS' not in g.requester_text and any(d['reason']=='encoding_not_for_blank_output' for d in g.dropped_steps)
    assert o.disposition=='draft_guidance'
    g,_=guard(kb,"Receipts are blank and garbled.",[test,encoding])
    assert not any(d['reason']=='encoding_not_for_blank_output' for d in g.dropped_steps)


@pytest.mark.parametrize("text",["In StarMC Print v2, change encoding to JIS.", "StarMC Print v2: set encoding to JIS.", "Toggle the StarMC setting."])
def test_c_starmc_verbs_on_either_side_need_it(text):
    assert it_approval_required(text)
    if text.startswith('Toggle'):
        assert not it_approval_required('Do not '+text[0].lower()+text[1:])


def test_c_negated_starmc_change_is_not_an_instruction():
    assert not it_approval_required('StarMC Print v2: do not change encoding.')
    assert not it_approval_required('Do not change StarMC Print v2 encoding.')
    from servewell.paper_sequence import head_cleaning
    assert not head_cleaning('Do not attempt to clean the thermal head yourself.')
    assert not head_cleaning('Do not clean the printhead.')
    assert not head_cleaning('Our documentation conflicts on cleaning alcohol concentration. Do not clean the print head yourself; ask IT to verify the approved cleaning procedure.')


def test_c_head_cleaning_goes_to_agent_note_and_ipa_conflict_is_reviewed(kb):
    clean=step(kb,'runbooks/pos-printer-integration.md','Ensure **printhead is clean** (use lint-free cloth with 70% isopropyl alcohol if visibly dirty)')
    test=step(kb,'runbooks/printer-wrong-output.md','Run test print (Diagnosis Step 5)')
    g,o=guard(kb,'Receipts are blank.',[clean,test])
    assert not any('70%' in s.text or 'printhead is clean' in s.text for s in g.steps)
    assert 'L1 agent only (FAQ:' in g.work_note and '70%' in g.work_note and '99%' in g.work_note
    assert 'kb_conflict_ipa_concentration' in g.flags and o.review_status=='needs_review'
    assert '70%' not in g.requester_text and '99%' not in g.requester_text
    roller=step(kb,'runbooks/printer-paper-jam.md','If residue is present on the roller, use a **lint-free cloth slightly dampened with isopropyl alcohol (70%)** to gently wipe the roller. Allow to air dry (30 seconds).')
    g,_=guard(kb,'Paper jam.',[roller])
    assert not any(d['reason']=='thermal_head_agent_only' for d in g.dropped_steps)


def test_d_removed_roll_is_reloaded_before_print_including_single_item(kb):
    p=PrinterPolicy(kb)
    for steps in [[Step(text='Remove the paper roll.'),Step(text='Print a test receipt.')], [Step(text='Remove the paper roll, then print a test receipt. Press the feed button.')]]:
        repaired,changed=repair_paper(steps,p)
        text=' '.join(s.text for s in repaired)
        assert changed and text.index('Remove the paper roll') < text.index('Reload the roll and close the cover.') < text.index('print a test receipt' if 'print a test receipt' in text else 'Print a test receipt')
        assert not repair_paper(repaired,p)[1]
    steps=[Step(text='Remove the paper roll.'),Step(text='Inspect the rubber feed roller.'),Step(text='Insert a new paper roll.'),Step(text='Print a test receipt.')]
    fixed,changed=repair_paper(steps,p)
    assert not changed and fixed==steps  # feed roller is a component, not a powered feed action


def test_d_width_replacement_preserves_reload(kb):
    width=step(kb,'runbooks/printer-paper-jam.md','Insert a **fresh 58mm or 80mm thermal paper roll** (verify width matches printer specification).')
    test=step(kb,'runbooks/printer-wrong-output.md','Run test print (Diagnosis Step 5)')
    g,_=guard(kb,'Paper jam.',[width,test])
    assert any(s.text=='Reload the roll and close the cover.' for s in g.steps)
    assert any(d['reason']=='paper_width_replaced' for d in g.dropped_steps)


def test_e_summary_uses_subject_and_discards_normal_state_clause():
    t=accept_text('Printer powers on and feeds paper normally, but prints nothing.').model_copy(update={'subject':'Receipt output blank'})
    tr=Triage(inferred_category='Printers',printer_issue=True,model_route='l1_guided',confidence=.9,rationale='',symptoms=['Printer powers on and feeds paper normally'])
    assert render_reply(t,tr,'',[]).splitlines()[0]=='You reported: "Receipt output blank".'
    tr.symptoms=['Printer powers on and feeds paper normally, but prints nothing']
    assert render_reply(t,tr,'',[]).splitlines()[0]=='You reported: "prints nothing".'


def test_f_list_labels_stop_antecedent_and_duplicate_shutdown(kb):
    assert normalize_display('Check [C4, C6], then [C4,C6].')=='Check, then.'
    p=PrinterPolicy(kb)
    assert "If paper is wrapped around internal components" in p.before(set(),[Step(text='Clear the jam')])
    assert 'stop and contact' not in p.before({'runbooks/printer-paper-jam.md'},[Step(text='Verify power')])
    off=Step(text='Power off the printer immediately to prevent further damage.',citations=[next(c.chunk_id for c in kb if c.doc_id=='faq/printers-faq.md' and 'Power off the printer immediately' in c.body)])
    test=step(kb,'runbooks/printer-wrong-output.md','Run test print (Diagnosis Step 5)')
    g,_=guard(kb,'Blank receipts.',[off,test])
    assert any(d['reason']=='duplicate_power_prerequisite' for d in g.dropped_steps)
    assert not any(s.text==off.text for s in g.steps)


def test_g_collection_is_verbatim_from_cited_runbook_only(kb):
    source=next(c for c in kb if c.doc_id=='runbooks/printer-wrong-output.md' and 'Escalation Criteria' in c.heading)
    data={c.chunk_id:c for c in kb}
    results=collection_steps([Step(text='criterion',citations=[source.chunk_id])],data)
    assert results and all(s.text in data[s.citations[0]].body for s in results)
    assert not collection_steps([],data)
    assert not collection_steps([Step(text='x',citations=['missing'])],data)
    from servewell.prompts import EscalationPackage, SlaDueTimes
    ticket=accept_text('Thermal print head shows visible damage, burn marks, or cracks.')
    criterion=Step(text='Thermal print head shows visible damage, burn marks, or cracks',citations=[source.chunk_id])
    package=EscalationPackage(executive_summary=ticket.description,asset_id='unknown',error_codes='unknown',steps_already_tried='unknown',store_impact='unknown',priority=ticket.priority,sla_due_times=SlaDueTimes(status='unknown'),escalation_criteria=[criterion])
    g=check_resolution(Resolution(escalation=package),route='l2_escalation',ticket=ticket,asset=None,sla={},context=[source],policy=PrinterPolicy(kb))
    assert g.package_valid and g.escalation['recommended_next_steps']
    assert all(s['text'] in data[s['citations'][0]].body.replace('**','') for s in g.escalation['recommended_next_steps'])


def test_prompt_hashes_and_schemas_equal_frozen_v6():
    from servewell.prompts import Resolution, Triage
    manifest=json.loads(Path('eval/manifests/frozen-v6-vertex.json').read_text())['spec']
    assert fingerprint(SYSTEM_TRIAGE)==manifest['prompts']['triage']
    assert fingerprint(SYSTEM_RESOLUTION)==manifest['prompts']['resolution']
    assert fingerprint(Triage.model_json_schema())==manifest['schemas']['triage']
    assert fingerprint(Resolution.model_json_schema())==manifest['schemas']['resolution']
