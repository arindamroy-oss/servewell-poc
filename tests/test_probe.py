from types import SimpleNamespace

from servewell.probe import probe_models


def test_probe_uses_two_calls_no_retry_and_closes(monkeypatch, settings):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    calls = []

    class Client:
        def __init__(self, **kwargs):
            assert kwargs["http_options"].timeout == 60000
            assert kwargs["http_options"].retry_options.attempts == 1
            self.models = self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            calls.append("closed")

        def list(self):
            return [SimpleNamespace(name="models/test")]

        def generate_content(self, **kwargs):
            calls.append(kwargs["model"])
            return SimpleNamespace(text='{"ok": true}', usage_metadata=None)

    output = probe_models(Client, root=settings.root)
    assert calls == ["gemini-3.6-flash", "gemini-3.5-flash-lite", "closed"]
    assert all(r["schema_valid"] for r in output["probes"])
    assert "test-only" not in str(output)
