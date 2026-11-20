"""Coordinator-only explicit probes. Never invoked by offline commands."""
import time
import uuid

from google import genai
from google.genai import types
from pydantic import BaseModel

from .config import ROOT, client_options, key_fingerprint, platform, read_http_timeout_ms, resolve_key
from .manifest import readiness
from .quota import classify_quota
from .llm import generate_content
from .spend import SpendLedger


class ProbeReply(BaseModel):
    ok: bool


DEFAULT_PROBE_MODELS = ("gemini-3.6-flash", "gemini-3.5-flash-lite")


def probe_models(client_factory=genai.Client, models=DEFAULT_PROBE_MODELS, *, root=ROOT) -> dict:
    ready = readiness(root)
    key = resolve_key() if root == ROOT else resolve_key(root)
    active = platform(root)
    if ready["tier"] == "paid" and (key_fingerprint(key) != ready["key_fingerprint"]
                                    or active != ready.get("platform", {"name": "gemini-api"})):
        raise ValueError("Paid probe key or platform differs from readiness")
    spend = SpendLedger(root, ready) if ready["tier"] == "paid" else None
    probe_run_id = "probe-" + uuid.uuid4().hex[:12]
    thinking, level = ready.get("thinking_budget"), ready.get("thinking_level")
    thinking_config = (types.ThinkingConfig(thinking_level=level.upper()) if level is not None
                       else types.ThinkingConfig(thinking_budget=thinking) if thinking is not None else None)
    result = {"key_fingerprint": key_fingerprint(key), "platform": active, "models": [], "probes": []}
    # attempts=1 disables SDK retries; the timeout is milliseconds.
    timeout_ms = read_http_timeout_ms()
    options = types.HttpOptions(timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1))
    with client_factory(api_key=key.get_secret_value(), http_options=options, **client_options(root)) as client:
        try:  # Vertex lists publisher (base) models only with query_base
            listing = client.models.list(config={"query_base": True}) if active["name"] == "vertex" else client.models.list()
            result["models"] = [m.name for m in listing]
        except Exception as error:  # availability is still proven by each model's generate call below
            result["models_list_error"] = {"status": getattr(error, "code", None), "error_type": type(error).__name__}
        for model in models:
            start = time.monotonic()
            content = 'Return JSON with ok set to true.'
            max_tokens = 512 + (thinking or 0) + ((ready.get("thinking_output_reserve") or 0) if level else 0)
            spend_id = spend.reserve(model=model, run_id=probe_run_id, stage="probe", system="",
                content=content, max_output_tokens=max_tokens) if spend else None
            usage, status = {}, None
            row = {"model": model, "thinking_setting": "model default (not overridden)",
                   "http_timeout_ms": timeout_ms,
                   "sdk_thinking_fields": sorted(types.ThinkingConfig.model_fields)}
            try:
                response = generate_content(client,
                    model=model, contents=content,
                    config=types.GenerateContentConfig(response_mime_type="application/json",
                                                       response_schema=ProbeReply,
                                                       max_output_tokens=max_tokens,
                                                       **({"thinking_config": thinking_config} if thinking_config is not None else {})))
                status = 200
                usage = response.usage_metadata.model_dump(mode="json", exclude_none=True) if response.usage_metadata else {}
                parsed = ProbeReply.model_validate_json(response.text)
                row.update(status=200, schema_valid=parsed.ok, model_version=getattr(response, "model_version", None),
                           usage=usage)
            except Exception as error:
                # Exception text/headers may echo credentials. Record bounded structured fields only.
                code = getattr(error, "code", None)
                status = code
                row.update(status=code, error_type=type(error).__name__, schema_valid=False,
                           **(classify_quota(error) if code == 429 else {"quota_class": None, "quota_fields": []}))
            if spend: spend.complete(spend_id, usage=usage, http_status=status)
            if level is not None:
                row.update(thinking_setting=f"level {level}", thinking_level=level,
                           max_output_tokens_including_thinking=max_tokens)
            if thinking is not None:
                row.update(thinking_setting=f"numeric budget {thinking}", thinking_budget=thinking,
                           max_output_tokens_including_thinking=max_tokens)
            row["latency_seconds"] = round(time.monotonic() - start, 3)
            result["probes"].append(row)
    return result
