"""Offline BM25, dense, and hybrid retrieval ablation.

v8 runtime retrieval stays BM25. This script only reads servewell and writes
outputs/smoke and outputs/emb_cache. It does not start, stop, or pull Ollama.

The dev phase asserts the saved BM25 dev metrics before any embedding, then
scores dense and hybrid and writes the locked decision. The test phase scores
nothing on test until that file is present, and it does not change the decision.
"""
import argparse
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

from servewell.config import ROOT
from servewell.data import is_pilot, load_tickets
from servewell.evaluation.retrieval_eval import ranking_metrics
from servewell.evaluation.split import load_labels, read_split
from servewell.intake import project_ticket
from servewell.kb import Chunk, kb_fingerprint, load_chunks
from servewell.retrieval import SOP, Hit, Retriever, build_query

MODEL = "nomic-embed-text"
EMBED_URL = "http://127.0.0.1:11434/api/embed"
TAGS_URL = "http://127.0.0.1:11434/api/tags"
DOCUMENT_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "
RRF_K = 60
RECALL_GAIN = 0.05
TASK = "snapshot"
SAVED_DEV = ROOT / "outputs/eval/offline-phase1/retrieval-dev-snapshot.json"
DEV_DECISION = ROOT / "outputs/smoke/hybrid-ablation-dev.json"
TEST_RESULT = ROOT / "outputs/smoke/hybrid-ablation-test.json"
RAW_KEYS = ("recall@3", "recall@5", "recall@8", "precision@5", "MRR", "hit@3")
TEST_LABEL = "descriptive, decision already locked on dev"


class ReproductionError(RuntimeError):
    """Saved BM25 dev metrics were not reproduced."""


class DecisionLockError(RuntimeError):
    """The dev decision is missing or a later phase would change it."""


class OllamaError(RuntimeError):
    """Local Ollama could not serve nomic-embed-text."""


class ExperimentState:
    def __init__(self):
        self.bm25_dev_reproduced = False


def require_bm25_reproduction(state: ExperimentState) -> None:
    if not state.bm25_dev_reproduced:
        raise ReproductionError(
            "Refusing to embed or score dense/hybrid before the BM25 dev reproduction succeeds")


def normalize(vector: list[float] | tuple[float, ...]) -> tuple[float, ...]:
    if not vector:
        raise ValueError("Cannot normalize an empty embedding")
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        return tuple(0.0 for _ in vector)
    return tuple(value / norm for value in vector)


def dot(left: tuple[float, ...], right: tuple[float, ...]) -> float:
    total = 0.0
    for left_value, right_value in zip(left, right, strict=True):
        total += left_value * right_value
    return total


def dense_hits(chunks: list[Chunk], vectors: list, query_vector: list[float], *,
               vectors_are_normalized: bool = False) -> list[Hit]:
    """Cosine rank over every chunk. Ties break by chunk_id, the same rule as BM25."""
    query = normalize(query_vector)
    prepared = vectors if vectors_are_normalized else [normalize(vector) for vector in vectors]
    if len(prepared) != len(chunks):
        raise ValueError("Dense ranking needs one vector per chunk")
    hits = [Hit(chunk, dot(query, vector)) for chunk, vector in zip(chunks, prepared, strict=True)]
    hits.sort(key=lambda hit: (-hit.score, hit.chunk.chunk_id))
    return hits


def _ranks(hits: list[Hit]) -> dict[str, int]:
    found = {}
    for rank, hit in enumerate(hits, start=1):
        chunk_id = hit.chunk.chunk_id
        if chunk_id in found:
            raise ValueError(f"Duplicate chunk in a ranking: {chunk_id}")
        found[chunk_id] = rank
    return found


def hybrid_hits(bm25: list[Hit], dense: list[Hit], k: int = RRF_K) -> list[Hit]:
    """Reciprocal-rank fusion of two full chunk rankings. Rank starts at 1."""
    if k <= 0:
        raise ValueError("RRF k must be positive")
    left, right = _ranks(bm25), _ranks(dense)
    if set(left) != set(right):
        raise ValueError("RRF expects both rankings to cover the same chunks")
    chunks = {hit.chunk.chunk_id: hit.chunk for hit in bm25}
    fused = [Hit(chunks[chunk_id], (1.0 / (k + rank)) + (1.0 / (k + right[chunk_id])))
             for chunk_id, rank in left.items()]
    fused.sort(key=lambda hit: (-hit.score, hit.chunk.chunk_id))
    return fused


