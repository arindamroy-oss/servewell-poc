import hashlib
import json

from servewell.config import ROOT
from servewell.evaluation.baselines import evaluate_baselines
from servewell.evaluation.retrieval_eval import ranking_metrics
from servewell.evaluation.split import read_split


def test_frozen_contract_coverage_and_hash():
    expectations = json.loads((ROOT / "eval/edge_expectations.json").read_text(encoding="utf-8"))
    assert {r["ticket_id"] for r in expectations["cases"]} == set(read_split()["edge"])
    assert expectations["criteria_sha256"] == hashlib.sha256((ROOT / "docs/pilot-success-criteria.md").read_bytes()).hexdigest()


def test_baseline_all220_and_split_denominators():
    report = evaluate_baselines()
    full = report["slices"]["all_labeled"]
    assert full["history_rule"]["correct"] == 163
    assert full["majority"]["correct"] == 143
    assert full["majority"]["attempted"] == 220
    assert report["slices"]["test"]["majority"]["attempted"] == 154
    assert report["slices"]["all_labeled_pilot"]["history_rule"]["correct"] == 31


def test_retrieval_metrics_toy_oracle():
    result = ranking_metrics(["a", "b", "c", "d", "e", "f"], {"b", "f"})
    assert result == {"recall@3": .5, "recall@5": .5, "recall@8": 1,
                      "precision@5": .2, "MRR": .5, "hit@3": 1}
    assert ranking_metrics(["a"], set()) == {}
