"""In-memory BM25, raw document ranking and separately auditable context."""
import math
import re
from dataclasses import dataclass

from rank_bm25 import BM25Okapi

from .intake import IncomingTicket
from .kb import Chunk

RETRIEVAL_VERSION = "bm25-v1"
SOP = "sop/escalation-procedure.md"


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", text.lower())


def build_query(ticket: IncomingTicket, subject_weight: int = 2) -> str:
    return " ".join([ticket.subject] * subject_weight + [ticket.description, ticket.category,
        ticket.subcategory, ticket.system_version or ""] + [h.note for h in ticket.ticket_history])


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


@dataclass(frozen=True)
class Context:
    chunks: list[Chunk]
    forced_ids: list[str]
    dropped_ids: list[str]
    estimated_tokens: int


class Retriever:
    def __init__(self, chunks: list[Chunk], *, k1: float = 1.5, b: float = .75):
        if not chunks:
            raise ValueError("KB is empty")
        self.chunks = chunks
        self.index = BM25Okapi([tokenize(c.text) for c in chunks], k1=k1, b=b)

    def rank(self, query: str) -> list[Hit]:
        scores = self.index.get_scores(tokenize(query))
        return sorted([Hit(c, float(score)) for c, score in zip(self.chunks, scores)],
                      key=lambda h: (-h.score, h.chunk.chunk_id))

    @staticmethod
    def doc_ranking(hits: list[Hit]) -> list[str]:
        return list(dict.fromkeys(h.chunk.doc_id for h in hits))

    def assemble(self, hits: list[Hit], *, raw_k: int = 6, token_cap: int = 6000) -> Context:
        raw = [h.chunk for h in hits[:raw_k]]
        runbooks = list(dict.fromkeys(h.chunk.doc_id for h in hits
                        if h.chunk.doc_id.startswith("runbooks/")))[:2]
        forced = [c for c in self.chunks if (
            c.doc_id in runbooks and "when to escalate" in c.heading.lower()) or (
            c.doc_id == SOP and c.heading.lower().startswith("do-not-escalate"))]
        selected = list({c.chunk_id: c for c in raw + forced}.values())
        forced_ids = {c.chunk_id for c in forced}

        def cost(chunks):
            # Include citation identifiers and separators in the conservative char/4 estimate.
            return math.ceil(sum(len(c.text) + len(c.chunk_id) + 4 for c in chunks) / 4)

        dropped = []
        for chunk in reversed(raw):
            if cost(selected) <= token_cap:
                break
            if chunk.chunk_id not in forced_ids:
                selected = [c for c in selected if c.chunk_id != chunk.chunk_id]
                dropped.append(chunk.chunk_id)
        if cost(selected) > token_cap:
            raise ValueError("Forced context alone exceeds the token cap; safe deferral required")
        return Context(selected, sorted(forced_ids), dropped, cost(selected))