def collapse_docs(hits: list[Hit]) -> list[str]:
    """Best-chunk document ranking used by the saved BM25 eval."""
    return Retriever.doc_ranking(hits)


def adoption_gate(bm25_recall5: float, bm25_mrr: float, hybrid_recall5: float, hybrid_mrr: float) -> dict:
    """Adopt only with at least 0.05 absolute recall@5 and no MRR loss."""
    recall_passed = hybrid_recall5 >= bm25_recall5 + RECALL_GAIN
    mrr_passed = hybrid_mrr >= bm25_mrr
    return {
        "rule": "adopt-worthy only if hybrid overall raw recall@5 >= BM25 + 0.05 absolute AND MRR >= BM25",
        "required_recall@5_gain": RECALL_GAIN,
        "bm25_recall@5": bm25_recall5,
        "hybrid_recall@5": hybrid_recall5,
        "absolute_recall@5_gain": hybrid_recall5 - bm25_recall5,
        "bm25_MRR": bm25_mrr,
        "hybrid_MRR": hybrid_mrr,
        "recall_passed": recall_passed,
        "mrr_passed": mrr_passed,
        "result": "adopt-worthy" if recall_passed and mrr_passed else "not",
    }


def metric_mismatches(measured: dict, saved: dict, label: str) -> list[str]:
    found = []
    for key, expected in saved["raw_macro"].items():
        actual = measured["raw_macro"][key]
        if actual != expected:
            found.append(f"{label} {key}: measured {actual!r} != saved {expected!r}")
    return found


def slice_summary(rows: list[dict], arm: str) -> dict:
    valid = [row for row in rows if row[arm]["metrics"]]
    macro = {key: mean(row[arm]["metrics"][key] for row in valid) for key in RAW_KEYS} if valid else {}
    runbook_values = [row[arm]["runbook_hit@3"] for row in rows if row[arm]["runbook_hit@3"] is not None]
    return {
        "attempted": len(rows),
        "gold_nonempty": len(valid),
        "raw_macro": macro,
        "hit@3": {"count": sum(row[arm]["metrics"]["hit@3"] for row in valid), "denominator": len(valid)},
        "raw_runbook_hit@3": {
            "count": sum(runbook_values),
            "denominator": len(runbook_values),
            "mean": mean(runbook_values) if runbook_values else None,
        },
    }


