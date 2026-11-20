"""Disclosed supplementary retry selection and immutable source provenance."""
import json
from dataclasses import replace
from pathlib import Path

from ..storage import fingerprint, safe_name

TRANSIENT = {"llm_server_error", "llm_timeout"}


def job_key(row):
    return row["task"], row["ticket_id"]


def provider_unavailable(row):
    outcome = row["result"]["outcome"]
    return (outcome["failure_reason"] in TRANSIENT and outcome["disposition"] == "deferred_to_human"
            and not outcome.get("delivery_validated"))


def manifest_difference(source: dict, retry: dict) -> dict:
    for manifest in (source, retry):
        if manifest.get("hash") != fingerprint(manifest["spec"]):
            raise ValueError("Invalid manifest fingerprint")
    a, b = source["spec"], retry["spec"]
    changed = {key: {"source": a.get(key), "retry": b.get(key)} for key in a.keys() | b.keys() if a.get(key) != b.get(key)}
    # source_sha256 may differ only because the retry/reporting extension postdates the
    # freeze; it is disclosed in the returned diff (coordinator-verified: only evaluation/ changed).
    if set(changed) - {"key_fingerprint", "source_sha256"}:
        raise ValueError("Retry manifest must match source manifest except key_fingerprint/source_sha256")
    return changed


def complete_run(run_id: str, root: Path, *, allow_stopped_source=False) -> dict:
    """Read only. Never take a source writer lock or repair its evidence."""
    directory = root / "outputs/eval" / safe_name(run_id)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    plan = json.loads((directory / "schedule.json").read_text(encoding="utf-8"))
    status = json.loads((directory / "status.json").read_text(encoding="utf-8"))
    files = [directory / name for name in ("manifest.json", "schedule.json", "status.json")]
    files += sorted((directory / "tickets").glob("*.json"))
    saved = [json.loads(path.read_text(encoding="utf-8")) for path in files[3:]]
    jobs, rows = plan["jobs"], {job_key(row): row for row in saved}
    expected = set(map(job_key, jobs))
    complete = status.get("status") == "complete" and set(rows) == expected
    stopped = (allow_stopped_source and status.get("status") == "partial" and len(rows) < len(jobs)
               and status.get("stop_reason") in {"llm_quota", "budget_exhausted"}
               and status.get("exit_code") == {"llm_quota": 3, "budget_exhausted": 4}[status["stop_reason"]])
    if (not (complete or stopped) or status.get("completed") != len(rows)
            or status.get("planned_tickets") != len(jobs)
            or len(rows) != len(saved) or len(expected) != len(jobs) or not set(rows) <= expected):
        raise ValueError("Run must be complete or an explicitly quota/budget-stopped source; schedule counts must agree")
    for job in jobs:
        row = rows.get(job_key(job))
        if row is not None and any(row.get(key) != value for key, value in job.items()):
            raise ValueError("Saved ticket differs from source schedule")
    manifest_difference(manifest, manifest)
    digest = fingerprint({p.relative_to(directory).as_posix(): fingerprint(p.read_bytes().hex()) for p in files})
    return {"manifest": manifest, "schedule": plan, "status": status, "saved": saved, "digest": digest}


def load_source(source: str, root: Path) -> dict:
    loaded = complete_run(source, root, allow_stopped_source=True)
    if loaded["schedule"]["kind"] not in {"routing-dev", "frozen-test"}:
        raise ValueError("Availability retry requires an original routing run, not an edge or retry run")
    eligible = {job_key(row) for row in loaded["saved"] if provider_unavailable(row)}
    saved_keys = {job_key(row) for row in loaded["saved"]}
    loaded["selected_jobs"] = [
        {**job, "selection_reason": "provider_unavailable" if job_key(job) in eligible else "pending_at_quota_stop"}
        for job in loaded["schedule"]["jobs"] if job_key(job) in eligible or job_key(job) not in saved_keys]
    return loaded


def remaining_jobs(original, rows):
    """Retain original eligibility/reason; never retry recovered or excluded failures."""
    return [job for job in original["selected_jobs"]
            if job_key(job) not in rows or provider_unavailable(rows[job_key(job)])]


def load_chain(source: str, priors, root: Path) -> dict:
    """Validate ordered complete priors once for both selection and reporting."""
    source = safe_name(source)
    priors = [safe_name(name) for name in priors]
    if source in priors or len(set(priors)) != len(priors):
        raise ValueError("Retry chain must contain distinct prior run IDs, never the source")
    original = load_source(source, root)
    rows = {job_key(row): row for row in original["saved"]}
    history, rounds = [], []
    for name in priors:
        retried = complete_run(name, root)
        plan = retried["schedule"]
        provenance = plan.get("availability_retry", {})
        if (plan["kind"] != "availability-retry" or provenance.get("source_run_id") != source
                or provenance.get("source_digest") != original["digest"]
                or provenance.get("source_manifest_hash") != original["manifest"]["hash"]
                or provenance.get("prior_chain", []) != history
                or plan["jobs"] != remaining_jobs(original, rows)
                or provenance.get("manifest_diff") != manifest_difference(original["manifest"], retried["manifest"])):
            raise ValueError("Retry provenance, chain order or selected schedule differs from source")
        rows.update((job_key(row), row) for row in retried["saved"])
        history.append({"run_id": name, "digest": retried["digest"]})
        rounds.append({"run_id": name, **retried})
    return {"source": original, "rows": rows, "prior_chain": history, "rounds": rounds,
            "selected_jobs": remaining_jobs(original, rows)}


def retry_unavailable(source: str, manifest_name: str, *, run_id: str, max_calls: int, settings=None, priors=()) -> dict:
    from ..config import Settings
    from ..manifest import backend_name, build_manifest
    from .runner import execute

    settings = settings or Settings()
    source, run_id = safe_name(source), safe_name(run_id)
    if source == run_id or run_id in priors:
        raise ValueError("Retry run ID must differ from source")
    chain = load_chain(source, priors, settings.root)
    loaded = chain["source"]
    manifest = json.loads((settings.root / "eval/manifests" / f"{safe_name(manifest_name)}.json").read_text(encoding="utf-8"))
    diff = manifest_difference(loaded["manifest"], manifest)
    # Run the recorded settings, not ambient defaults changed since the outage.
    settings = replace(settings, **manifest["spec"]["settings"])
    current = build_manifest(settings)
    # The retry/reporting extension postdates freeze. Disclose its current source
    # hash separately; still check prompts, policy, schemas, data and settings.
    for key in manifest["spec"].keys() | current.keys():
        if key != "source_sha256" and manifest["spec"].get(key) != current.get(key):
            raise ValueError(f"Retry manifest differs from current execution configuration: {key}")
    if backend_name() != manifest["spec"]["backend"]:
        raise ValueError("Retry backend differs from source manifest")
    provenance = {"source_run_id": source, "source_digest": loaded["digest"],
                  "source_manifest_hash": loaded["manifest"]["hash"], "manifest_diff": diff,
                  "execution_source_sha256": current["source_sha256"],
                  "view": "supplementary availability retry; not official"}
    if chain["prior_chain"]:
        provenance["prior_chain"] = chain["prior_chain"]
    return execute(chain["selected_jobs"], manifest, run_id=run_id, max_calls=max_calls,
                   settings=settings, kind="availability-retry", provenance=provenance)
