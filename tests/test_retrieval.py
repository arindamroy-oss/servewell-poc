import pytest

from servewell.kb import load_chunks
from servewell.retrieval import SOP, Retriever


def test_printer_offline_raw_ranking_and_context():
    retriever = Retriever(load_chunks())
    hits = retriever.rank("receipt printer offline not detected USB connection print queue")
    docs = retriever.doc_ranking(hits)
    assert "runbooks/printer-offline.md" in docs[:3]
    context = retriever.assemble(hits)
    assert len({c.chunk_id for c in context.chunks}) == len(context.chunks)
    assert any(c.doc_id == SOP for c in context.chunks)
    assert context.estimated_tokens <= 6000
    forced_cost = sum(len(c.text) + len(c.chunk_id) + 4 for c in context.chunks
                      if c.chunk_id in context.forced_ids)
    capped = retriever.assemble(hits, token_cap=(forced_cost+3)//4 + 20)
    assert capped.dropped_ids
    assert set(capped.forced_ids) <= {c.chunk_id for c in capped.chunks}
    with pytest.raises(ValueError, match="Forced context"):
        retriever.assemble(hits, token_cap=1)


def test_empty_and_no_match():
    with pytest.raises(ValueError, match="empty"):
        Retriever([])
    hits = Retriever(load_chunks()).rank("zzzzunseenword")
    assert all(h.score == 0 for h in hits)
