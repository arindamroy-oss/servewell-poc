"""Local paths and lazy, read-only credential resolution."""
import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values
from pydantic import SecretStr

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "repo/phdata-ml-pc-india-7e93e7a8beac"
THINKING_LEVELS = ("minimal", "low", "medium", "high")


def read_http_timeout_ms() -> int:
    try:
        value = int(os.environ.get("SERVEWELL_HTTP_TIMEOUT_MS", "60000"))
        if value <= 0: raise ValueError
    except ValueError:
        raise ValueError("SERVEWELL_HTTP_TIMEOUT_MS must be a positive integer") from None
    return value


@dataclass(frozen=True)
class Settings:
    root: Path = ROOT
    dataset: Path = DATASET
    raw_k: int = 6
    token_cap: int = 6000
    history_limit: int = 5
    referenced_limit: int = 2
    retrieval_floor: float = 1.0  # kept 2026-11-12: raw BM25 is query-length dependent (short real tickets score 6-25), see docs/evaluation.md
    confidence_threshold: float = .7
    subject_weight: int = 2
    bm25_k1: float = 1.5
    bm25_b: float = .75
    http_timeout_ms: int = field(default_factory=read_http_timeout_ms)
    thinking_budget: int | None = None
    thinking_level: str | None = None  # Gemini 3+: minimal|low|medium|high; thinking_budget is deprecated there

    def __post_init__(self):
        if self.thinking_level is not None and self.thinking_level not in THINKING_LEVELS:
            raise ValueError("thinking_level must be one of minimal, low, medium, high or unset")
        if self.thinking_level is not None and self.thinking_budget is not None:
            raise ValueError("thinking_level and thinking_budget are mutually exclusive")
        if self.thinking_budget is not None and (not isinstance(self.thinking_budget, int)
                or isinstance(self.thinking_budget, bool) or self.thinking_budget < 0):
            raise ValueError("thinking_budget must be a nonnegative integer or unset")
        if not isinstance(self.http_timeout_ms, int) or isinstance(self.http_timeout_ms, bool) or self.http_timeout_ms <= 0:
            raise ValueError("SERVEWELL_HTTP_TIMEOUT_MS must be a positive integer")


def _setting(name: str, root: Path) -> str | None:
    """Process environment first, then this repo's gitignored .env (never loaded into os.environ)."""
    if value := os.environ.get(name):
        return value
    local = root / ".env"
    return dotenv_values(local, interpolate=False).get(name) if local.is_file() else None


def platform(root: Path = ROOT) -> dict:
    """Which Gemini endpoint generation uses; recorded in readiness and the manifest."""
    if (_setting("GOOGLE_GENAI_USE_VERTEXAI", root) or "").strip().lower() not in {"1", "true", "yes"}:
        return {"name": "gemini-api"}
    location = _setting("GOOGLE_CLOUD_LOCATION", root) or "global"
    if location != "global":
        raise ValueError("Vertex AI mode supports only GOOGLE_CLOUD_LOCATION=global")
    project = _setting("GOOGLE_CLOUD_PROJECT", root)
    if not project:
        raise ValueError("Vertex AI mode needs GOOGLE_CLOUD_PROJECT")
    return {"name": "vertex", "project": project, "location": location}


def client_options(root: Path = ROOT) -> dict:
    """SDK keyword arguments for the active endpoint. A Vertex API key uses the global
    aiplatform endpoint and bills the key's own project, so project/location are not passed."""
    # Pin the endpoint both ways so ambient SDK variables (e.g. GOOGLE_GENAI_USE_ENTERPRISE) cannot override it.
    return {"enterprise": platform(root)["name"] == "vertex"}


def resolve_key(root: Path = ROOT) -> SecretStr:
    """Only model commands call this; offline commands never inspect keys."""
    if platform(root)["name"] == "vertex":
        value = _setting("GOOGLE_API_KEY", root)
        if not value:
            raise ValueError("GOOGLE_API_KEY is missing for Vertex AI mode")
        return SecretStr(value)
    if value := os.environ.get("GEMINI_API_KEY"):
        return SecretStr(value)
    configured_source = _setting("SERVEWELL_GEMINI_ENV_FILE", root)
    if not configured_source:
        raise ValueError("Gemini key source not configured; set GEMINI_API_KEY or SERVEWELL_GEMINI_ENV_FILE")
    source = Path(configured_source)
    if not source.is_file():
        raise ValueError("Gemini key source missing; configure SERVEWELL_GEMINI_ENV_FILE")
    value = dotenv_values(source, interpolate=False).get("GEMINI_API_KEY")
    if not value:
        raise ValueError("GEMINI_API_KEY is missing from the configured source")
    return SecretStr(value)


def key_fingerprint(key: SecretStr) -> str:
    return hashlib.sha256(key.get_secret_value().encode()).hexdigest()[:8]
