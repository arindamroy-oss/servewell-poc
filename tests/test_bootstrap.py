import pytest

from servewell.config import key_fingerprint
from servewell.data import is_pilot, load_table, load_tickets
from servewell.evaluation.split import make_split, read_split, write_split


def test_loaders():
    tickets = load_tickets()
    assert len(tickets) == 256
    assert sum(map(is_pilot, tickets.values())) == 43
    assert len(load_table("assets")) == 477
    assert len(load_table("stores")) == 120
    assert load_table("sla") and load_table("versions")


def test_split_deterministic_and_exclusive(tmp_path):
    a = make_split()
    assert a == make_split()
    assert (len(a["dev"]), len(a["test"]), len(a["edge"])) == (66, 154, 36)
    assert not set(a["dev"]) & set(a["test"])
    assert len(set(a["dev"] + a["test"] + a["edge"])) == 256
    path = tmp_path / "split.json"
    assert write_split(path) == read_split(path)
    with pytest.raises(FileExistsError):
        write_split(path)
    with pytest.raises(ValueError, match="Frozen split missing"):
        read_split(tmp_path / "absent.json")


def test_keys_are_redacted(monkeypatch, tmp_path):
    from servewell.config import resolve_key
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test-value")
    key = resolve_key(tmp_path)
    assert "synthetic" not in repr(key)
    assert len(key_fingerprint(key)) == 8


@pytest.mark.parametrize("backend,disposition,failure", [
    ("fake:ok", "draft_guidance", "none"),
    ("fake:quota", "deferred_to_human", "llm_quota"),
])
def test_fake_unseen_ticket_runs_without_readiness(settings, monkeypatch, backend, disposition, failure):
    from types import SimpleNamespace

    from servewell.runtime_cli import dispatch

    (settings.root / "eval/readiness.json").unlink()
    monkeypatch.setenv("SERVEWELL_LLM_BACKEND", backend)
    args = SimpleNamespace(command="run", file=None, text="Receipt printer offline. USB cable is connected.",
                           store="SW-0007", asset="PRN-0007-P1", priority="P2", category="Printers",
                           opened=None, run_id="offline-no-readiness", max_calls=3, task="fresh")
    result = dispatch(args, settings)
    assert result["outcome"]["disposition"] == disposition
    assert result["outcome"]["failure_reason"] == failure
    assert not (settings.root / "outputs/spend").exists()
