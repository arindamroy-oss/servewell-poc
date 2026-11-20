import sys

import pytest

from servewell.cli import main


def test_test_retrieval_refused_before_candidate_scoring(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["servewell", "eval", "retrieval", "--split", "test"])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert "reserved for the frozen runner" in capsys.readouterr().err


def test_probe_command_redacts_unhandled_boundary_error(monkeypatch, capsys):
    import servewell.probe
    def fail():
        raise RuntimeError("synthetic-secret-must-not-leak")
    monkeypatch.setattr(servewell.probe, "probe_models", fail)
    monkeypatch.setattr(sys, "argv", ["servewell", "probe-model"])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    output = capsys.readouterr()
    assert "synthetic-secret" not in output.err + output.out
    assert "details redacted" in output.err
