"""R11 deterministic boundaries with synthetic strings, not incident rules."""
import pytest

from servewell.escalation_criteria import (
    collection_steps,
    criterion_supported,
    filter_criteria,
)
from servewell.guardrails import it_approval_required
from servewell.intake import accept_text
from servewell.kb import chunk_document, load_chunks
from servewell.power_sequence import repair_power
from servewell.printer_policy import PrinterPolicy
from servewell.prompts import Step, TriedStep


@pytest.mark.parametrize('text',[
    'Verify the character encoding settings in the StarMC Print v2 application. If set to UTF-8 or ASCII, change to JIS. If already set to JIS, toggle to UTF-8 for 5 seconds before returning to JIS, then save, apply, and restart the application.',
    'In the StarMC Print v2 software, navigate to Settings -> Printer Configuration and verify the Character Encoding setting. If set to UTF-8 or ASCII, change to JIS. If already set to JIS, toggle to UTF-8 for 5 seconds, then back to JIS.',
    'Under Character Encoding, verify the setting: If set to UTF-8 or ASCII, change to JIS; if already set to JIS, change to UTF-8, wait 5 seconds, and change back to JIS.',
    'Under Character Encoding, verify the setting: if set to UTF-8 or ASCII, change to JIS (Japanese Industrial Standard); if already set to JIS, change to UTF-8, wait 5 seconds, and change back to JIS.',
    'After changing the encoding, click Save and Apply, close the StarMC Print v2 software completely, wait 10 seconds, and reopen it to run a test receipt.',
    'Verify the current character encoding setting in the StarMC Print v2 configuration menu. If set to UTF-8 or ASCII, change it to JIS.',
    'Select JIS as the POS print character set.',
    'Configure the print emulation setting.',
    'Change the code page for POS printing.',
])
def test_c_encoding_modification_is_it_only_across_sentences_and_standalone(text):
    assert it_approval_required(text)


@pytest.mark.parametrize('text',['Do not change the character encoding to JIS.','StarMC Print v2: never toggle the encoding.','Verify the Character Encoding setting.','Select the printer in Device Manager.'])
def test_c_negative_and_readonly_controls(text):
    assert not it_approval_required(text)


@pytest.mark.parametrize('text',[
    "Check the printer status in Windows Device Manager.",
    "Check the Print Spooler service.",
    "Verify the printer is online and powered on.",
    "Verify printer status is Active or Connected in the POS application.",
    "Check the POS settings.",
    "Print a test page.",
    "Verify the printer's network configuration page.",
])
def test_h_host_checks_restore_first_and_finish_on(text):
    kb=load_chunks()
    p=PrinterPolicy(kb)
    steps,changed,unresolved=repair_power('Power off the printer and unplug from wall outlet',[Step(text=text)],kb,p)
    assert changed and not unresolved and steps[0].text=='Plug in the printer and power on'
    assert not repair_power('Power off the printer and unplug from wall outlet',steps,kb,p)[1]


def test_h_final_physical_action_restores_before_finishing():
    kb=load_chunks()
    p=PrinterPolicy(kb)
    steps,changed,unresolved=repair_power('Power off the printer',[Step(text='Open the printer cover and remove paper.')],kb,p)
    assert changed and not unresolved and 'power on' in steps[-1].text.lower()


def test_i_spec_table_stops_omitted_with_traceable_reason():
    p=PrinterPolicy(load_chunks())
    before=p.before({'system-specs/star-printer.md'},[Step(text='Verify the cable')])
    assert 'Do not operate; escalate' not in before and 'Do not attempt repair; escalate' not in before


def test_j_spooler_restart_not_pos_restart():
    t=accept_text('Restarted the POS terminal and cleared the queue. Printer still offline.')
    claim='Printer does not output after spooler restart and queue clearing'
    attempts=[TriedStep(text='Restarted the POS terminal'),TriedStep(text='cleared the queue')]
    assert not criterion_supported(claim,t,attempts)
    attempts[0]=TriedStep(text='Restarted the spooler')
    assert criterion_supported(claim,t,attempts)


