"""Dispatch 10c: advice lists, reconnect, attributed history, and pre-freeze boundaries."""
import pytest

from servewell.escalation_criteria import (
    criterion_supported,
    escalation_requested,
)
from servewell.facts import verify_tried_steps
from servewell.guardrails import check_resolution
from servewell.intake import accept_json, accept_text
from servewell.kb import load_chunks
from servewell.power_sequence import repair_power
from servewell.printer_policy import PrinterPolicy
from servewell.prompts import Resolution, Step, Triage, TriedStep


def ticket(note,actor="L1 Agent"):
    return accept_json({"description":"Printer offline", "date_opened":"2026-01-01T10:00:00+05:30",
        "ticket_history":[{"timestamp":"2026-01-01T11:00:00+05:30","actor":actor,"note":note}]},task="snapshot")


def test_advice_governs_all_list_items_until_action_completion():
    t=ticket("Advised: restart the POS, check the cable and reseat the paper. Confirmed asset is under warranty.")
    steps=[TriedStep(text=x,source_kind="ticket_history",history_index=0) for x in ("restart the POS","check the cable","reseat the paper")]
    got,rejected=verify_tried_steps(t,steps)
    assert not rejected and [s.status for s in got]==["advised"]*3
    t=ticket("Advised to restart the printer; store restarted the printer and confirmed success.")
    assert verify_tried_steps(t,[TriedStep(text="restart the printer",source_kind="ticket_history",history_index=0)])[0][0].status=="done"
    t=ticket("Advised to restart the printer; store checked the cable.")
    assert verify_tried_steps(t,[TriedStep(text="restart the printer",source_kind="ticket_history",history_index=0)])[0][0].status=="advised"


def test_unplugged_requires_reconnect_and_repairs_are_idempotent():
    policy=PrinterPolicy(load_chunks())
    out,repaired,bad=repair_power("Power off and unplug from wall outlet",[Step(text="Press the feed button")],[],policy)
    assert repaired and not bad and out[0].text=="Plug in the printer and power on"
    assert out[0].citations and any(e.quote==out[0].text and e.chunk_id==out[0].citations[0] for e in policy.entries)
    assert repair_power("Power off and unplug from wall outlet",out,[],policy)==(out,False,False)

@pytest.mark.parametrize("phrase",["then only check paper", "then online troubleshooting"])
def test_on_prefix_is_not_a_power_event(phrase):
    out,repaired,bad=repair_power("Power off",[Step(text=phrase),Step(text="Print a test receipt")],[],PrinterPolicy(load_chunks()))
    assert repaired and not bad and len(out)==3

@pytest.mark.parametrize("text",["Remote diagnostics are available.","IT said this may need escalation.","Please advise or escalate to L2 if needed.","The manager requests escalation.","We may need an on-site visit."])
def test_mentions_modals_third_party_and_conditional_are_not_requests(text):
    assert not escalation_requested(text)


def test_basic_troubleshooting_needs_two_verified_attempts_and_failed_outcome():
    attempts=[TriedStep(text="rebooted printer"),TriedStep(text="cleared queue")]
    assert criterion_supported("Issue persists after basic troubleshooting",accept_text("Reboot and queue clear without resolution."),attempts)
    assert not criterion_supported("Issue persists after basic troubleshooting",accept_text("Printer offline"),attempts)
    assert not criterion_supported("Issue persists after basic troubleshooting",accept_text("Issue persists"),attempts[:1])
    assert not criterion_supported("Issue persists after all L1 steps",ticket("All L1 steps completed without resolution."),attempts)

@pytest.mark.parametrize("text",["If LED status is red, escalate to L2", "LED status is red", "If multiple printers are affected, escalate"])
def test_conditional_and_state_assertions_need_evidence(text):
    assert not criterion_supported(text,accept_text("Printer LED is green. Only one printer affected."),[])


def test_conditional_jam_positive():
    assert criterion_supported("If paper is wrapped around internal components or the jam doesn't clear easily, stop and contact IT",accept_text("Previous attempt to clear the jam was unsuccessful."),[])


def guarded(t,task="snapshot",criteria=None):
    from servewell.prompts import EscalationPackage, SlaDueTimes
    from servewell.tools import Tools
    chunks=load_chunks()
    policy=PrinterPolicy(chunks)
    package=EscalationPackage(executive_summary=t.subject or t.description,asset_id=t.asset_id or "unknown",error_codes="unknown",steps_already_tried="unknown",store_impact="unknown",priority=t.priority,sla_due_times=SlaDueTimes.from_lookup(Tools().sla(t)),escalation_criteria=criteria or [])
    return check_resolution(Resolution(escalation=package),route="l2_escalation",ticket=t,asset=None,sla=Tools().sla(t),context=[],policy=policy,task=task)


