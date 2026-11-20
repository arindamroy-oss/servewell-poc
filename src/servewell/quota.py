"""Shared fail-closed quota metadata parser; never retains messages or headers."""
import re


def classify_quota(error) -> dict:
    value = getattr(error, "details", None)
    if isinstance(value, dict):
        value = value.get("error", value)
        value = value.get("details") if isinstance(value, dict) else None
    fields, delay = [], None
    if isinstance(value, list):
        for detail in value:
            if not isinstance(detail, dict):
                continue
            kind = detail.get("@type")
            if not isinstance(kind, str):
                continue
            if kind.endswith(".QuotaFailure"):
                violations = detail.get("violations", [])
                if not isinstance(violations, list):
                    continue
                for violation in violations:
                    if not isinstance(violation, dict):
                        continue
                    clean = {k: violation[k] for k in ("quotaMetric", "quotaId")
                             if isinstance(violation.get(k), str) and re.fullmatch(r"[A-Za-z0-9_./:-]{1,512}", violation[k])}
                    if clean:
                        fields.append(clean)
            if kind.endswith(".RetryInfo"):
                match = re.fullmatch(r"(\d+(?:\.\d+)?)s", str(detail.get("retryDelay", "")))
                if match:
                    delay = min(60.0, float(match[1]))
    names = " ".join(v for item in fields for v in item.values()).lower()
    day, minute = "perday" in names, "perminute" in names
    kind = "per_day" if day and not minute else "per_minute" if minute and not day else "unclassified"
    return {"quota_class": kind, "quota_fields": fields, "retry_after_seconds": delay}