def test_g_collection_one_section_cap_six_dedupes():
    chunks=chunk_document('runbooks/one.md','# Printer\n## When to Escalate\n- Hardware damage\n## Information to Collect Before Escalating\n'+'\n'.join('- Collect item '+str(i) for i in [0,0,1,2,3,4,5,6,7]))
    chunks+=chunk_document('runbooks/two.md','# Network\n## When to Escalate\n- Network failure\n## Information to Collect Before Escalating\n- Collect VLAN settings')
    selected=[Step(text='Hardware damage',citations=[chunks[1].chunk_id]),Step(text='Network failure',citations=[chunks[-2].chunk_id])]
    result=collection_steps(selected,{c.chunk_id:c for c in chunks})
    assert len(result)==6 and len({s.text for s in result})==6 and len({s.citations[0] for s in result})==1


def test_faq_jam_line_ignores_negative_jam_status():
    p=PrinterPolicy(load_chunks())
    assert 'jam doesn\'t clear' not in p.before(set(),[Step(text='Verify that the paper is not jammed.')])
    assert 'jam doesn\'t clear' in p.before(set(),[Step(text='Remove the jammed paper.')])


def test_unknown_error_sop_fallback_requires_full_kb_absence():
    kb=load_chunks()
    p=PrinterPolicy(kb)
    t=accept_text("Printer status shows 'Novel Template Error' in maintenance mode.")
    kept,_=filter_criteria([],t,[],p.chunks)
    assert len(kept)==1 and kept[0].text=='Error code not in knowledge base'
    with_known=kb+chunk_document('runbooks/known.md',"# Printer\n## Errors\nNovel Template Error means the template is missing.")
    assert not filter_criteria([],t,[],{c.chunk_id:c for c in with_known})[0]
    assert not filter_criteria([],accept_text('No error message is displayed.'),[],p.chunks)[0]
    documented=[
        "The system displays error message: 'Printer Offline - Unable to establish connection on LPT1'.",
        "The system returns error: 'Printer Device Not Found - Check Connection.'",
    ]
    assert all(not filter_criteria([],accept_text(text),[],p.chunks)[0] for text in documented)


def test_starmc_settings_remnants_follow_the_gated_change():
    from servewell.guardrails import check_resolution
    from servewell.prompts import Resolution, Triage
    kb=load_chunks()
    chunk=next(c for c in kb if c.doc_id=='runbooks/printer-wrong-output.md' and 'Save' in c.body and 'Character Encoding' in c.body)
    power=next(c for c in kb if 'Plug in the printer and power on' in c.body)
    def sourced(text, source=chunk):
        return Step(text=text, citations=[source.chunk_id])
    steps=[
        sourced('On the POS terminal, open StarMC Print v2.'),
        sourced('Navigate to Settings -> Printer Configuration.'),
        sourced('Under Character Encoding, verify the setting: If set to UTF-8 or ASCII, change to JIS.'),
        sourced('Click Save and Apply.'),
        sourced('Close StarMC Print v2 completely and verify in Task Manager that no StarMC process is running.'),
        sourced('Plug in the printer and power on', power),
        sourced('Run a test receipt print.'),
        sourced('Wait 10 seconds, then reopen StarMC Print v2 and run a test receipt print.'),
        sourced('Restart the POS terminal and print a test page.'),
    ]
    ticket=accept_text('Receipts are garbled.')
    triage=Triage(inferred_category='Printers', printer_issue=True, model_route='l1_guided', confidence=.95, rationale='synthetic')
    guard=check_resolution(Resolution(steps=steps), route='l1_guided', ticket=ticket, asset=None, sla={}, context=kb, policy=PrinterPolicy(kb), triage=triage)
    reply=guard.requester_text
    for remnant in ('open StarMC', 'Printer Configuration', 'Save and Apply', 'Close StarMC', 'reopen StarMC', 'change to JIS'):
        assert remnant not in reply
    assert 'test receipt' in reply.lower() or 'test page' in reply.lower()
    assert 'power on' in reply.lower()
    assert 'Restart the POS terminal' in reply
    note=guard.work_note
    assert 'L1 agent only (IT approval required' in note
    assert 'open StarMC' in note and 'Save and Apply' in note