def test_history_basis_is_snapshot_attributed_and_not_an_attempt():
    t=ticket("Escalating to L2 Hardware Support because the issue persists.")
    g=guarded(t)
    assert g.package_valid and "history_basis" in g.flags
    assert g.escalation["escalation_criteria"][0]["text"]=='Worklog (ticket_history[0]) states: "Escalating to L2 Hardware Support because the issue persists."'
    assert g.escalation["steps_already_tried"]=="unknown"
    assert not g.verified_tried_steps
    assert not guarded(t,task="fresh").package_valid
    assert not guarded(t.model_copy(update={"observation_time":t.date_opened})).package_valid
    assert not guarded(ticket("Escalating to L2 because issue persists.",actor="Requester")).package_valid
    assert not guarded(ticket("Recommended: restart printer and check cable.")).package_valid
    assert not guarded(ticket("Do not escalate to L2 yet.")).package_valid
    assert not guarded(ticket("L1 troubleshooting completed.")).package_valid
    assert guarded(ticket("L1 troubleshooting completed without resolution.")).package_valid


def test_history_fallback_cannot_be_spoofed_and_does_not_override_requester_basis():
    t=ticket("Escalating to L2 because issue persists.")
    g=guarded(t,criteria=[Step(text='Worklog (ticket_history[0]) states: "All steps completed"',citations=["made-up"])])
    assert g.package_valid and "history_basis" in g.flags
    assert g.escalation["escalation_criteria"][0]["text"]!='Worklog (ticket_history[0]) states: "All steps completed"'
    t=t.model_copy(update={"description":"Please escalate this to L2."})
    g=guarded(t)
    assert g.package_valid and "history_basis" not in g.flags and g.escalation["escalation_criteria"][0]["text"]=="Customer requests escalation"



def test_history_delivery_is_reported_separately_without_changing_old_report_shape(tmp_path):
    import json

    from test_partial_report_bounds import toy_run

    from servewell.evaluation.report import recompute
    toy_run(tmp_path,2)
    assert "history_basis" not in recompute("two-jobs",tmp_path)["guidance"]
    p=tmp_path/"outputs/eval/two-jobs/tickets/fresh-A.json"
    row=json.loads(p.read_text())
    row["result"]["outcome"].update(flags=["history_basis"],disposition="draft_escalation")
    p.write_text(json.dumps(row))
    metric=recompute("two-jobs",tmp_path)["guidance"]["history_basis"]
    assert metric["flagged"]==1 and metric["delivered_by_task"]=={"fresh":1}


def test_full_runtime_preserves_snapshot_history_boundary(settings,monkeypatch):
    from test_agent import runtime

    from servewell.agent import Runtime
    from servewell.prompts import EscalationPackage, SlaDueTimes
    note="Escalating to L2 because the printer issue persists."
    t=ticket(note)
    payload=t.model_dump(mode="json")
    def transport(stage,evidence,schema):
        if stage=="triage":
            return Triage(inferred_category="Printers",printer_issue=True,model_route="l2_escalation",confidence=.9,rationale="test").model_dump()
        return Resolution(escalation=EscalationPackage(executive_summary="Printer offline",asset_id="unknown",error_codes="unknown",steps_already_tried="unknown",store_impact="unknown",priority="unknown",sla_due_times=SlaDueTimes.from_lookup(evidence["sla"]),escalation_criteria=[])).model_dump()
    payload["asset_id"]="PRN-0007-P1"
    # Keep package ID factual for both modes.
    original=transport
    def actual(stage,evidence,schema):
        result=original(stage,evidence,schema)
        if stage=="resolution":
            result["escalation"]["asset_id"]="PRN-0007-P1"
        return result
    for task in ("snapshot","fresh"):
        with runtime(settings,run_id="boundary-"+task,transport=actual) as llm:
            app=Runtime(llm,settings=settings,run_id="boundary-"+task)
            result=app.run_ticket(payload,task=task)
        if task=="snapshot":
            assert result["outcome"]["disposition"]=="draft_escalation" and "history_basis" in result["outcome"]["flags"]
            assert result["outcome"]["review_status"]=="needs_review"
        else:
            assert result["outcome"]["disposition"]=="deferred_to_human" and "history_basis" not in result["outcome"]["flags"]


@pytest.mark.parametrize("before,steps", [
    ("Unplug the printer. It shuts down.",["Press the feed button"]),
    ("",["Unplug the printer", "Shut down the printer", "Press the feed button"]),
    ("Unplug the printer. Power off.",["Power on", "Print a test receipt"]),
])
def test_unplugged_survives_later_off_until_explicit_reconnect(before,steps):
    policy=PrinterPolicy(load_chunks())
    out,repaired,bad=repair_power(before,[Step(text=t) for t in steps],[],policy)
    assert repaired and not bad
    reconnect=[s for s in out if s.text=="Plug in the printer and power on"]
    assert len(reconnect)==1
    assert repair_power(before,out,[],policy)==(out,False,False)


def test_real_inc00248_before_unplug_then_shutdown_requires_reconnect():
    from test_v5_review_regressions import FIXTURES, replay
    _,_,_,g,outcome=replay(FIXTURES/"snapshot-INC-00248.json")
    assert outcome.disposition=="draft_guidance"
    assert g.before_you_start.index("unplug from wall outlet") < g.before_you_start.index("until it fully shuts down")
    assert g.steps[0].text=="Plug in the printer and power on"
    assert g.steps[0].citations==[next(e.chunk_id for e in PrinterPolicy(load_chunks()).entries if e.kind=="restore_reconnect")]
    assert "Plug in the printer and power on" in g.requester_text
