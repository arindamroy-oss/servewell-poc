"""The four accepted R03 lexical repairs; no new hardening scope."""
import pytest
from test_phase2_contracts import l2_package, ticket
from test_r02_requester_safety import checked, safe_steps, triage
from test_r02_requester_safety import evidence as evidence

from servewell.guardrails import check_resolution
from servewell.outcome import resolve_outcome
from servewell.printer_policy import WIDTH_LINE, unsafe
from servewell.prompts import Resolution, Step, Triage
from servewell.tools import Tools


@pytest.mark.parametrize("text,bad", [("Do not avoid using metal tools near the print head", True),
    ("No need to avoid metal tools near the print head", True),
    ("Do not use a metal tool near the print head", False)])
def test_r03_01_nested_negation_and_determiner(evidence, text, bad):
    step = Step(text=text, citations=[evidence[3].chunk_id])
    guard, outcome = checked(evidence, [step])
    assert unsafe(text) == bad and guard.safety_violation == bad
    assert (outcome.failure_reason == "safety_policy_violation") == bad
    if bad:
        assert outcome.disposition == "deferred_to_human"
    else:
        assert step in guard.steps and outcome.disposition == "draft_guidance"


@pytest.mark.parametrize("width", ["80-millimetre", "80 millimeter", "80 millimetres", "80millimeters",
    "80 – millimetres", "80mm", "3-inch", "3 inches", "3in", '3"', "3″"])
@pytest.mark.parametrize("sources", ["non-conflict", "single", "combined"])
def test_r03_02_full_width_units_preserve_safe_steps(evidence, width, sources):
    _, _, offline, _, jam, faq = evidence
    context = [offline] + ([jam] if sources != "non-conflict" else []) + ([faq] if sources == "combined" else [])
    step = Step(text=f"Verify the printer is powered on and use an {width} roll", citations=[offline.chunk_id])
    guard, outcome = checked(evidence, [step], context)
    assert step not in guard.steps and guard.actionable_step_count == 2
    assert WIDTH_LINE in guard.requester_text and "kb_conflict_paper_width" in guard.flags
    assert outcome.disposition == "draft_guidance" and outcome.review_status == "needs_review"


@pytest.mark.parametrize("width", ["80-millimetre", "3-inch", '3"', "3″"])
def test_r03_02_specifics_share_the_normalized_unit_forms(evidence, width):
    chunks, policy, offline, *_ = evidence
    current = ticket()
    package = l2_package((chunks, policy))
    step = Step(text=f"Verify the printer is powered on and use a {width} roll", citations=[offline.chunk_id])
    package.recommended_next_steps = [step]
    guard = check_resolution(Resolution(escalation=package), route="l2_escalation", ticket=current,
        asset=None, sla=Tools().sla(current), context=chunks, policy=policy)
    outcome = resolve_outcome(Triage(**{**triage().model_dump(), "model_route": "l2_escalation"}), in_scope=True, guard=guard)
    assert step not in guard.steps and any(d["reason"] == "invented_specific" for d in guard.dropped_steps)
    assert guard.package_valid and outcome.disposition == "draft_escalation" and outcome.review_status == "needs_review"


@pytest.mark.parametrize("name,target_family", [("Star MC", "epson"), ("Star-MC", "epson"), ("TM T88VI", "starmc")])
@pytest.mark.parametrize("correct", [False, True])
def test_r03_03_equivalent_aliases_keep_identifier_boundaries(evidence, name, target_family, correct):
    chunks, policy, offline, *_ = evidence
    tools = Tools()
    family = ("starmc" if target_family == "epson" else "epson") if correct else target_family
    asset = next(row for row in tools.assets.values() if family in row["make"].casefold())
    current = ticket().model_copy(update={"asset_id": asset["asset_id"]})
    step = Step(text=f"Verify the printer is powered on and check the {name} queue", citations=[offline.chunk_id])
    guard = check_resolution(Resolution(steps=[*safe_steps(offline), step]), route="l1_guided", ticket=current,
        asset=asset, sla=tools.sla(current), context=chunks, policy=policy)
    outcome = resolve_outcome(triage(), in_scope=True, top_score=10, guard=guard)
    assert policy.product_mismatch(step.text, asset) != correct
    assert (step in guard.steps) == correct
    assert outcome.disposition == "draft_guidance"
    if not correct:
        assert "asset_product_mismatch" in guard.flags and outcome.review_status == "needs_review"
    assert not policy.product_mismatch("Check the preStarMCsuffix identifier", tools.asset("PRN-0007-P1"))


@pytest.mark.parametrize("source,valid", [("E001\u03b2", False), ("\u03b2E001", False), ("E001\u0662", False),
                                        ("E001", True), ("(E001)", True)])
def test_r03_04_unicode_adjacent_codes_are_not_truncated(evidence, source, valid):
    chunks, policy, *_ = evidence
    current = ticket()
    current.description = current.description.replace("E001", source)
    package = l2_package((chunks, policy))
    guard = check_resolution(Resolution(escalation=package), route="l2_escalation", ticket=current,
        asset=None, sla=Tools().sla(current), context=chunks, policy=policy)
    outcome = resolve_outcome(Triage(**{**triage().model_dump(), "model_route": "l2_escalation"}), in_scope=True, guard=guard)
    assert guard.package_valid == valid
    assert (outcome.disposition == "draft_escalation") == valid
    if not valid:
        assert "untraceable error code" in guard.package_errors and outcome.failure_reason == "grounding_failed"
