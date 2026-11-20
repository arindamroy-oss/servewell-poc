"""Partial report bounds with synthetic saved jobs; no project eval artifacts."""
from copy import deepcopy

import pytest

from servewell.evaluation.report import recompute
from servewell.storage import atomic_json


def toy_run(root, saved_count):
    directory = root / "outputs/eval/two-jobs"
    jobs = [{"task": "fresh", "ticket_id": tid, "gold": "l1_guided", "gold_docs": [],
             "pilot": False, "terminal_status": False, "baseline_history_route": "l1_guided"}
            for tid in ("A", "B")]
    atomic_json(directory / "manifest.json", {"hash": "synthetic", "spec": {"backend": "fake:ok"}})
    atomic_json(directory / "schedule.json", {"kind": "routing-dev", "jobs": jobs})
    atomic_json(directory / "status.json", {"status": "complete" if saved_count == 2 else "partial"})
    for index, job in enumerate(jobs[:saved_count]):
        atomic_json(directory / f"tickets/fresh-{job['ticket_id']}.json", {**job, "result": {
            "outcome": {"final_route": "l1_guided" if index == 0 else "l2_escalation",
                "disposition": "triage_only_out_of_scope", "failure_reason": "none", "delivery_validated": False},
            "guard": None, "latency_seconds": index + 1}})


def test_pending_wrong_answer_can_lower_conditional_accuracy(tmp_path):
    toy_run(tmp_path, 1)
    before = recompute("two-jobs", tmp_path)
    partial = before["routing"]["fresh"]["overall"]
    assert (partial["accuracy"]["numerator"], partial["accuracy"]["denominator"]) == (1, 2)
    assert (partial["conditional_accuracy"]["numerator"], partial["conditional_accuracy"]["denominator"]) == (1, 1)
    assert partial["coverage"]["numerator"] == 1
    assert before["partial_lower_bounds"] == ["end_to_end_correct_numerator", "coverage_numerator"]
    assert "partial_metrics_are_lower_bounds" not in before
    assert "conditional accuracy" in before["partial_metrics_note"].lower()
    assert "not lower bounds" in before["partial_metrics_note"].lower()
    saved_partial = deepcopy(before)
    toy_run(tmp_path, 2)
    after = recompute("two-jobs", tmp_path)
    complete = after["routing"]["fresh"]["overall"]
    assert (complete["accuracy"]["numerator"], complete["accuracy"]["denominator"]) == (1, 2)
    assert (complete["conditional_accuracy"]["numerator"], complete["conditional_accuracy"]["denominator"]) == (1, 2)
    assert complete["coverage"]["numerator"] == 2
    assert after["partial_lower_bounds"] == [] and after["pending_tickets"] == 0
    assert before == saved_partial


@pytest.mark.parametrize("saved_count,expected", [(0, ["end_to_end_correct_numerator", "coverage_numerator"]), (2, [])])
def test_bounds_scoped_to_pending_routing_numerators(tmp_path, saved_count, expected):
    toy_run(tmp_path, saved_count)
    report = recompute("two-jobs", tmp_path)
    assert report["partial_lower_bounds"] == expected
    assert not any(word in bound for bound in expected for word in ("conditional", "f1", "precision", "recall", "latency"))
    assert "partial_metrics_are_lower_bounds" not in report
