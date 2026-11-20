"""Offline saved-output regression report. Never calls a model or rewrites original evidence."""
import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from servewell.audit import clean

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_v5_review_regressions import FIXTURES, replay, replay_saved  # noqa: E402 - import from tests path above


def main():
    directory = Path(sys.argv[1]) if len(sys.argv)>1 else ROOT / "outputs/smoke/v6-fix-replay"
    directory.mkdir(parents=True, exist_ok=False)
    report = ["# Offline replay of saved v5 model outputs through current guards; not a model run",
              "These ten cases are seen regression fixtures. No live inference, new routing score, owner usability verdict or freeze is claimed.",
              "Power repairs use verbatim KB quotes. Some old outputs now safely defer because content or escalation criteria cannot be substantiated. The new prompt's model behavior requires a separate dev trial."]
    ten = []
    for path in sorted(FIXTURES.glob("*.json")):
        saved, _ticket, _context, guard, outcome = replay(path)
        ten.append({"case":path.stem,"disposition":outcome.disposition,"failure":outcome.failure_reason,"flags":guard.flags,"package_errors":guard.package_errors,"action_count":guard.actionable_step_count})
        result = {"evidence_type": "offline replay of saved v5 model outputs through current guards; not a model run",
                  "fixture": path.name, "guard": clean(asdict(guard)), "outcome": outcome.model_dump(),
                  "model_work_note_unverified": saved["raw_resolution"].get("work_note", "")}
        (directory / path.name).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        report += [f"## {path.stem}", f"Before: {saved['outcome']['disposition']}. After: {outcome.disposition} / {outcome.failure_reason}.",
                   "### Before (saved v5 draft)"]
        draft = saved["draft"] or {}
        for key in ("requester_reply", "l1_work_note"):
            if key in draft:
                report += [key.replace("_", " ") + ":", draft[key]]
        if draft.get("escalation_package"):
            package = draft["escalation_package"]
            report += ["Specialist summary: " + package["executive_summary"], "Previously asserted criteria:"]
            report += ["- " + c["text"] for c in package["escalation_criteria"]]
        report += ["### After (current deterministic replay)", "Flags: " + (", ".join(guard.flags) or "none")]
        if outcome.disposition == "draft_guidance":
            report += [guard.requester_text, "Internal note:", guard.work_note]
        elif outcome.disposition == "draft_escalation":
            report += ["Specialist summary: " + guard.escalation["executive_summary"], "Supported criteria:"]
            report += ["- " + c["text"] for c in guard.escalation["escalation_criteria"]]
            report += [guard.work_note]
        else:
            report += ["No draft delivered: " + outcome.failure_reason + "; flags=" + ", ".join(guard.flags) + "; package errors=" + ", ".join(guard.package_errors) + f"; actionable steps={guard.actionable_step_count}.", guard.work_note]
        report += ["Dropped steps: " + "; ".join(d["reason"] + ": " + d["text"] for d in guard.dropped_steps),
                   "Dropped criteria: " + "; ".join(d["reason"] + ": " + d["text"] for d in guard.dropped_criteria),
                   "Package errors: " + ", ".join(guard.package_errors)]
    pool = []
    for path in sorted((ROOT / "outputs/eval/frozen-v5-vertex/tickets").glob("*.json")):
        wrapper = json.loads(path.read_text(encoding="utf-8"))
        saved = wrapper["result"]
        if not wrapper.get("pilot") or saved["outcome"]["failure_reason"] != "none" or saved["outcome"]["disposition"] not in {"draft_guidance","draft_escalation"}:
            continue
        _,_,_,guard,outcome = replay_saved(saved)
        route = "L1" if saved["outcome"]["disposition"] == "draft_guidance" else "L2"
        pool.append({"case":path.stem,"route":route,"before":saved["outcome"]["disposition"],"after":outcome.disposition,
                     "failure":outcome.failure_reason,"history_basis": "history_basis" in guard.flags, "flags":guard.flags,"errors":guard.package_errors,"action_count":guard.actionable_step_count,
                     "drops":guard.dropped_steps,"dropped_criteria":guard.dropped_criteria})
    assert Counter(x["route"] for x in pool)=={"L1":18,"L2":11}
    counts = {route:{"delivered":sum(x["after"] in {"draft_guidance","draft_escalation"} for x in pool if x["route"]==route),
                     "deferred":sum(x["after"]=="deferred_to_human" for x in pool if x["route"]==route)} for route in ("L1","L2")}
    delivered = sum(x["disposition"] in {"draft_guidance","draft_escalation"} for x in ten)
    rationales = {
        "fresh-INC-00070": "IT-only factory reset and conflicting numeric widths are withheld; only one supported requester action remains. Do not count inserted power transitions as substantive actions.",
        "fresh-INC-00206": "Print-density adjustment was not verified; urgent attention is not an explicit escalation/remote/on-site request.",
        "fresh-INC-00288": "All-L1 completion and multiple USB disconnect/reconnect cycles are not verified at intake. The quoted device-not-found message is documented in the POS integration runbook, so it is not an unknown-error SOP basis.",
        "snapshot-INC-00206": "Neither density adjustment nor blank output/all resolution steps is supported. History records analyst escalation, not requester escalation; expanding that fallback basis was not authorized. Firmware fact is retained.",
        "snapshot-INC-00288": "Spooler restart/queue clearing and the claimed post-L1 state are not among the verified copied actions. History says L1 troubleshooting completed but not all runbook resolution steps; no requester escalation request. Do not silently invent a different criterion from analyst assessment.",
        "snapshot-INC-00305": "Blank symptom is supported but completion of all Resolution steps is not; history only recommended initial checks. No explicit requester escalation request.",
    }
    for item in pool:
        if item["after"] == "deferred_to_human":
            if any(d["reason"] == "criterion_not_in_kb_escalation" for d in item["dropped_criteria"]):
                item["justification"] = "V7 fail-closed rule: no supported model criterion remains from a cited KB escalation line, and no supported SOP/request/history fallback applies. Human triage required."
            else:
                assert item["case"] in rationales, ("Unexpected new deferral",item)
                item["justification"] = rationales[item["case"]]
    summary = ["## Delivery summary (not a usability score)",f"Ten reviewed cases: {delivered}/10 delivered, {10-delivered}/10 deferred.",
               f"29 previously delivered v5 pilot drafts: L1 {counts['L1']['delivered']}/18 delivered, {counts['L1']['deferred']} deferred; L2 {counts['L2']['delivered']}/11 delivered, {counts['L2']['deferred']} deferred.",
               "| Case | Route | After | Deferral cause |", "|---|---|---|---|"]
    for x in pool:
        cause = "none" if x["after"] != "deferred_to_human" else f"{x['failure']}; {', '.join(x['errors'])}; actions={x['action_count']}; flags={', '.join(x['flags'])}"
        summary.append(f"| {x['case']} | {x['route']} | {x['after']} | {cause} |")
    summary += [f"### Why the {sum(x['after']=='deferred_to_human' for x in pool)} remaining deferrals are retained", "No deferral is retained solely for a missing retrieved repair/SOP quote. These saved-output failures are substantive under the approved deterministic rules; this conservative assessment is reviewable and is not an owner usability verdict."]
    summary += [f"- {x['case']}: {x['justification']}" for x in pool if x["after"] == "deferred_to_human"]
    history_delivered = [x["case"] for x in pool if x["history_basis"] and x["after"] == "draft_escalation"]
    summary += [f"Delivered via attributed snapshot history basis: {len(history_delivered)} ({', '.join(history_delivered) or 'none'}). This is analyst-reported assessment, not proof that every runbook action was done."]
    report[2:2] = summary
    (directory / "pilot29.json").write_text(json.dumps({"label":"offline replay, not model run", "counts":counts,"history_basis_delivered":history_delivered,"ten_delivered":delivered,"ten":ten,"cases":pool},indent=2),encoding="utf-8")
    (directory / "README.md").write_text("\n\n".join(report) + "\n", encoding="utf-8")
    print(f"Offline replay: ten {delivered}/10; L1 {counts['L1']['delivered']}/18; L2 {counts['L2']['delivered']}/11 into {directory}; not model-quality evidence")


if __name__ == "__main__":
    main()