def nearest_rank(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = math.ceil(fraction * len(ordered)) - 1
    return ordered[min(max(index, 0), len(ordered) - 1)]


def latency_summary(values: list[float]) -> dict:
    if not values:
        return {"n": 0, "mean_s": None, "p50_s": None, "p95_s": None}
    return {"n": len(values), "mean_s": mean(values), "p50_s": nearest_rank(values, 0.50),
            "p95_s": nearest_rank(values, 0.95), "method": "nearest-rank percentile, index ceil(p*n)-1"}


def _latency_seconds(row: dict, arm: str) -> float:
    embed = row["query_embed_s"] or 0.0
    if arm == "bm25":
        return row["bm25"]["search_s"]
    if arm == "dense":
        return embed + row["dense"]["search_s"]
    return embed + row["dense"]["search_s"] + row["hybrid"]["rrf_s"]


def arm_latency(rows: list[dict], arm: str) -> dict:
    includes = {"bm25": "BM25 search only", "dense": "one query embed call plus cosine search",
                "hybrid": "the same query embed call plus cosine search plus RRF"}
    return {"overall": latency_summary([_latency_seconds(row, arm) for row in rows]),
            "pilot": latency_summary([_latency_seconds(row, arm) for row in rows if row["pilot"]]),
            "includes": includes[arm]}


def label_caps(rows: list[dict]) -> dict:
    sizes = [row["gold_count"] for row in rows if row["gold_count"] > 0]

    def ceiling(k):
        return mean(min(k, size) / size for size in sizes) if sizes else None

    return {"tickets": len(rows), "gold_nonempty": len(sizes),
            "multi_doc_labels": sum(size > 1 for size in sizes),
            "labels_longer_than_5": sum(size > 5 for size in sizes),
            "mean_relevant_docs": mean(sizes) if sizes else None,
            "max_relevant_docs": max(sizes) if sizes else None,
            "sop_labels": sum(bool(row["sop_in_gold"]) for row in rows),
            "perfect_recall_ceiling": {"recall@3": ceiling(3), "recall@5": ceiling(5), "recall@8": ceiling(8)}}


def hit_conditional(rows: list[dict], arm: str) -> dict:
    valid = [row for row in rows if row[arm]["metrics"]]
    hits = [row for row in valid if row[arm]["metrics"]["hit@3"] == 1]
    misses = [row for row in valid if row[arm]["metrics"]["hit@3"] == 0]

    def recall(group):
        return mean(row[arm]["metrics"]["recall@5"] for row in group) if group else None

    return {"hit@3_count": len(hits), "miss@3_count": len(misses), "denominator": len(valid),
            "mean_recall@5_when_hit@3": recall(hits), "mean_recall@5_when_miss@3": recall(misses)}


def saved_dev_reference() -> dict:
    payload = json.loads(SAVED_DEV.read_text(encoding="utf-8"))
    return {"kb_sha256": payload["kb_sha256"], "split": payload["split"], "task": payload["task"],
            "overall": {"attempted": payload["overall"]["attempted"],
                        "gold_nonempty": payload["overall"]["gold_nonempty"],
                        "raw_macro": payload["overall"]["raw_macro"],
                        "raw_runbook_hit@3": payload["overall"]["raw_runbook_hit@3"]},
            "pilot": {"attempted": payload["pilot"]["attempted"],
                      "gold_nonempty": payload["pilot"]["gold_nonempty"],
                      "raw_macro": payload["pilot"]["raw_macro"],
                      "raw_runbook_hit@3": payload["pilot"]["raw_runbook_hit@3"]}}


def assert_bm25_dev(overall: dict, pilot: dict, saved: dict, fingerprint: str) -> None:
    found = []
    if saved["split"] != "dev" or saved["task"] != TASK:
        found.append("saved report is not snapshot dev retrieval")
    if fingerprint != saved["kb_sha256"]:
        found.append(f"KB hash {fingerprint} != saved {saved['kb_sha256']}")
    found.extend(metric_mismatches(overall, saved["overall"], "overall"))
    found.extend(metric_mismatches(pilot, saved["pilot"], "pilot"))
    hit, runbook = overall["hit@3"], pilot["raw_runbook_hit@3"]
    saved_runbook = saved["pilot"]["raw_runbook_hit@3"]
    if hit["count"] != 61 or hit["denominator"] != 66:
        found.append(f"overall hit@3 {hit['count']}/{hit['denominator']} != 61/66")
    if runbook["count"] != 8 or runbook["denominator"] != 8:
        found.append(f"pilot runbook hit@3 {runbook['count']}/{runbook['denominator']} != 8/8")
    if saved_runbook["denominator"] != 8 or saved_runbook["mean"] != 1:
        found.append("saved pilot runbook hit is not 8/8")
    if overall["gold_nonempty"] != 66 or pilot["attempted"] != 8:
        found.append("dev population is not 66 overall / 8 pilot")
    if found:
        raise ReproductionError("BM25 dev reproduction mismatch:\n" + "\n".join(found))


def score_bm25(split: str, retriever: Retriever) -> list[dict]:
    tickets, labels = load_tickets(), load_labels()
    rows = []
    for ticket_id in read_split()[split]:
        ticket = tickets[ticket_id]
        gold = set(labels[ticket_id]["relevant_kb_docs"])
        runbooks = {doc for doc in gold if doc.startswith("runbooks/")}
        query = build_query(project_ticket(ticket, TASK))
        started = time.perf_counter()
        hits = retriever.rank(query)
        search_s = time.perf_counter() - started
        ranking = collapse_docs(hits)
        rows.append({
            "ticket_id": ticket_id, "pilot": is_pilot(ticket), "gold_count": len(gold),
            "runbook_gold": len(runbooks), "sop_in_gold": SOP in gold, "gold": gold, "runbooks": runbooks,
            "query": query, "bm25_hits": hits, "query_embed_s": None,
            "bm25": {"metrics": ranking_metrics(ranking, gold),
                     "runbook_hit@3": int(bool(set(ranking[:3]) & runbooks)) if runbooks else None,
                     "search_s": search_s},
        })
    return rows


def reproduce_dev_bm25(state: ExperimentState, retriever: Retriever) -> list[dict]:
    rows = score_bm25("dev", retriever)
    overall, pilot = slice_summary(rows, "bm25"), slice_summary([row for row in rows if row["pilot"]], "bm25")
    assert_bm25_dev(overall, pilot, saved_dev_reference(), kb_fingerprint())
    state.bm25_dev_reproduced = True
    hit, runbook = overall["hit@3"], pilot["raw_runbook_hit@3"]
    print("BM25 dev reproduction exact "
          f"recall@5={overall['raw_macro']['recall@5']:.10f} "
          f"MRR={overall['raw_macro']['MRR']:.10f} "
          f"hit@3={hit['count']}/{hit['denominator']} "
          f"pilot recall@5={pilot['raw_macro']['recall@5']:.10f} "
          f"MRR={pilot['raw_macro']['MRR']} "
          f"runbook hit@3={runbook['count']}/{runbook['denominator']}", flush=True)
    return rows


def pack_arm(hits: list[Hit], row: dict) -> dict:
    ranking = collapse_docs(hits)
    runbooks = row["runbooks"]
    return {"metrics": ranking_metrics(ranking, row["gold"]),
            "runbook_hit@3": int(bool(set(ranking[:3]) & runbooks)) if runbooks else None}


def public_rows(rows: list[dict]) -> list[dict]:
    published = []
    for row in rows:
        published.append({
            "ticket_id": row["ticket_id"], "pilot": row["pilot"], "gold_count": row["gold_count"],
            "runbook_gold": row["runbook_gold"], "sop_in_gold": row["sop_in_gold"],
            "query_embed_s": row["query_embed_s"],
            "bm25": row["bm25"],
            "dense": {"metrics": row["dense"]["metrics"], "runbook_hit@3": row["dense"]["runbook_hit@3"],
                      "search_s": row["dense"]["search_s"]},
            "hybrid": {"metrics": row["hybrid"]["metrics"], "runbook_hit@3": row["hybrid"]["runbook_hit@3"],
                       "rrf_s": row["hybrid"]["rrf_s"]},
        })
    return published


def arm_block(rows: list[dict], arm: str) -> dict:
    return {"overall": slice_summary(rows, arm),
            "pilot": slice_summary([row for row in rows if row["pilot"]], arm),
            "latency_s": arm_latency(rows, arm),
            "hit_conditional_recall@5": hit_conditional(rows, arm)}


def post_json(url: str, payload: dict, timeout: float) -> dict:
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise OllamaError(f"Ollama HTTP {exc.code} at {url}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise OllamaError(
            f"Ollama is unreachable at {url}. This run does not start, stop, or pull Ollama. {exc.reason}") from exc


def get_json(url: str, timeout: float) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise OllamaError(
            f"Ollama is unreachable at {url}. This run does not start, stop, or pull Ollama. {exc.reason}") from exc


def ollama_model() -> dict:
    match = next((item for item in get_json(TAGS_URL, timeout=5).get("models") or []
                  if str(item.get("name", "")).startswith(MODEL)), None)
    if match is None:
        raise OllamaError("Ollama is reachable but nomic-embed-text is not installed. Refusing to pull a model.")
    details = match.get("details") or {}
    return {"name": match.get("name"), "context_length": details.get("context_length"),
            "embedding_length": details.get("embedding_length")}


def embed_texts(texts: list[str], timeout: float = 300) -> tuple[list[list[float]], dict]:
    body = post_json(EMBED_URL, {"model": MODEL, "input": texts, "truncate": False}, timeout=timeout)
    vectors = body.get("embeddings")
    if not isinstance(vectors, list) or len(vectors) != len(texts):
        raise OllamaError("Ollama /api/embed returned a different number of embeddings than inputs")
    checked, width = [], None
    for vector in vectors:
        if not isinstance(vector, list) or not vector:
            raise OllamaError("Ollama /api/embed returned an empty embedding")
        width = width or len(vector)
        if len(vector) != width:
            raise OllamaError("Ollama embeddings changed dimension within a batch")
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value))
               for value in vector):
            raise OllamaError("Ollama returned a non-finite embedding")
        checked.append([float(value) for value in vector])
    return checked, {"prompt_eval_count": body.get("prompt_eval_count"), "dim": width}


