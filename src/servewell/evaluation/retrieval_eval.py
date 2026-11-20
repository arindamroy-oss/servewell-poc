"""Raw retrieval and augmented-context metrics, never mixed together."""
from statistics import mean

from ..data import is_pilot, load_tickets
from ..intake import project_ticket
from ..kb import kb_fingerprint, load_chunks
from ..retrieval import Retriever, SOP, build_query
from .split import load_labels, read_split


def ranking_metrics(ranking: list[str], gold: set[str]) -> dict:
    if not gold:
        return {}
    rank = next((i for i, doc in enumerate(ranking, 1) if doc in gold), None)
    return {**{f"recall@{k}": len(set(ranking[:k]) & gold) / len(gold) for k in (3, 5, 8)},
            "precision@5": len(set(ranking[:5]) & gold) / 5,
            "MRR": 1 / rank if rank else 0.0,
            "hit@3": int(bool(set(ranking[:3]) & gold))}


def summarize(rows: list[dict]) -> dict:
    valid = [r for r in rows if r["raw"]]
    def average(key):
        values = [r[key] for r in rows if r[key] is not None]
        return {"mean": mean(values) if values else None, "denominator": len(values)}
    return {"attempted": len(rows), "gold_nonempty": len(valid),
            "raw_macro": {key: mean(r["raw"][key] for r in valid) for key in valid[0]["raw"]} if valid else {},
            "raw_runbook_hit@3": average("raw_runbook_hit@3"),
            "context_recall_with_sop": average("context_recall_with_sop"),
            "context_recall_without_sop": average("context_recall_without_sop"),
            "mean_context_chunks": mean(r["context_chunks"] for r in rows) if rows else None,
            "mean_estimated_tokens": mean(r["estimated_tokens"] for r in rows) if rows else None,
            "dropped_chunks_total": sum(len(r["dropped_ids"]) for r in rows)}


def evaluate_retrieval(split: str = "dev", task: str = "snapshot") -> dict:
    if split != "dev":
        raise ValueError("Test retrieval is reserved for the frozen runner; use --split dev")
    tickets, labels = load_tickets(), load_labels()
    retriever = Retriever(load_chunks())
    rows = []
    for tid in read_split()[split]:
        ticket = tickets[tid]
        gold = set(labels[tid]["relevant_kb_docs"])
        hits = retriever.rank(build_query(project_ticket(ticket, task)))
        ranking = retriever.doc_ranking(hits)
        context = retriever.assemble(hits)
        docs = {c.doc_id for c in context.chunks}
        runbooks = {d for d in gold if d.startswith("runbooks/")}
        without = gold - {SOP}
        rows.append({"ticket_id": tid, "pilot": is_pilot(ticket), "raw": ranking_metrics(ranking, gold),
                     "raw_runbook_hit@3": int(bool(set(ranking[:3]) & runbooks)) if runbooks else None,
                     "context_recall_with_sop": len(docs & gold) / len(gold) if gold else None,
                     "context_recall_without_sop": len((docs - {SOP}) & without) / len(without) if without else None,
                     "raw_doc_ranking": ranking, "context_chunk_ids": [c.chunk_id for c in context.chunks],
                     "context_chunks": len(context.chunks), "estimated_tokens": context.estimated_tokens,
                     "forced_ids": context.forced_ids, "dropped_ids": context.dropped_ids})
    return {"split": split, "task": task, "kb_sha256": kb_fingerprint(),
            "config": {"k1": 1.5, "b": .75, "subject_weight": 2, "raw_k": 6, "token_cap": 6000,
                       "tuning": "none; fixed initial baseline"},
            "metric_definition": "macro means over nonempty gold; raw doc rank=best chunk; precision denominator=5; context excludes SOP from numerator AND gold for without-SOP recall; runbook hit excludes non-runbook gold",
            "overall": summarize(rows), "pilot": summarize([r for r in rows if r["pilot"]]), "rows": rows}
