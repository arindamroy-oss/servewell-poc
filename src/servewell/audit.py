"""Immutable per-ticket runtime traces with field-based secret/label exclusion."""
import uuid
from pathlib import Path
from pydantic import BaseModel

from .config import ROOT
from .storage import atomic_json, safe_name

FORBIDDEN = {"correct_routing", "relevant_kb_docs", "should_escalate", "correct_resolution_summary",
             "expected_agent_action", "evaluator_notes", "chaos_correct_behavior", "escalation_reason",
             "api_key", "GEMINI_API_KEY", "authorization", "cookie", "headers"}


def clean(value):
    if isinstance(value, BaseModel):
        return clean(value.model_dump(mode="json"))
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items() if k not in FORBIDDEN}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value


def write_trace(run_id: str, ticket_id: str, result: dict, root: Path = ROOT) -> Path:
    path = root / "outputs/traces" / safe_name(run_id) / f"{safe_name(ticket_id)}-{uuid.uuid4().hex[:8]}.json"
    atomic_json(path, clean(result), exclusive=True)
    return path
