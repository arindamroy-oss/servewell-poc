import json
import os

import pytest

from servewell.itsm import ITSM
from servewell.storage import FileLock, read_events


def propose(sim, ticket="NEW-TEST"):
    return sim.propose(ticket, {"description": "new"}, [{"kind": "reply_requester", "content": "draft"}],
                       run_id="test", backend="fake:ok")[0]["action_id"]


@pytest.mark.parametrize("point", ["after_approved", "after_state_write"])
def test_crash_recovery_exactly_once(state_root, point):
    def crash(actual):
        if actual == point:
            raise KeyboardInterrupt("injected crash")
    sim = ITSM(state_root, crash_hook=crash)
    aid = propose(sim)
    with pytest.raises(KeyboardInterrupt):
        sim.decide(aid, True)
    recovered = ITSM(state_root)
    state = recovered.show("NEW-TEST")
    assert state["base"] == "new ticket, no dataset original"
    assert state["version"] == 1 and len(state["comments"]) == 1
    assert state["applied_action_ids"] == [aid]
    assert recovered.show("NEW-TEST") == state
    with pytest.raises(ValueError, match="already"):
        recovered.decide(aid, True)


def test_reject_pending_and_roundtrip(state_root):
    sim = ITSM(state_root)
    aid = propose(sim, "INC-TEST")
    assert sim.pending()[0]["action_id"] == aid
    assert sim.show("INC-TEST")["version"] == 0
    sim.decide(aid, False)
    assert sim.pending() == []
    with pytest.raises(ValueError, match="already"):
        sim.decide(aid, True)
    another = sim.propose("INC-TEST", {}, [{"kind": "assign_l2", "content": "L2"}], run_id="other", backend="fake:ok")[0]
    sim.decide(another["action_id"], True)
    assert sim.show("INC-TEST")["assignments"] and sim.show("INC-TEST")["version"] == 1


def test_truncated_tail_quarantine_and_interior_stop(state_root):
    sim = ITSM(state_root)
    aid = propose(sim)
    with sim.journal.open("ab") as stream:
        stream.write(b'{"event":')
    assert sim.pending()[0]["action_id"] == aid
    assert len(list(sim.directory.glob("journal.tail-*.corrupt"))) == 1
    valid = sim.journal.read_bytes()
    sim.journal.write_bytes(b'not json\n' + valid)
    with pytest.raises(ValueError, match="Interior"):
        sim.pending()


def test_lock_live_stale_and_shutdown(state_root):
    sim = ITSM(state_root)
    lock = sim.directory / ".lock"
    with FileLock(lock):
        with pytest.raises(ValueError, match="live"):
            sim.pending()
    assert not lock.exists()
    lock.write_text(json.dumps({"pid": 4294967294, "start_time": "dead"}))
    sim.pending()
    assert not lock.exists()
    assert read_events(sim.directory / "recovery.jsonl")[-1]["event"] == "stale_lock_taken_over"


def test_reset_scope_and_path_guard(state_root):
    sim = ITSM(state_root)
    propose(sim)
    for name in ("traces", "llm_cache", "eval"):
        folder = state_root / "outputs" / name
        folder.mkdir(exist_ok=True)
        (folder / "keep").write_text("preserve")
    with pytest.raises(ValueError, match="--yes"):
        sim.reset()
    sim.reset(yes=True)
    assert not sim.directory.exists()
    assert all((state_root / "outputs" / n / "keep").is_file() for n in ("traces", "llm_cache", "eval"))
    with pytest.raises(ValueError):
        sim.show("../outside")


@pytest.mark.skipif(os.name != "nt", reason="Windows lock-file sharing semantics")
def test_windows_live_lock_handle_prevents_stale_unlink(state_root):
    lock = state_root / "writer.lock"
    with FileLock(lock):
        with pytest.raises(PermissionError):
            lock.unlink()
        assert lock.exists()
    assert not lock.exists()
