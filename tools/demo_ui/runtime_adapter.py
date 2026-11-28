"""Browser intake and the narrow bridge to the existing run and approval APIs."""

import json
import os
import re
import subprocess
import sys
import uuid
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from servewell.config import DATASET, ROOT, Settings, platform
from servewell.intake import IncomingTicket, accept_json
from servewell.itsm import ITSM
from servewell.manifest import build_manifest, readiness
from servewell.storage import FileLock, fingerprint, read_events

MODES = {"practice", "saved", "live"}
MODEL = "gemini-3.1-flash-lite"
MAX_CALLS = 3
SCENARIOS = (
    ("blank", "Blank receipts · INC-00248", "Recorded L1 guide and reply proposal", "saved", "snapshot", "INC-00248", "frozen-v8-vertex"),
    ("offline", "Printer offline", "Rehearse guidance and approve a simulated reply", "practice", "fresh", {"description": "Receipt printer offline. USB cable is connected.", "store_id": "SW-0007", "asset_id": "PRN-0007-P1", "priority": "P2", "category": "Printers"}, ""),
    ("jam", "Paper jam", "Recorded safety block and printer guidance", "saved", "fresh", "", "demo5"),
    ("handoff", "Undocumented system · INC-00089", "Fixed specialist handoff", "practice", "fresh", "INC-00089", ""),
    ("false-asset", "False asset · INC-00180", "Clarify the affected asset", "practice", "fresh", "INC-00180", ""),
    ("mixed", "IT and salary · INC-00127", "Follow the IT decision and separate HR redirect", "practice", "fresh", "INC-00127", ""),
    ("pos", "POS outside pilot scope", "Show triage without a repair draft", "practice", "fresh", {"description": "POS terminal frozen on the payment screen since the 11am update. We rebooted it once and it is still frozen; card payments are blocked at this register.", "store_id": "SW-0120", "asset_id": "POS-0120-T1", "priority": "P2", "category": "POS"}, ""),
    ("vague", "Vague ticket · INC-00189", "Recorded clarification", "saved", "fresh", "INC-00189", "frozen-v8-vertex-edge"),
    ("ungrounded", "Unsupported escalation", "Recorded deferral after the guard removed the escalation basis", "saved", "fresh", "", "demo1"),
    ("specialist", "Supported escalation · INC-00154", "Recorded specialist package with a supported escalation reason", "saved", "fresh", "INC-00154", "frozen-v8-vertex"),
    ("quota", "Simulated provider quota", "Defer safely when the fake provider refuses a request", "practice", "fresh", {"description": "Receipt printer offline", "asset_id": "PRN-0007-P1", "category": "Printers"}, ""),
)
TICKET_ID = re.compile(r"INC-[0-9]{5}\Z")
FILE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}\Z")
PRIVATE = {"trace", "submitted_by", "contact_phone", "headers", "cookie", "authorization",
           "api_key", "google_api_key", "gemini_api_key", "key_fingerprint", "project_id",
           "correct_routing", "relevant_kb_docs", "evaluator_notes"}
PASTE_FIELDS = set(IncomingTicket.model_fields) - {"observation_time", "flags", "ignored_fields"}
PASTE_FIELDS |= {"status", "resolution_notes"}


class RequestError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class CheckedTicket:
    mode: str
    task: str
    projection: dict
    ticket: IncomingTicket | None = None
    saved: dict | None = None
    backend: str = "fake:ok"


def public(value):
    if isinstance(value, dict):
        return {k: public(v) for k, v in value.items() if k.lower() not in PRIVATE}
    if isinstance(value, list):
        return [public(v) for v in value]
    return value


