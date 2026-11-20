"""Fake-embedding checks for RRF, document collapse, and the dev adoption gate."""
import importlib.util
import math
from pathlib import Path

import pytest

from servewell.kb import Chunk
from servewell.retrieval import Hit, Retriever


def load_ablation():
    path = Path(__file__).resolve().parents[1] / "tools" / "eval_hybrid_ablation.py"
    spec = importlib.util.spec_from_file_location("eval_hybrid_ablation", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ABLATION = load_ablation()


def chunk(chunk_id: str, doc_id: str) -> Chunk:
    return Chunk(chunk_id, doc_id, "Title", "Heading", "body", 1, 2)


def test_rrf_uses_one_based_ranks_and_k_60():
    chunks = [chunk("a", "docs/a.md"), chunk("b", "docs/b.md"), chunk("c", "docs/c.md")]
    bm25 = [Hit(chunks[0], 3.0), Hit(chunks[1], 2.0), Hit(chunks[2], 1.0)]
    dense = [Hit(chunks[2], 3.0), Hit(chunks[1], 2.0), Hit(chunks[0], 1.0)]
    fused = ABLATION.hybrid_hits(bm25, dense, k=60)
    scores = {hit.chunk.chunk_id: hit.score for hit in fused}
    assert scores["a"] == pytest.approx((1 / 61) + (1 / 63))
    assert scores["b"] == pytest.approx((1 / 62) + (1 / 62))
    assert scores["c"] == pytest.approx((1 / 63) + (1 / 61))
    assert [hit.chunk.chunk_id for hit in fused] == ["a", "c", "b"]


def test_rrf_rejects_a_truncated_ranking():
    chunks = [chunk("a", "docs/a.md"), chunk("b", "docs/b.md")]
    full = [Hit(chunks[0], 2.0), Hit(chunks[1], 1.0)]
    with pytest.raises(ValueError, match="same chunks"):
        ABLATION.hybrid_hits(full, full[:1])


def test_doc_collapse_keeps_the_best_chunk_of_each_document():
    first = chunk("b", "docs/a.md")
    later = chunk("a", "docs/a.md")
    other = chunk("c", "docs/b.md")
    hits = [Hit(first, 0.9), Hit(other, 0.8), Hit(later, 0.1)]
    assert ABLATION.collapse_docs(hits) == Retriever.doc_ranking(hits) == ["docs/a.md", "docs/b.md"]
    tied = ABLATION.dense_hits([later, first, other], [(1.0, 0.0), (1.0, 0.0), (0.0, 1.0)], [1.0, 0.0])
    assert [hit.chunk.chunk_id for hit in tied] == ["a", "b", "c"]
    assert ABLATION.collapse_docs(tied) == ["docs/a.md", "docs/b.md"]


def test_fake_embeddings_dense_order_hybrid_and_collapse():
    chunks = [chunk("a1", "docs/a.md"), chunk("a2", "docs/a.md"), chunk("b1", "docs/b.md")]
    dense = ABLATION.dense_hits(chunks, [(1.0, 0.0), (0.0, 1.0), (0.6, 0.8)], [1.0, 0.0])
    assert [hit.chunk.chunk_id for hit in dense] == ["a1", "b1", "a2"]
    assert ABLATION.collapse_docs(dense) == ["docs/a.md", "docs/b.md"]
    bm25 = [Hit(chunks[2], 5.0), Hit(chunks[1], 4.0), Hit(chunks[0], 1.0)]
    fused = ABLATION.hybrid_hits(bm25, dense, k=60)
    assert [hit.chunk.chunk_id for hit in fused] == ["b1", "a1", "a2"]
    assert [hit.score for hit in fused] == pytest.approx([
        (1 / 61) + (1 / 62), (1 / 63) + (1 / 61), (1 / 62) + (1 / 63)])
    ranking = ABLATION.collapse_docs(fused)
    assert ranking == ["docs/b.md", "docs/a.md"]
    metrics = ABLATION.ranking_metrics(ranking, {"docs/a.md"})
    assert metrics["hit@3"] == 1
    assert metrics["MRR"] == 0.5
    assert metrics["recall@5"] == 1.0


def test_gate_requires_five_points_of_recall_and_no_mrr_loss():
    base, mrr = 1.0, 0.8
    passed = base + ABLATION.RECALL_GAIN
    just_under = math.nextafter(passed, 0.0)
    assert ABLATION.adoption_gate(base, mrr, passed, mrr)["result"] == "adopt-worthy"
    assert ABLATION.adoption_gate(base, mrr, just_under, mrr)["result"] == "not"
    assert ABLATION.adoption_gate(base, mrr, passed, math.nextafter(mrr, 0.0))["result"] == "not"
    assert ABLATION.adoption_gate(0.50, 0.90, 0.54, 0.99)["result"] == "not"
    record = ABLATION.adoption_gate(0.20, 0.40, 0.26, 0.40)
    assert record["result"] == "adopt-worthy"
    assert record["absolute_recall@5_gain"] == pytest.approx(0.06)


def test_metric_mismatch_and_locks_fail_closed():
    measured = {"raw_macro": {"recall@5": 0.5, "MRR": 0.9}}
    saved = {"raw_macro": {"recall@5": 0.5, "MRR": 1.0}}
    assert ABLATION.metric_mismatches(measured, saved, "overall")
    state = ABLATION.ExperimentState()
    with pytest.raises(ABLATION.ReproductionError):
        ABLATION.require_bm25_reproduction(state)
    with pytest.raises(ABLATION.DecisionLockError):
        ABLATION.require_locked_decision({"split": "dev", "label": "dev decision"})
    locked = ABLATION.require_locked_decision({
        "split": "dev", "label": "dev decision", "decision": "not",
        "decision_locked_at": "2026-11-20T00:00:00+00:00", "gate": {"result": "not"}})
    body = {"decision": "adopt-worthy", "arms": {"hybrid": {"overall": {"raw_macro": {"recall@5": 1.0}}}}}
    document = ABLATION.descriptive_test_document(
        {"split": "dev", "label": "dev decision", "decision": locked["decision"],
         "decision_locked_at": locked["decision_locked_at"], "gate": {"result": "not"}}, body)
    assert document["label"] == "descriptive, decision already locked on dev"
    assert document["decision"] == "not"
    assert document["decision_changes"] is False
    assert document["arms"]["hybrid"]["overall"]["raw_macro"]["recall@5"] == 1.0
