import shutil

import pytest

from servewell.config import ROOT, Settings


def pytest_addoption(parser):
    parser.addoption("--run-live", action="store_true", default=False, help="Explicitly allow live generation tests")


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--run-live"):
        marker = pytest.mark.skip(reason="live generation is opt-in via --run-live")
        for item in items:
            if "live" in item.keywords:
                item.add_marker(marker)


@pytest.fixture
def state_root(tmp_path, monkeypatch):
    monkeypatch.setenv("SERVEWELL_LLM_BACKEND", "fake:ok")
    # The live eval/readiness.json changes with coordinator decisions (paid tier, Vertex), so tests use
    # the archived free-tier readiness that the frozen-v4 identity was built on. Paid tests write their own.
    sources = {"eval/split.json": "eval/split.json", "eval/readiness.json": "eval/readiness-OLD_2-20261112.json",
               "eval/edge_expectations.json": "eval/edge_expectations.json",
               "docs/pilot-success-criteria.md": "docs/pilot-success-criteria.md"}
    for relative, source in sources.items():
        destination = tmp_path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / source, destination)
    return tmp_path


@pytest.fixture
def settings(state_root):
    return Settings(root=state_root)