def cache_paths(fingerprint: str) -> tuple[Path, Path]:
    directory = ROOT / "outputs/emb_cache"
    return directory / f"{fingerprint}-nomic.json", directory / f"{fingerprint}-nomic.jsonl"


def read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    rows, torn = [], False
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            if index != len(lines) - 1:
                raise OllamaError(f"Embedding cache log is corrupt at {path} line {index + 1}") from None
            torn = True
            break
    if torn:
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8", newline="\n")
    return rows


def load_complete_cache(path: Path, chunks: list[Chunk], fingerprint: str) -> dict | None:
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    if (payload.get("kb_sha256") != fingerprint or payload.get("model") != MODEL
            or payload.get("document_prefix") != DOCUMENT_PREFIX):
        raise OllamaError(f"Embedding cache {path} does not match this experiment. Refusing to use or overwrite it.")
    ids, vectors = payload.get("chunk_ids"), payload.get("embeddings")
    if not payload.get("complete") or ids != [chunk.chunk_id for chunk in chunks] or len(vectors) != len(chunks):
        raise OllamaError(f"Embedding cache {path} is incomplete or ordered differently. Refusing to use it.")
    return payload


def _append_jsonl(path: Path, rows: list[dict]) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def embed_chunks(state: ExperimentState, chunks: list[Chunk], fingerprint: str) -> dict:
    require_bm25_reproduction(state)
    final_path, log_path = cache_paths(fingerprint)
    final_path.parent.mkdir(parents=True, exist_ok=True)
    cached = load_complete_cache(final_path, chunks, fingerprint)
    if cached is not None:
        print(f"embedding cache hit {final_path}", flush=True)
        return cached
    model_info = ollama_model()
    header = {"kind": "header", "model": MODEL, "model_name": model_info["name"], "endpoint": EMBED_URL,
              "document_prefix": DOCUMENT_PREFIX, "query_prefix": QUERY_PREFIX, "truncate": False,
              "kb_sha256": fingerprint, "context_length": model_info["context_length"],
              "embedding_length": model_info["embedding_length"]}
    longest = max(chunks, key=lambda chunk: len(chunk.text))
    started = time.perf_counter()
    probe_vectors, probe_meta = embed_texts([DOCUMENT_PREFIX + longest.text])
    token_count, context = probe_meta["prompt_eval_count"], model_info["context_length"]
    if isinstance(context, int) and isinstance(token_count, int) and token_count >= context:
        raise OllamaError(
            f"Longest chunk {longest.chunk_id} used {token_count} tokens, at or over context {context}. truncate is off.")
    print(f"longest chunk {longest.chunk_id} tokens {token_count} context {context}", flush=True)
    existing = read_jsonl(log_path)
    if existing:
        if existing[0].get("kind") != "header" or any(
                existing[0].get(key) != header[key] for key in ("model", "document_prefix", "kb_sha256", "truncate")):
            raise OllamaError(f"Partial embedding log {log_path} does not match this experiment.")
        done = [item for item in existing[1:] if "embedding" in item]
    else:
        done = []
        _append_jsonl(log_path, [header])
    expected_ids = [chunk.chunk_id for chunk in chunks]
    if [item["chunk_id"] for item in done] != expected_ids[:len(done)]:
        raise OllamaError(f"Partial embedding log {log_path} is not a prefix of the current KB.")
    pending = chunks[len(done):]
    for start in range(0, len(pending), 32):
        batch = pending[start:start + 32]
        vectors, _meta = embed_texts([DOCUMENT_PREFIX + chunk.text for chunk in batch])
        new_rows = [{"chunk_id": chunk.chunk_id, "embedding": vector}
                    for chunk, vector in zip(batch, vectors, strict=True)]
        _append_jsonl(log_path, new_rows)
        done.extend(new_rows)
        print(f"embedded {len(done)}/{len(chunks)}", flush=True)
    if [item["chunk_id"] for item in done] != expected_ids:
        raise OllamaError("Embedded chunk order does not match the KB chunker.")
    payload = {key: value for key, value in header.items() if key != "kind"}
    payload.update({"complete": True, "chunks": len(chunks), "dim": len(done[0]["embedding"]),
                    "index_embed_s": time.perf_counter() - started,
                    "longest_chunk": {"chunk_id": longest.chunk_id, "characters": len(longest.text),
                                      "prompt_eval_count": token_count, "probe_dim": len(probe_vectors[0])},
                    "chunk_ids": [item["chunk_id"] for item in done],
                    "embeddings": [item["embedding"] for item in done]})
    atomic_json(final_path, payload, pretty=False)
    log_path.unlink()
    print(f"wrote embedding cache {final_path}", flush=True)
    return payload


