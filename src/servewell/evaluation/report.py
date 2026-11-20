"""Replay-only reports: no runtime, SDK client, network or generation imports."""
import json
import random
from collections import Counter
from pathlib import Path

from ..config import ROOT
from ..storage import read_events, safe_name
from .edge_eval import edge_metrics
from .metrics import proportion, routing_metrics
from .retrieval_eval import ranking_metrics, summarize


def percentile(values: list[float], fraction: float):
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered)-1)*fraction
    low = int(position)
    return ordered[low] + (ordered[min(low+1, len(ordered)-1)]-ordered[low])*(position-low)


def recompute(run_id: str, root: Path = ROOT) -> dict:
    directory = root / "outputs/eval" / safe_name(run_id)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    schedule = json.loads((directory / "schedule.json").read_text(encoding="utf-8"))
    status = json.loads((directory / "status.json").read_text(encoding="utf-8"))
    saved = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((directory / "tickets").glob("*.json"))]
    events = read_events(directory / "requests.jsonl")
    return summarize_run(run_id, manifest, schedule, status, saved, events, root)


def summarize_run(run_id, manifest, schedule, status, saved, events, root):
    by_key = {(r["task"], r["ticket_id"]): r for r in saved}
    # Pending rows count in planned denominators, but are explicit placeholders,
    # never fabricated completed outputs or candidates for acceptance.
    rows = []
    for job in schedule["jobs"]:
        known = by_key.get((job["task"], job["ticket_id"]))
        outcome = known["result"]["outcome"] if known else {
            "final_route": "human_triage", "disposition": "deferred_to_human", "failure_reason": "llm_not_attempted"}
        rows.append({**job, "outcome": outcome, "saved": known is not None,
                     "draft": known["result"].get("draft") if known else None,
                     "proposed_actions": known["result"].get("proposed_actions", []) if known else []})
    result = {"run_id": run_id, "backend": manifest["spec"]["backend"],
              "quality_evidence": "OFFLINE FAKE wiring only" if manifest["spec"]["backend"].startswith("fake") else "model outputs",
              "status": status, "saved_tickets": len(saved), "planned_tickets": len(rows),
              "pending_tickets": len(rows)-len(saved),
              "partial_lower_bounds": ["end_to_end_correct_numerator", "coverage_numerator"]
                  if len(saved) != len(rows) and schedule["kind"] != "edge" else [],
              "partial_metrics_note": "Only the listed routing numerators are lower bounds under pending completion, "
                  "with fixed scheduled attempted denominators. Conditional accuracy, F1, per-class precision/recall "
                  "and latency describe current populations and are not lower bounds.",
              "manifest_hash": manifest["hash"]}
    if schedule["kind"] == "availability-retry":
        result["view"] = "supplementary retry-only subset; not official"
        result["availability_retry"] = schedule["availability_retry"]
    if schedule["kind"] == "edge":
        expectations = json.loads((root / "eval/edge_expectations.json").read_text(encoding="utf-8"))
        result["edge"] = edge_metrics(saved, expectations)
    else:
        tasks = sorted({r["task"] for r in rows})
        result["routing"] = {}
        for task in tasks:
            selected = [r for r in rows if r["task"] == task]
            result["routing"][task] = {"overall": routing_metrics(selected),
                "pilot": routing_metrics([r for r in selected if r["pilot"]])}
            result["routing"][task]["baselines"] = {
                "majority": proportion(sum(r["gold"] == "l2_escalation" for r in selected), len(selected))}
            if task == "snapshot":
                result["routing"][task]["baselines"]["history_rule"] = proportion(
                    sum(r["baseline_history_route"] == r["gold"] for r in selected), len(selected))
            if task == "snapshot":
                result["routing"][task]["nonterminal"] = routing_metrics([r for r in selected if not r["terminal_status"]])
    retrieval_rows = []
    for item in saved:
        retrieval = item["result"].get("retrieval")
        if not retrieval or not item["gold_docs"]:
            continue
        gold = set(item["gold_docs"])
        sop = "sop/escalation-procedure.md"
        context_docs = {cid.split("#", 1)[0] for cid in retrieval["context_chunk_ids"]}
        without = gold-{sop}
        runbooks = {d for d in gold if d.startswith("runbooks/")}
        ranking = retrieval["raw_doc_ranking"]
        retrieval_rows.append({"task": item["task"], "pilot": item["pilot"],
            "raw": ranking_metrics(ranking, gold),
            "raw_runbook_hit@3": int(bool(set(ranking[:3]) & runbooks)) if runbooks else None,
            "context_recall_with_sop": len(context_docs & gold)/len(gold),
            "context_recall_without_sop": len(context_docs & without)/len(without) if without else None,
            "context_chunks": len(retrieval["context_chunk_ids"]), "estimated_tokens": retrieval["estimated_tokens"],
            "dropped_ids": retrieval["dropped_ids"]})
    result["retrieval"] = {task: {"overall": summarize([r for r in retrieval_rows if r["task"] == task]),
        "pilot": summarize([r for r in retrieval_rows if r["task"] == task and r["pilot"]])}
        for task in sorted({r["task"] for r in retrieval_rows})}
    guards = [r["result"]["guard"] for r in saved if r["result"].get("guard")]
    draft_precision = []
    for item in saved:
        checked = item["result"].get("guard")
        if checked and item["gold_docs"]:
            docs = {cid.split("#", 1)[0] for step in checked["steps"] for cid in step["citations"]}
            if docs: draft_precision.append(len(docs & set(item["gold_docs"]))/len(docs))
    result["guidance"] = {"checked_drafts": len(guards), "supported_steps": sum(len(g["steps"]) for g in guards),
        "dropped_steps": sum(len(g["dropped_steps"]) for g in guards),
        "safety_violations": sum(g["safety_violation"] for g in guards),
        "cited_doc_precision": {"mean": sum(draft_precision)/len(draft_precision) if draft_precision else None,
                                "denominator": len(draft_precision)}, "owner_review": "pending"}
    history_basis_rows = [r for r in saved if "history_basis" in r["result"]["outcome"].get("flags", [])]
    if history_basis_rows:
        result["guidance"]["history_basis"] = {
            "flagged": len(history_basis_rows),
            "delivered_by_task": dict(Counter(r["task"] for r in history_basis_rows
                if r["result"]["outcome"]["disposition"] == "draft_escalation")),
            "interpretation": "Attributed analyst worklog assessment; not verified completion of all runbook steps or model-derived justification"}
    eligible = [r for r in saved if r["pilot"] and r["result"]["outcome"]["failure_reason"] == "none"
                and r["result"]["outcome"]["disposition"] in {"draft_guidance", "draft_escalation"}]
    sampled = random.Random(20261112).sample(eligible, min(10, len(eligible)))
    result["guidance"]["human_review_sample"] = {"seed": 20261112, "target": 10,
        "eligible_count": len(eligible), "shortfall": max(0, 10-len(eligible)), "status": "pending owner review",
        "sample_frame": "saved pilot drafts with failure_reason=none; tasks and L1/L2 mix explicitly listed",
        "items": [{"ticket_id": r["ticket_id"], "task": r["task"],
                   "disposition": r["result"]["outcome"]["disposition"]} for r in sampled]}
    result["failures"] = dict(Counter(r["outcome"]["failure_reason"] for r in rows))
    result["dispositions"] = dict(Counter(r["outcome"]["disposition"] for r in rows))
    result["guidance"]["dropped_step_reasons"] = dict(Counter(d["reason"] for g in guards for d in g["dropped_steps"]))
    latencies = [r["result"]["latency_seconds"] for r in saved]
    result["latency_seconds"] = {"p50": percentile(latencies, .5), "p95": percentile(latencies, .95), "denominator": len(latencies)}
    result["accounting"] = {"reserved_attempts": sum(e["event"] == "attempt_reserved" for e in events),
                            "cache_hits": sum(e["event"] == "cache_hit" for e in events)}
    return result


