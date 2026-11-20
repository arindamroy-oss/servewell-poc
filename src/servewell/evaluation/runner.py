"""Checkpointable dev/frozen/edge evaluation over immutable per-ticket outputs."""
import json
import sys
import uuid

from ..agent import Runtime
from ..config import Settings
from ..data import is_pilot, load_tickets
from ..llm import LLM
from ..manifest import build_manifest, load_frozen
from ..storage import atomic_json, fingerprint, safe_name
from .split import load_labels, read_split


def schedule(settings: Settings, split: str, tasks: list[str]) -> list[dict]:
    selected = read_split(settings.root / "eval/split.json")[split]
    tickets, labels = load_tickets(settings.dataset), load_labels(settings.dataset)
    return [{"ticket_id": tid, "task": task, "gold": labels.get(tid, {}).get("correct_routing"),
             "baseline_history_route": "l2_escalation" if any("escalat" in h.note.lower() for h in tickets[tid].ticket_history) else "l1_guided",
             "gold_docs": labels.get(tid, {}).get("relevant_kb_docs", []), "pilot": is_pilot(tickets[tid]),
             "terminal_status": (tickets[tid].status or "").lower() in {"resolved", "closed"}}
            for task in tasks for tid in selected]


def execute(jobs: list[dict], manifest: dict, *, run_id: str, max_calls: int,
            settings: Settings, kind: str, provenance: dict | None = None) -> dict:
    run_id = safe_name(run_id)
    directory = settings.root / "outputs/eval" / run_id
    plan = {"kind": kind, "jobs": jobs, "backend": manifest["spec"]["backend"]}
    if provenance is not None:
        plan["availability_retry"] = provenance
    plan_path = directory / "schedule.json"
    # LLM owns the run writer lock, including schedule/status/output mutation.
    with LLM(directory, manifest, root=settings.root, max_calls=max_calls, evaluation=True) as llm:
        if plan_path.exists():
            if json.loads(plan_path.read_text(encoding="utf-8")) != plan:
                raise ValueError("Resume schedule mismatch")
        else:
            atomic_json(plan_path, plan, exclusive=True)
        planned = len(jobs) + sum(job["pilot"] for job in jobs)
        print(f"Planned request ceiling before retries: {planned}; --max-calls {max_calls}; backend={llm.backend}", file=sys.stderr)
        runtime = Runtime(llm, settings=settings, run_id=run_id, simulate=False)
        completed, exit_code, reason = 0, 0, None
        for job in jobs:
            path = directory / "tickets" / f"{job['task']}-{job['ticket_id']}.json"
            if path.exists():
                completed += 1
                continue
            payload = runtime.tickets[job["ticket_id"]].model_dump(mode="json")
            result = runtime.run_ticket(payload, task=job["task"])
            if result["exit_code"]:
                if result.get("ticket_allowance_exhausted"):
                    atomic_json(path, {**job, "backend": llm.backend, "result": result}, exclusive=True)
                    completed += 1
                exit_code, reason = result["exit_code"], result["outcome"]["failure_reason"]
                break  # trace/ledger preserved; no immutable final output for interrupted ticket
            atomic_json(path, {**job, "backend": llm.backend, "result": result}, exclusive=True)
            completed += 1
        status = {"run_id": run_id, "backend": llm.backend, "kind": kind,
                  "completed": completed, "planned_tickets": len(jobs), "planned_requests_before_retries": planned,
                  "reserved_attempts": len(llm.reserved), "exit_code": exit_code,
                  "status": "complete" if completed == len(jobs) else "partial", "stop_reason": reason}
        if provenance is not None:
            status["source_run_id"] = provenance["source_run_id"]
        atomic_json(directory / "status.json", status)
    return status


def routing(*, task: str, split="dev", max_calls: int, run_id=None, settings=None) -> dict:
    settings = settings or Settings()
    if split != "dev":
        raise ValueError("Candidate test routing is reserved for run-frozen")
    if task not in {"fresh", "snapshot"}:
        raise ValueError("Unknown task")
    run_id = run_id or "dev-" + task + "-" + uuid.uuid4().hex[:10]
    spec = build_manifest(settings)
    manifest = {"name": run_id, "spec": spec, "hash": fingerprint(spec), "exploratory": True}
    return execute(schedule(settings, split, [task]), manifest, run_id=run_id,
                   max_calls=max_calls, settings=settings, kind="routing-dev")


def run_frozen(name: str, *, max_calls: int, settings=None) -> dict:
    settings = settings or Settings()
    manifest = load_frozen(name, settings)
    return execute(schedule(settings, "test", ["snapshot", "fresh"]), manifest,
                   run_id=safe_name(name), max_calls=max_calls, settings=settings, kind="frozen-test")


def edge(name: str, *, max_calls: int, settings=None) -> dict:
    settings = settings or Settings()
    manifest = load_frozen(name, settings)
    return execute(schedule(settings, "edge", ["fresh"]), manifest, run_id=safe_name(name) + "-edge",
                   max_calls=max_calls, settings=settings, kind="edge")