def atomic_json(path: Path, payload: dict, *, pretty: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    text = (json.dumps(payload, indent=2, allow_nan=False) + "\n") if pretty else json.dumps(
        payload, allow_nan=False, separators=(",", ":"))
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def fill_semantic(state: ExperimentState, rows: list[dict], chunks: list[Chunk], vectors: list[list[float]]) -> None:
    require_bm25_reproduction(state)
    prepared = [normalize(vector) for vector in vectors]
    for index, row in enumerate(rows, start=1):
        started = time.perf_counter()
        query_vectors, _meta = embed_texts([QUERY_PREFIX + row["query"]], timeout=120)
        embed_s = time.perf_counter() - started
        started = time.perf_counter()
        dense = dense_hits(chunks, prepared, query_vectors[0], vectors_are_normalized=True)
        search_s = time.perf_counter() - started
        started = time.perf_counter()
        fused = hybrid_hits(row["bm25_hits"], dense)
        rrf_s = time.perf_counter() - started
        row["query_embed_s"] = embed_s
        row["dense"] = pack_arm(dense, row)
        row["dense"]["search_s"] = search_s
        row["hybrid"] = pack_arm(fused, row)
        row["hybrid"]["rrf_s"] = rrf_s
        if index % 10 == 0 or index == len(rows):
            print(f"scored semantic {index}/{len(rows)} {row['ticket_id']}", flush=True)


def document_body(rows: list[dict], cache: dict) -> dict:
    return {
        "task": TASK,
        "query_projection": "build_query(project_ticket(ticket, snapshot)); subject weight 2; no enrichment",
        "kb_sha256": cache["kb_sha256"],
        "embedding": {"model": cache["model"], "model_name": cache["model_name"], "endpoint": cache["endpoint"],
                      "document_prefix": DOCUMENT_PREFIX, "query_prefix": QUERY_PREFIX, "truncate": False,
                      "similarity": "cosine", "dim": cache["dim"], "context_length": cache["context_length"],
                      "chunks": cache["chunks"], "index_embed_s": cache.get("index_embed_s"),
                      "longest_chunk": cache.get("longest_chunk"),
                      "cache": str(cache_paths(cache["kb_sha256"])[0].relative_to(ROOT)).replace("\\", "/")},
        "hybrid": {"method": "reciprocal rank fusion", "k": RRF_K, "rank_base": 1,
                   "scope": "full chunk rankings, then Retriever.doc_ranking"},
        "label_caps": label_caps(rows),
        "arms": {arm: arm_block(rows, arm) for arm in ("bm25", "dense", "hybrid")},
        "rows": public_rows(rows),
    }


def require_locked_decision(payload: dict) -> dict:
    if payload.get("split") != "dev" or payload.get("label") != "dev decision":
        raise DecisionLockError("Dev artifact is not a locked dev decision")
    decision, locked_at = payload.get("decision"), payload.get("decision_locked_at")
    if decision not in {"adopt-worthy", "not"} or not isinstance(locked_at, str) or not locked_at:
        raise DecisionLockError("Dev decision is missing a decision or timestamp")
    gate = payload.get("gate") or {}
    if gate.get("result") != decision:
        raise DecisionLockError("Dev decision does not match its recorded gate result")
    return {"decision": decision, "decision_locked_at": locked_at, "gate": gate}


def descriptive_test_document(locked: dict, body: dict) -> dict:
    decision = require_locked_decision(locked)
    document = {"label": TEST_LABEL, "split": "test", **body}
    document["label"] = TEST_LABEL
    document["decision"] = decision["decision"]
    document["decision_locked_at"] = decision["decision_locked_at"]
    document["decision_source"] = "outputs/smoke/hybrid-ablation-dev.json"
    document["decision_changes"] = False
    document["note"] = TEST_LABEL
    return document


def load_dev_decision() -> dict:
    if not DEV_DECISION.is_file():
        raise DecisionLockError(f"Refusing to score test before the dev decision exists at {DEV_DECISION}")
    payload = json.loads(DEV_DECISION.read_text(encoding="utf-8"))
    require_locked_decision(payload)
    return payload


def write_dev(rows: list[dict], cache: dict) -> dict:
    if DEV_DECISION.is_file():
        raise DecisionLockError(f"Dev decision already locked at {DEV_DECISION}. Refusing to recompute it.")
    if TEST_RESULT.is_file():
        raise DecisionLockError("Test result already exists. Refusing to write a new dev decision after test.")
    overall = slice_summary(rows, "bm25")["raw_macro"]
    hybrid = slice_summary(rows, "hybrid")["raw_macro"]
    gate = adoption_gate(overall["recall@5"], overall["MRR"], hybrid["recall@5"], hybrid["MRR"])
    document = {"label": "dev decision", "split": "dev", "decision": gate["result"],
                "decision_locked_at": datetime.now(timezone.utc).isoformat(), "gate": gate,
                "bm25_reproduction": "exact",
                "bm25_reproduction_source": "outputs/eval/offline-phase1/retrieval-dev-snapshot.json",
                "runtime_retrieval": "BM25 unchanged", **document_body(rows, cache)}
    atomic_json(DEV_DECISION, document, pretty=True)
    print(f"locked dev decision={document['decision']} at {document['decision_locked_at']} file={DEV_DECISION}",
          flush=True)
    return document


def write_test(rows: list[dict], cache: dict, locked_file: dict) -> dict:
    document = descriptive_test_document(locked_file, document_body(rows, cache))
    if document["decision"] != locked_file["decision"] or document["decision_locked_at"] != locked_file["decision_locked_at"]:
        raise DecisionLockError("Test document changed the locked dev decision")
    atomic_json(TEST_RESULT, document, pretty=True)
    print(f"wrote descriptive test result decision={document['decision']} unchanged file={TEST_RESULT}", flush=True)
    return document


def prepare_vectors(state: ExperimentState, chunks: list[Chunk]) -> dict:
    fingerprint = kb_fingerprint()
    if len({chunk.chunk_id for chunk in chunks}) != len(chunks):
        raise ReproductionError("KB chunk ids are not unique")
    return embed_chunks(state, chunks, fingerprint)


def run_dev(state: ExperimentState, retriever: Retriever, chunks: list[Chunk]) -> dict:
    rows = reproduce_dev_bm25(state, retriever)
    if DEV_DECISION.is_file() or TEST_RESULT.is_file():
        raise DecisionLockError("Dev decision is already locked. Refusing to embed or score the dev split again.")
    cache = prepare_vectors(state, chunks)
    fill_semantic(state, rows, chunks, cache["embeddings"])
    return write_dev(rows, cache)


def run_test(state: ExperimentState, retriever: Retriever, chunks: list[Chunk]) -> dict:
    reproduce_dev_bm25(state, retriever)
    locked = load_dev_decision()
    final_path, _log = cache_paths(kb_fingerprint())
    cache = load_complete_cache(final_path, chunks, kb_fingerprint())
    if cache is None:
        raise DecisionLockError("Dev embedding cache is missing. Refusing to embed or score test.")
    rows = score_bm25("test", retriever)
    fill_semantic(state, rows, chunks, cache["embeddings"])
    return write_test(rows, cache, locked)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline BM25 / dense / hybrid ablation. v8 retrieval stays BM25.")
    parser.add_argument("--phase", choices=("dev", "test"), required=True)
    args = parser.parse_args(argv)
    state = ExperimentState()
    chunks = load_chunks()
    retriever = Retriever(chunks)
    if args.phase == "dev":
        run_dev(state, retriever, chunks)
    else:
        run_test(state, retriever, chunks)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ReproductionError, DecisionLockError, OllamaError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(1)