def _json_object(text):
    def fields(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate JSON field")
        return result

    try:
        payload = json.loads(text, object_pairs_hook=fields)
    except ValueError:
        raise RequestError("Paste one valid ticket JSON object with unique fields.") from None
    if not isinstance(payload, dict):
        raise RequestError("Paste one ticket JSON object.")
    return payload


def check_input(form, evidence):
    mode, task = form.get("mode"), form.get("task")
    kind, raw = form.get("kind"), form.get("input", "")
    source = form.get("source", "")
    metadata = form.get("metadata", {})
    if (set(form) - {"mode", "task", "kind", "input", "source", "metadata"}
            or not all(isinstance(v, str) for v in (mode, task, kind, raw, source))
            or mode not in MODES or task not in {"fresh", "snapshot"}
            or kind not in {"dataset", "text", "json", "scenario"}
            or not isinstance(metadata, dict)):
        raise RequestError("Choose a valid mode, task and ticket input.")
    if (set(metadata) - {"store_id", "asset_id", "category", "priority"}
            or any(not isinstance(v, str) or len(v) > 120 for v in metadata.values())
            or (metadata and kind != "text") or (source and mode != "saved")):
        raise RequestError("Optional fields apply only to free text and saved sources only to Saved mode.")
    backend = "fake:ok"
    payload = None
    if kind == "scenario":
        scenario = next((row for row in SCENARIOS if row[0] == raw), None)
        if scenario is None:
            raise RequestError("Unknown demo scenario.")
        name, _, _, preferred, _, value, preferred_source = scenario
        if name == "quota" and mode == "practice":
            backend = "fake:quota"
        if isinstance(value, dict):
            payload, kind = value, "text"
        elif not value and mode != "saved":
            projection = evidence.saved("", task, preferred_source)["result"]["projection"]
            # A fresh rerun gets a new identity and observation time.
            payload = {k: v for k, v in projection.items() if k in PASTE_FIELDS - {"ticket_id", "date_opened"}}
            kind = "text"
        else:
            raw, kind = value, "dataset"
        if mode == preferred == "saved" and not source:
            source = preferred_source
    if mode == "saved":
        if kind != "dataset":
            raise RequestError("No saved output for pasted text. Choose Practice or Live with this input.", 404)
        saved = evidence.saved(raw.strip().upper(), task, source)
        return CheckedTicket(mode, task, saved["result"]["projection"], saved=saved)
    if kind == "dataset":
        ticket_id = raw.strip().upper()
        if not TICKET_ID.fullmatch(ticket_id):
            raise RequestError("Enter a dataset ID such as INC-00089.")
        path = evidence.dataset / "tickets/train" / f"{ticket_id}.json"
        if not path.is_file():
            raise RequestError("This ticket is absent from the supplied dataset.", 404)
        payload = _json_object(path.read_text(encoding="utf-8"))
    elif task != "fresh":
        raise RequestError("Pasted and unseen tickets use Fresh intake.")
    elif payload is None:
        payload = _json_object(raw) if kind == "json" else {"description": raw, **metadata}
        if set(payload) - PASTE_FIELDS:
            raise RequestError("The ticket contains unsupported fields.")
    if payload.get("priority") not in (None, "", "P1", "P2", "P3", "P4", "unknown"):
        raise RequestError("Priority must be P1, P2, P3, P4 or blank.")
    try:
        ticket = accept_json(payload, task=task)
    except (ValueError, TypeError):
        raise RequestError("Enter a subject or description and valid ticket fields. Timestamps need a timezone.") from None
    if not FILE_ID.fullmatch(ticket.ticket_id) or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", ticket.ticket_id):
        raise RequestError("Use a simple ticket ID with letters, digits, hyphens or underscores.")
    return CheckedTicket(mode, task, ticket.prompt_data(task), ticket, backend=backend)


def new_run(state_parent: Path, mode: str):
    name = "ui-live" if mode == "live" else "ui-practice"
    # The runtime repeats the ID in ledger and trace paths on Windows.
    run_id = f"ui-{'l' if mode == 'live' else 'p'}-{uuid.uuid4().hex[:20]}"
    parent = state_parent.absolute()
    path = parent / name / "runs" / run_id
    if path.resolve() != path:
        raise RequestError("The UI state path redirects outside its designated run directory.", 500)
    path.mkdir(parents=True, exist_ok=False)
    return run_id, path


def _live_configuration(root):
    try:
        ready = readiness(root)
    except (ValueError, OSError, KeyError, TypeError):
        raise RequestError("Live unavailable: recorded readiness or its frozen split is missing or invalid.", 503) from None
    if (ready.get("tier") != "paid" or ready.get("model") != MODEL
            or ready.get("platform", {}).get("name") != "vertex"
            or ready["platform"].get("location") != "global"):
        raise RequestError("Live unavailable: readiness must authorize paid Vertex global for 3.1 Flash-Lite.", 503)
    try:
        selected = platform(root)
    except ValueError:
        raise RequestError("Live unavailable: the active Vertex configuration is incomplete.", 503) from None
    if selected != ready["platform"]:
        raise RequestError("Live unavailable: active platform differs from recorded Vertex readiness.", 503)


def _generate(ticket, task, run_id, run_root, *, config_root=ROOT):
    from servewell.agent import Runtime
    from servewell.llm import LLM

    live = os.environ.get("SERVEWELL_LLM_BACKEND") == "real"
    if live:
        _live_configuration(config_root)
    spec = build_manifest(Settings(root=config_root))
    manifest = {"name": run_id, "spec": spec, "hash": fingerprint(spec), "exploratory": True}
    run_dir = run_root / "outputs/runs" / run_id
    llm = LLM(run_dir, manifest, root=config_root, max_calls=MAX_CALLS)
    llm.cache = run_root / "outputs/llm_cache"
    try:
        with llm:
            result = Runtime(llm, settings=Settings(root=run_root), run_id=run_id).run_ticket(ticket, task=task)
    except ValueError as error:
        if live and ("key fingerprint" in str(error) or str(error) == "GOOGLE_API_KEY is missing for Vertex AI mode"):
            raise RequestError("Live authentication unavailable: the Vertex key is missing or differs from readiness.", 503) from None
        raise
    events = read_events(run_dir / "requests.jsonl")
    auth_status = next((e["http_status"] for e in reversed(events) if e.get("http_status") in (401, 403)), None)
    attempts = [e for e in events if e.get("event") == "attempt_reserved"]
    return {"result": result, "attempts": len(attempts), "auth_status": auth_status,
            "cost_usd": run_cost_usd(config_root, run_id) if live else None}


def run_cost_usd(config_root, run_id):
    """Return only this run's settled charges, without account or project fields."""
    path = config_root / "outputs/spend/ledger.jsonl"
    if not path.is_file():
        return None
    try:
        with FileLock(path.parent / ".lock"):
            events = read_events(path)
        reservations = {event["reservation_id"] for event in events
                        if event.get("event") == "spend_reserved" and event.get("run_id") == run_id}
        settled = {event["reservation_id"]: event for event in events
                   if event.get("event") == "spend_completed" and event.get("reservation_id") in reservations}
        if not reservations or reservations != settled.keys():
            return None
        return float(sum((Decimal(event["charged_usd"]) for event in settled.values()), Decimal(0)))
    except (OSError, ValueError, KeyError, ArithmeticError):
        return None



def run_pipeline(checked, run_id, run_root):
    command = [sys.executable, "-B", str(Path(__file__).resolve()), "run"]
    env = {**os.environ, "SERVEWELL_LLM_BACKEND": "real" if checked.mode == "live" else checked.backend}
    task_input = {"ticket": checked.ticket.model_dump(mode="json"), "task": checked.task,
                  "run_id": run_id, "run_root": str(run_root)}
    child = subprocess.run(command, input=json.dumps(task_input), encoding="utf-8", capture_output=True,
                           cwd=ROOT, env=env, shell=False,
                           creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
                           start_new_session=os.name != "nt")
    try:
        response = json.loads(child.stdout)
    except ValueError:
        raise RequestError("The run ended without a result. Inspect the local run artifacts before retrying.", 503) from None
    if child.returncode or "error" in response:
        raise RequestError(response.get("error", "The runtime could not complete this ticket."), 503)
    return response


def stages(result):
    outcome = result.get("outcome") or {}
    failure = outcome.get("failure_reason") or ""
    triage = result.get("triage") is not None
    model_failure = failure.startswith("llm_") or failure in {"budget_exhausted", "spend_cap_reached"}
    resolution = result.get("raw_resolution") is not None
    guarded = result.get("guard") is not None
    return [
        ("Intake", bool(result.get("projection") or result.get("enrichment") or result.get("context_failure"))),
        ("Enrich", result.get("enrichment") is not None or bool(result.get("context_failure"))),
        ("Retrieve", result.get("retrieval") is not None or bool(result.get("context_failure"))),
        ("Triage", triage or (model_failure and not result.get("context_failure"))),
        ("Precedence", bool(outcome and not result.get("input_error") and not result.get("context_failure"))),
        ("Resolution", resolution or (triage and model_failure)),
        ("Guards", guarded),
    ]


def approve_action(run_root, run_id, ticket_id, action_id):
    sim = ITSM(run_root)
    pending = next((a for a in sim.pending() if a["action_id"] == action_id
                    and a["run_id"] == run_id and a["ticket_id"] == ticket_id), None)
    if not pending:
        raise RequestError("This action is no longer pending in the current run.", 409)
    before = sim.show(ticket_id)
    try:
        applied = sim.decide(action_id, True)
    except (ValueError, OSError):
        state = sim.show(ticket_id)
        if action_id not in state["applied_action_ids"]:
            raise RequestError("Approval could not be verified in the current journal.", 503) from None
        applied = {**pending, "status": "applied"}
    after = sim.show(ticket_id)
    return {"action": applied, "old_version": before["version"], "new_version": after["version"],
            "simulated_ticket": after}


if __name__ == "__main__" and sys.argv[1:] == ["run"]:
    try:
        args = json.load(sys.stdin)
        result = _generate(IncomingTicket.model_validate(args["ticket"]), args["task"], args["run_id"], Path(args["run_root"]))
    except RequestError as exc:
        result = {"error": str(exc)}
    except Exception:
        result = {"error": "Runtime setup or local storage failed. Check readiness and the run directory before retrying."}
    print(json.dumps(result))
