"""F3 frozen experiment identity and strict resume/readiness verification."""
import hashlib
import json
import os
from dataclasses import asdict
from pathlib import Path

from .config import ROOT, THINKING_LEVELS, Settings
from .data import dataset_hashes
from .history import VISIBILITY_VERSION
from .guardrails import GUARD_VERSION
from .requester import RENDER_VERSION
from .kb import CHUNKER_VERSION, kb_fingerprint
from .outcome import OUTCOME_VERSION
from .printer_policy import POLICY_VERSION
from .prompts import PROMPT_VERSION, Resolution, SYSTEM_RESOLUTION, SYSTEM_TRIAGE, Triage
from .storage import atomic_json, fingerprint, safe_name


def backend_name() -> str:
    value = os.environ.get("SERVEWELL_LLM_BACKEND", "real")
    if value == "fake":
        value = "fake:ok"
    if value not in {"real", "fake:ok", "fake:quota", "fake:timeout", "fake:call2_fail"}:
        raise ValueError("Unsupported SERVEWELL_LLM_BACKEND")
    return value


def readiness(root: Path = ROOT) -> dict:
    path, split = root / "eval/readiness.json", root / "eval/split.json"
    if not path.is_file() or not split.is_file():
        raise ValueError("Recorded readiness and frozen split are required before generation")
    value = json.loads(path.read_text(encoding="utf-8"))
    if value.get("split_sha256") != hashlib.sha256(split.read_bytes()).hexdigest():
        raise ValueError("Readiness split_sha256 mismatch")
    if not all(value.get(k) for k in ("model", "ledger_sha256", "decided_at")) or value.get("tier") not in {"free", "paid"}:
        raise ValueError("Incomplete free/paid readiness record")
    if value.get("thinking_budget") is not None and (not isinstance(value["thinking_budget"], int)
            or isinstance(value["thinking_budget"], bool) or value["thinking_budget"] < 0):
        raise ValueError("thinking_budget must be a nonnegative integer or unset")
    if value.get("thinking_level") is not None:
        reserve = value.get("thinking_output_reserve")
        if value["thinking_level"] not in THINKING_LEVELS or value.get("thinking_budget") is not None:
            raise ValueError("thinking_level must be minimal/low/medium/high and exclusive of thinking_budget")
        if not isinstance(reserve, int) or isinstance(reserve, bool) or reserve <= 0:
            raise ValueError("thinking_level requires a positive integer thinking_output_reserve")
    if "platform" in value and (not isinstance(value["platform"], dict) or value["platform"].get("name") not in {"gemini-api", "vertex"}):
        raise ValueError("Readiness platform must name gemini-api or vertex")
    if value["tier"] == "paid":
        from .spend import validate_paid
        validate_paid(value)
    rpm = value["limits_measured"]["rpm"]
    if value["pacing_seconds"] < 1.25*60/rpm:
        raise ValueError("Readiness pacing is below the approved interval")
    return value