def test_sop_basis_collects_from_the_cited_runbook_not_the_collection_bullet():
    from servewell.guardrails import check_resolution
    from servewell.prompts import EscalationPackage, Resolution, SlaDueTimes, Triage
    kb=load_chunks()
    source=next(c for c in kb if c.doc_id=='runbooks/printer-offline.md' and 'Information to Collect Before Escalating' in c.body)
    bullet='Printer Model and Serial Number: (printed on device label or network configuration page)'
    ticket=accept_text('Please escalate this to L2. The receipt printer is offline.')
    package=EscalationPackage(executive_summary=ticket.description, asset_id='unknown', error_codes='unknown', steps_already_tried='unknown', store_impact='unknown', priority=ticket.priority, sla_due_times=SlaDueTimes(status='unknown'), escalation_criteria=[Step(text=bullet, citations=[source.chunk_id])])
    triage=Triage(inferred_category='Printers', printer_issue=True, model_route='l2_escalation', confidence=.95, rationale='synthetic')
    guard=check_resolution(Resolution(escalation=package), route='l2_escalation', ticket=ticket, asset=None, sla={}, context=[source], policy=PrinterPolicy(kb), triage=triage)
    criteria=[item['text'] for item in guard.escalation['escalation_criteria']]
    assert criteria==['Customer requests escalation']
    steps=guard.escalation['recommended_next_steps']
    assert 1<=len(steps)<=6 and all(item['citations']==[steps[0]['citations'][0]] for item in steps)
    assert any('Serial' in item['text'] for item in steps)


def test_b01_head_wipe_and_alcohol_prep_leave_requester_text():
    from servewell.guardrails import check_resolution
    from servewell.outcome import confirm_delivery, resolve_outcome
    from servewell.paper_sequence import head_cleaning
    from servewell.prompts import Resolution, Triage
    kb=load_chunks()
    policy=PrinterPolicy(kb)
    assert not head_cleaning('If residue is present on the roller, gently wipe the roller with 70% isopropyl alcohol.')
    def sourced(doc, text):
        chunk=next(c for c in kb if c.doc_id==doc and text in c.body.replace('**',''))
        return Step(text=text,citations=[chunk.chunk_id])
    ticket=accept_text('Receipt output is blank.')
    triage=Triage(inferred_category='Printers',printer_issue=True,model_route='l1_guided',confidence=.95,rationale='synthetic')
    raw=Resolution(steps=[
        sourced('runbooks/printer-wrong-output.md','Prepare a lint-free cloth slightly dampened (not wet) with 99% isopropyl alcohol'),
        sourced('runbooks/printer-wrong-output.md','Gently wipe the thermal print head from left to right, using light pressure'),
        sourced('runbooks/printer-wrong-output.md','Run test print (Diagnosis Step 5)'),
    ])
    guard=check_resolution(raw,route='l1_guided',ticket=ticket,asset=None,sla={},context=kb,policy=policy,triage=triage)
    outcome=resolve_outcome(triage,in_scope=True,top_score=100,guard=guard)
    assert 'Gently wipe the thermal print head' not in guard.requester_text
    assert '99%' not in guard.requester_text
    assert 'kb_conflict_ipa_concentration' in guard.flags
    assert any(d['reason']=='thermal_head_agent_only' for d in guard.dropped_steps)
    assert outcome.review_status=='needs_review'
    draft={'requester_reply':guard.requester_text,'l1_work_note':guard.work_note}
    confirm_delivery(outcome,draft,[{'kind':'reply_requester','content':draft}],guard)
    assert 'Gently wipe the thermal print head' not in guard.requester_text


def test_m01_collection_bullets_are_not_escalation_criteria():
    from servewell.escalation_criteria import kb_criterion_supported
    kb=load_chunks()
    source=next(c for c in kb if c.doc_id=='runbooks/printer-offline.md' and 'Information to Collect Before Escalating' in c.body)
    index={source.chunk_id:source}
    claim='Printer Model and Serial Number: (printed on device label or network configuration page)'
    assert not kb_criterion_supported(Step(text=claim,citations=[source.chunk_id]),index)
    real='Hardware malfunction suspected (printer does not power on, LED indicators non-functional, self-test fails to print)'
    assert kb_criterion_supported(Step(text=real,citations=[source.chunk_id]),index)
    ticket=accept_text('Printer powers on normally and its LEDs are lit. The self-test passes. It shows offline on the POS.')
    kept,dropped=filter_criteria([Step(text=claim,citations=[source.chunk_id])],ticket,[],index)
    assert not kept and dropped[0]['reason']=='criterion_not_in_kb_escalation'


@pytest.mark.parametrize('claim',['Printer is not powering on','Hardware malfunction suspected (printer will not turn on)',"Printer won't power on",'Printer does not turn on'])
def test_m02_power_claims_follow_meaning_and_normal_state(claim):
    normal=accept_text('Printer powers on normally and its LEDs are lit. The self-test passes. It shows offline on the POS.')
    assert not criterion_supported(claim,normal,[])
    assert criterion_supported(claim,accept_text(claim),[])
    assert not criterion_supported('Printer does not power on',normal,[])
    assert criterion_supported('Printer does not power on',accept_text('Printer does not power on'),[])


