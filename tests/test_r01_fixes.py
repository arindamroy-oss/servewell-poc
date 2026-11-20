from datetime import datetime
from types import SimpleNamespace

import pytest
from google.genai.errors import ClientError

from servewell.data import Ticket
from servewell.history import History
from servewell.intake import accept_json
from servewell.quota import classify_quota
from servewell.retrieval import build_query


def quota_error(period, *, wrapped=True):
    detail = {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{
        "quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
        "quotaId": f"GenerateRequests{period}PerProjectPerModel-FreeTier"}]}
    body = {"code": 429, "message": "synthetic-secret-message", "details": [detail]}
    return ClientError(429, {"error": body} if wrapped else body)


@pytest.mark.parametrize("wrapped", [True, False])
@pytest.mark.parametrize("period,expected", [("PerDay", "per_day"), ("PerMinute", "per_minute")])
def test_real_sdk_quota_shapes_and_secret_redaction(wrapped, period, expected):
    result = classify_quota(quota_error(period, wrapped=wrapped))
    assert result["quota_class"] == expected and result["quota_fields"]
    assert "synthetic-secret" not in str(result)
    unknown = classify_quota(ClientError(429, {"error": {"message": "synthetic-secret-message"}}))
    assert unknown["quota_class"] == "unclassified" and not unknown["quota_fields"]


def test_probe_uses_shared_parser(monkeypatch, settings):
    from pydantic import SecretStr

    import servewell.probe as probe
    monkeypatch.setattr(probe, "resolve_key", lambda *a: SecretStr("synthetic-secret-key"))
    class Client:
        def __init__(self, **kwargs): self.models = self
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def list(self): return []
        def generate_content(self, **kwargs): raise quota_error("PerDay")
    result = probe.probe_models(Client, models=["fake"], root=settings.root)
    assert result["probes"][0]["quota_class"] == "per_day"
    assert "synthetic-secret" not in str(result)


def test_direct_detail_list_and_unknown_shapes_fail_closed():
    wrapped = quota_error("PerDay")
    details = wrapped.details["error"]["details"]
    assert classify_quota(SimpleNamespace(details=details))["quota_class"] == "per_day"
    for shape in (None, "message", [{"@type": None}], ["bad"], {"error": ["bad"]}):
        assert classify_quota(SimpleNamespace(details=shape))["quota_class"] == "unclassified"


def test_fresh_discards_malformed_worklog_before_validation():
    payload = {"description": "Printer offline", "ticket_history": [{"timestamp": "bad", "note": "analyst-secret"}],
               "escalation_flag": {"malformed": True}}
    ticket = accept_json(payload, task="fresh")
    assert "analyst-secret" not in build_query(ticket) + str(ticket.prompt_data("fresh"))
    with pytest.raises(ValueError):
        accept_json(payload, task="snapshot")


def test_naive_history_is_controlled_and_backdated_boundary():
    base = {"description": "Printer offline", "date_opened": "2026-11-12T10:00:00+05:30",
            "ticket_history": [{"timestamp": "2026-11-11T09:00:00", "note": "old"}]}
    with pytest.raises(ValueError, match="timezone"):
        accept_json(base, task="snapshot")
    base["ticket_history"][0]["timestamp"] += "+05:30"
    current = accept_json(base, task="snapshot")
    assert current.observation_time == datetime.fromisoformat("2026-11-11T09:00:00+05:30")
    record = Ticket(ticket_id="INC-BETWEEN", description="later than worklog", date_opened="2026-11-11T12:00:00+05:30")
    assert History({record.ticket_id: record}).lookup(record.ticket_id, current)["status"] == "not_visible"