def with_availability_retry(source: str, retry: str | list[str], root: Path = ROOT) -> dict:
    """Read-only overlay: official denominator and saved source remain intact."""
    from .availability import job_key, load_chain
    from .metrics import unavailable

    retries = [retry] if isinstance(retry, str) else retry
    if not retries:
        raise ValueError("At least one retry is required for a supplementary overlay")
    chain = load_chain(source, retries, root)
    original = chain["source"]
    merged = [chain["rows"][job_key(job)] for job in original["schedule"]["jobs"]]
    official = recompute(source, root)
    overlay_status = {**original["status"], "kind": "availability-retry-overlay", "status": "complete",
                      "completed": len(merged), "exit_code": 0, "stop_reason": None}
    supplementary = summarize_run(source, original["manifest"], original["schedule"], overlay_status, merged,
        read_events(root / "outputs/eval" / safe_name(source) / "requests.jsonl"), root)
    supplementary["view"] = "supplementary availability retry; not official"
    def counts(rows):
        return {"selected": len(rows), "recovered": sum(not unavailable(row["result"]["outcome"]) for row in rows),
                "still_unavailable": sum(unavailable(row["result"]["outcome"]) for row in rows)}
    def by_reason(rows):
        return {reason: counts([row for row in rows if row["selection_reason"] == reason])
                for reason in ("provider_unavailable", "pending_at_quota_stop")}
    rounds = []
    for item in chain["rounds"]:
        events = read_events(root / "outputs/eval" / item["run_id"] / "requests.jsonl")
        provenance = item["schedule"]["availability_retry"]
        rounds.append({"retry_run_id": item["run_id"], **counts(item["saved"]),
                       "by_selection_reason": by_reason(item["saved"]),
                       "attempts_used": sum(e["event"] == "attempt_reserved" for e in events),
                       "manifest_diff": provenance["manifest_diff"],
                       "retry_manifest_hash": item["manifest"]["hash"],
                       "execution_source_sha256": provenance["execution_source_sha256"]})
    selected_rows = [chain["rows"][job_key(job)] for job in original["selected_jobs"]]
    disclosure = {"source_run_id": source, "retry_run_id": retries[-1], "retry_run_ids": list(retries),
        **counts(selected_rows), "by_selection_reason": by_reason(selected_rows), "rounds": rounds,
        "selected_ticket_runs_total": sum(r["selected"] for r in rounds),
        "attempts_used": sum(r["attempts_used"] for r in rounds),
        "manifest_diff": rounds[-1]["manifest_diff"],
        "source_manifest_hash": original["manifest"]["hash"],
        "retry_manifest_hash": rounds[-1]["retry_manifest_hash"],
        "execution_source_sha256": rounds[-1]["execution_source_sha256"],
        "replaced_tickets": [{"task": row["task"], "ticket_id": row["ticket_id"],
                              "selection_reason": row["selection_reason"]} for row in selected_rows],
        "latency_population": "chosen saved results; excludes original failed-attempt time for replaced tickets"}
    supplementary["accounting"] = {"source_reserved_attempts": official["accounting"]["reserved_attempts"],
        "retry_reserved_attempts": disclosure["attempts_used"],
        "total_reserved_attempts": official["accounting"]["reserved_attempts"] + disclosure["attempts_used"]}
    return {"official": official, "supplementary": supplementary, "availability_retry": disclosure}