def test_m03_roller_and_holder_are_not_paper_reloads():
    from servewell.guardrails import check_resolution
    from servewell.outcome import resolve_outcome
    from servewell.paper_sequence import repair_paper
    from servewell.prompts import Resolution, Triage
    kb=load_chunks()
    policy=PrinterPolicy(kb)
    steps=[Step(text=t) for t in ['Remove the paper roll.','Replace the feed roller.','Print a test receipt.']]
    repaired,changed=repair_paper(steps,policy)
    text=' '.join(s.text for s in repaired)
    assert changed and text.index('Remove the paper roll')<text.index('Reload the roll')<text.index('Print a test receipt')
    holder,_=repair_paper([Step(text=t) for t in ['Remove the paper roll.','Insert a new roll holder.','Print a test receipt.']],policy)
    assert any(s.text=='Reload the roll and close the cover.' for s in holder)
    untouched,changed=repair_paper([Step(text='Remove the roller cover.')],policy)
    assert not changed and untouched[0].text=='Remove the roller cover.'
    jam=next(c for c in kb if c.doc_id=='runbooks/printer-paper-jam.md' and 'remove the paper roll' in c.body.replace('**','').lower())
    ticket=accept_text('The receipt printer has a paper jam.')
    triage=Triage(inferred_category='Printers',printer_issue=True,model_route='l1_guided',confidence=.95,rationale='synthetic')
    raw=Resolution(steps=[s.model_copy(update={'citations':[jam.chunk_id]}) for s in steps])
    guard=check_resolution(raw,route='l1_guided',ticket=ticket,asset=None,sla={},context=[jam],policy=policy,triage=triage)
    assert resolve_outcome(triage,in_scope=True,top_score=100,guard=guard).disposition=='draft_guidance'
    assert any('Reload the roll' in s.text for s in guard.steps)


def test_m01_bold_collection_labels_fill_real_runbooks():
    kb=load_chunks()
    index={c.chunk_id:c for c in kb}
    offline=next(c for c in kb if c.doc_id=='runbooks/printer-offline.md' and 'Information to Collect Before Escalating' in c.body)
    jam=next(c for c in kb if c.doc_id=='runbooks/printer-paper-jam.md' and 'Information to Collect Before Escalating' in c.body)
    offline_items=collection_steps([Step(text='Hardware malfunction suspected (printer does not power on, LED indicators non-functional, self-test fails to print)',citations=[offline.chunk_id])],index)
    jam_items=collection_steps([Step(text='Print Head Damage: Visible cracks',citations=[jam.chunk_id])],index)
    assert 1<=len(offline_items)<=6 and 1<=len(jam_items)<=6
    assert len({s.citations[0] for s in offline_items})==1
    assert all(s.text.replace('**','') in index[s.citations[0]].body.replace('**','') for s in offline_items+jam_items)
    assert any('Serial' in s.text for s in offline_items)


def test_hyphenated_print_head_wipe_is_agent_only():
    from servewell.guardrails import check_resolution
    from servewell.outcome import confirm_delivery, resolve_outcome
    from servewell.paper_sequence import head_cleaning
    from servewell.prompts import Resolution, Triage
    assert head_cleaning('Gently wipe the thermal print-head from left to right')
    assert head_cleaning('Clean the thermal-head')
    assert not head_cleaning('Gently wipe the roller')
    kb=load_chunks()
    policy=PrinterPolicy(kb)
    wrong=next(c for c in kb if c.doc_id=='runbooks/printer-wrong-output.md' and 'Gently wipe the thermal print head' in c.body)
    steps=[
        Step(text='Gently wipe the thermal print-head from left to right, using light pressure', citations=[wrong.chunk_id]),
        Step(text='Run test print (Diagnosis Step 5)', citations=[wrong.chunk_id]),
    ]
    ticket=accept_text('Receipt output is blank.')
    triage=Triage(inferred_category='Printers', printer_issue=True, model_route='l1_guided', confidence=.95, rationale='synthetic')
    guard=check_resolution(Resolution(steps=steps), route='l1_guided', ticket=ticket, asset=None, sla={}, context=[wrong], policy=policy, triage=triage)
    outcome=resolve_outcome(triage, in_scope=True, top_score=100, guard=guard)
    assert 'print-head' not in guard.requester_text
    assert 'kb_conflict_ipa_concentration' in guard.flags
    if outcome.disposition=='draft_guidance':
        draft={'requester_reply':guard.requester_text,'l1_work_note':guard.work_note}
        confirm_delivery(outcome, draft, [{'kind':'reply_requester','content':draft}], guard)
        assert 'print-head' not in guard.requester_text