def source_hash(source_root: Path = ROOT) -> str:
    paths = sorted((source_root / "src/servewell").rglob("*.py"))
    paths += [source_root / "pyproject.toml", source_root / "uv.lock"]
    return fingerprint({p.relative_to(source_root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in paths if p.is_file()})


def generation_readiness(root: Path, backend: str) -> dict:
    if backend.startswith("fake:") and not (root / "eval/readiness.json").is_file():
        return {"tier": "free", "model": "fake", "pacing_seconds": 0,
                "key_fingerprint": "offline", "ledger_sha256": "offline",
                "split_sha256": hashlib.sha256((root / "eval/split.json").read_bytes()).hexdigest()}
    return readiness(root)


def build_manifest(settings: Settings | None = None, *, backend=None) -> dict:
    settings = settings or Settings()
    backend = backend or backend_name()
    ready = generation_readiness(settings.root, backend)
    configured = {k: str(v) if isinstance(v, Path) else v for k, v in asdict(settings).items()}
    configured.pop("root"); configured.pop("dataset")
    thinking = settings.thinking_budget if settings.thinking_budget is not None else ready.get("thinking_budget")
    if thinking is None: configured.pop("thinking_budget")
    else: configured["thinking_budget"] = thinking
    level = settings.thinking_level or ready.get("thinking_level")
    if level is not None and thinking is not None:
        raise ValueError("thinking_level and thinking_budget are mutually exclusive")
    if level is None: configured.pop("thinking_level")  # absent keeps older manifest identities unchanged
    else: configured["thinking_level"] = level
    result = {"version": 1, "backend": backend, "model": ready["model"],
            "generation": {"temperature": 0, "triage_max_output_tokens": 2048,
                           "resolution_max_output_tokens": 4096, "thinking": "model default (not overridden)",
                           "timeout_ms": settings.http_timeout_ms, "sdk_attempts": 1, "pacing_seconds": ready["pacing_seconds"]},
            "key_fingerprint": ready["key_fingerprint"], "ledger_sha256": ready["ledger_sha256"],
            "split_sha256": ready["split_sha256"], "dataset_hashes": dataset_hashes(settings.dataset),
            "kb_sha256": kb_fingerprint(settings.dataset), "source_sha256": source_hash(),
            "projection": {"modes": ["snapshot", "fresh"], "version": "f1-r01-v2", "visibility": VISIBILITY_VERSION},
            "chunker": CHUNKER_VERSION, "settings": configured, "retrieval": "bm25", "floor_status": "initial, not dev-calibrated",
            "guard": GUARD_VERSION, "render": RENDER_VERSION, "policy": POLICY_VERSION, "outcome": OUTCOME_VERSION, "prompts_version": PROMPT_VERSION,
            "schemas": {"triage": fingerprint(Triage.model_json_schema()), "resolution": fingerprint(Resolution.model_json_schema())},
            "prompts": {"triage": fingerprint(SYSTEM_TRIAGE), "resolution": fingerprint(SYSTEM_RESOLUTION)},
            "criteria_sha256": hashlib.sha256((settings.root / "docs/pilot-success-criteria.md").read_bytes()).hexdigest(),
            "edge_sha256": hashlib.sha256((settings.root / "eval/edge_expectations.json").read_bytes()).hexdigest()}
    if thinking is not None:
        result["generation"].update(thinking_budget=thinking, thinking=f"numeric budget {thinking}")
        for stage in ("triage", "resolution"):
            result["generation"][f"{stage}_max_output_tokens"] += thinking
    if level is not None:
        reserve = ready.get("thinking_output_reserve")
        if not isinstance(reserve, int) or isinstance(reserve, bool) or reserve <= 0:
            raise ValueError("thinking_level requires a positive integer thinking_output_reserve in readiness")
        result["generation"].update(thinking_level=level, thinking=f"level {level}", thinking_output_reserve=reserve)
        for stage in ("triage", "resolution"):
            result["generation"][f"{stage}_max_output_tokens"] += reserve
    if "platform" in ready:  # absent on Gemini Developer API readiness, keeping older identities unchanged
        result["platform"] = ready["platform"]
    if ready["tier"] == "paid":
        result["billing"] = {key: ready[key] for key in ("tier", "spend_cap_usd", "price_per_million", "pricing_source", "pricing_checked_at")}
    return result


def freeze(name: str, settings: Settings | None = None) -> dict:
    settings = settings or Settings()
    spec = build_manifest(settings)
    result = {"name": safe_name(name), "spec": spec, "hash": fingerprint(spec), "exploratory": False}
    atomic_json(settings.root / f"eval/manifests/{name}.json", result, exclusive=True)
    return result


def load_frozen(name: str, settings: Settings | None = None) -> dict:
    settings = settings or Settings()
    result = json.loads((settings.root / f"eval/manifests/{safe_name(name)}.json").read_text(encoding="utf-8"))
    current = build_manifest(settings)
    if result["hash"] != fingerprint(result["spec"]) or result["hash"] != fingerprint(current):
        raise ValueError("Frozen manifest differs from current source/configuration; resume refused")
    return result


def bind_run(directory: Path, manifest: dict):
    path = directory / "manifest.json"
    if path.exists():
        previous = json.loads(path.read_text(encoding="utf-8"))
        if previous["hash"] != manifest["hash"] or previous["spec"] != manifest["spec"]:
            raise ValueError("Resume manifest mismatch")
    else:
        atomic_json(path, manifest, exclusive=True)