def test_terminal_stop_is_not_followed_by_power_on():
    from servewell.guardrails import check_resolution
    from servewell.outcome import resolve_outcome
    from servewell.prompts import Resolution, Triage
    kb=load_chunks()
    policy=PrinterPolicy(kb)
    star=next(c for c in kb if c.doc_id=='system-specs/star-printer.md' and 'E010' in c.body)
    steps=[
        Step(text='Power off the printer.', citations=[star.chunk_id]),
        Step(text='Do not operate; escalate to L2', citations=[star.chunk_id]),
    ]
    ticket=accept_text('Printer reports E010 and a red solid LED.')
    triage=Triage(inferred_category='Printers', printer_issue=True, model_route='l1_guided', confidence=.95, rationale='synthetic')
    guard=check_resolution(Resolution(steps=steps), route='l1_guided', ticket=ticket, asset=None, sla={}, context=[star], policy=policy, triage=triage)
    outcome=resolve_outcome(triage, in_scope=True, top_score=100, guard=guard)
    assert 'Power on and wait' not in guard.requester_text
    assert 'Do not operate' in guard.requester_text
    assert outcome.disposition=='draft_guidance'


def test_collection_bullet_and_denied_damage_are_not_criteria():
    from servewell.escalation_criteria import kb_criterion_supported
    kb=load_chunks()
    jam=next(c for c in kb if c.doc_id=='runbooks/printer-paper-jam.md' and 'Information to Collect Before Escalating' in c.body)
    bullet='Photograph of any visible damage to the print head or internal components.'
    index={jam.chunk_id:jam}
    assert not kb_criterion_supported(Step(text=bullet, citations=[jam.chunk_id]), index)
    ticket=accept_text('The printer has a paper jam. No physical damage was observed.')
    kept, dropped=filter_criteria([Step(text=bullet, citations=[jam.chunk_id])], ticket, [], index)
    assert not kept and dropped[0]['reason']=='criterion_not_in_kb_escalation'
    damage='Print Head Damage: Visible cracks, discoloration, or permanent marks on the thermal print head after jam clearance.'
    assert not criterion_supported(damage, ticket, [])


@pytest.mark.parametrize('claim', [
    'Hardware malfunction suspected (printer cannot be powered on)',
    'Hardware malfunction suspected (printer is unable to power on)',
    "The printer can't be turned on",
    'The printer fails to power on',
])
def test_passive_power_failure_needs_failure_evidence(claim):
    normal=accept_text('Printer powers on normally and its LEDs are lit. The self-test passes. It shows offline on the POS.')
    assert not criterion_supported(claim, normal, [])
    assert criterion_supported(claim, accept_text(claim), [])


def test_paper_holder_guide_and_sensor_are_not_reloads():
    from servewell.paper_sequence import repair_paper
    policy=PrinterPolicy(load_chunks())
    for component in ('Replace the paper roll holder.', 'Insert the paper guide.', 'Replace the paper sensor.'):
        repaired, changed=repair_paper([Step(text=t) for t in ['Remove the paper roll.', component, 'Print a test receipt.']], policy)
        text=' '.join(s.text for s in repaired)
        assert changed and text.index('Remove the paper roll') < text.index('Reload the roll') < text.index('Print a test receipt')


def test_unknown_error_requires_an_observed_code():
    from servewell.escalation_criteria import error_terms, observed_clause
    kb=load_chunks()
    policy=PrinterPolicy(kb)
    for text in (
        'There is no error E987654 on the screen. The printer is offline.',
        'If error E987654 appears, should we escalate? The printer is offline.',
        'Do I need to check for error E987654? The display currently has no error code.',
        'Is error E987654 something I should look for? The printer is offline with no error code.',
    ):
        assert not error_terms(accept_text(text))
        assert not filter_criteria([], accept_text(text), [], policy.chunks)[0]
    question='Do I need to check for error E987654?'
    assert not observed_clause(question)
    kept,_=filter_criteria([], accept_text("The screen shows error E987654."), [], policy.chunks)
    assert len(kept)==1 and kept[0].text=='Error code not in knowledge base'
