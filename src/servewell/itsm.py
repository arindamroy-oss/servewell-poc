"""Draft-only local ITSM with atomic application and approved-event recovery."""
import json
import os
import shutil
import time
from contextlib import contextmanager
from pathlib import Path

from .audit import clean
from .config import ROOT
from .storage import FileLock, append_event, atomic_json, fingerprint, safe_name


class ITSM:
    def __init__(self, root: Path = ROOT, *, crash_hook=None):
        self.root = root.resolve()
        self.directory = self.root / "outputs/itsm"
        self.journal = self.directory / "journal.jsonl"
        self.crash_hook = crash_hook

    def _read_repair(self) -> list[dict]:
        if not self.journal.exists():
            return []
        lines = self.journal.read_bytes().splitlines(keepends=True)
        events, offset = [], 0
        for index, line in enumerate(lines):
            try:
                event = json.loads(line)
                if not isinstance(event, dict) or event.get("event") not in {"proposed", "approved", "applied", "rejected"}:
                    raise ValueError("Invalid ITSM journal event")
                events.append(event)
            except (ValueError, UnicodeDecodeError):
                if index != len(lines)-1:
                    raise ValueError("Interior ITSM journal corruption; refusing writes") from None
                corrupt = self.directory / f"journal.tail-{time.time_ns()}.corrupt"
                with corrupt.open("xb") as stream:
                    stream.write(line); stream.flush()
                    os.fsync(stream.fileno())
                with self.journal.open("r+b") as stream:
                    stream.truncate(offset); stream.flush(); os.fsync(stream.fileno())
                break
            offset += len(line)
        return events

    @contextmanager
    def writer(self, *, recover=True):
        with FileLock(self.directory / ".lock") as lock:
            if lock.stale_taken_over:
                append_event(self.directory / "recovery.jsonl", {"event": "stale_lock_taken_over", "at": time.time()})
            self.events = self._read_repair() if recover else []
            if recover:
                self._recover()
            yield self

    def _append(self, event: dict):
        append_event(self.journal, event)
        self.events.append(event)

    def _actions(self) -> dict[str, dict]:
        actions = {}
        for event in self.events:
            aid = event["action_id"]
            if event["event"] == "proposed":
                actions[aid] = {**event["action"], "status": "pending"}
            elif aid not in actions:
                raise ValueError("Journal event has no proposal")
            else:
                actions[aid]["status"] = event["event"]
        return actions

    def _state_path(self, ticket_id: str) -> Path:
        return self.directory / "tickets" / f"{safe_name(ticket_id)}.json"

    def _apply(self, action: dict):
        path = self._state_path(action["ticket_id"])
        state = json.loads(path.read_text(encoding="utf-8"))
        if action["action_id"] in state["applied_action_ids"]:
            return
        entry = {k: action[k] for k in ("action_id", "kind", "content", "backend")}
        destination = "assignments" if action["kind"] == "assign_l2" else "comments"
        state[destination].append(entry)
        state["applied_action_ids"].append(action["action_id"])
        state["version"] += 1
        atomic_json(path, state)

    def _recover(self):
        for action in list(self._actions().values()):
            if action["status"] == "approved":
                self._apply(action)
                self._append({"event": "applied", "action_id": action["action_id"], "recovered": True})

    def propose(self, ticket_id: str, base, proposals: list[dict], *, run_id: str, backend: str) -> list[dict]:
        safe_name(ticket_id)
        with self.writer():
            state_path = self._state_path(ticket_id)
            if not state_path.exists():
                atomic_json(state_path, {"ticket_id": ticket_id,
                    "base": clean(base) if ticket_id.startswith("INC-") else "new ticket, no dataset original",
                    "comments": [], "assignments": [], "applied_action_ids": [], "version": 0}, exclusive=True)
            known = self._actions()
            result = []
            for proposal in proposals:
                action = {"ticket_id": ticket_id, "run_id": run_id, "backend": backend,
                          "kind": proposal["kind"], "content": clean(proposal["content"])}
                aid = fingerprint(action)[:24]
                action["action_id"] = aid
                if aid not in known:
                    self._append({"event": "proposed", "action_id": aid, "action": action})
                result.append({**action, "status": known.get(aid, {}).get("status", "pending")})
            return result

    def pending(self) -> list[dict]:
        with self.writer():
            return [a for a in self._actions().values() if a["status"] == "pending"]

    def decide(self, action_id: str, approve: bool) -> dict:
        safe_name(action_id)
        with self.writer():
            action = self._actions().get(action_id)
            if not action:
                raise ValueError("Unknown action ID")
            state = json.loads(self._state_path(action["ticket_id"]).read_text(encoding="utf-8"))
            if action["status"] != "pending" or action_id in state["applied_action_ids"]:
                raise ValueError("Action is already approved, applied or rejected")
            event = "approved" if approve else "rejected"
            self._append({"event": event, "action_id": action_id})
            if approve:
                if self.crash_hook: self.crash_hook("after_approved")
                self._apply(action)
                if self.crash_hook: self.crash_hook("after_state_write")
                self._append({"event": "applied", "action_id": action_id})
            return {**action, "status": "applied" if approve else "rejected"}

    def show(self, ticket_id: str) -> dict:
        with self.writer():
            path = self._state_path(ticket_id)
            if not path.exists():
                raise ValueError("Simulated ticket does not exist")
            return json.loads(path.read_text(encoding="utf-8"))

    def reset(self, *, yes=False) -> dict:
        if not yes:
            raise ValueError("reset-sim requires --yes")
        expected = (self.root / "outputs/itsm").resolve()
        if self.directory.is_symlink() or expected != self.directory or self.directory.parent.is_symlink():
            raise ValueError("Unsafe simulation reset path")
        with self.writer(recover=False):
            for path in self.directory.iterdir():
                if path.name == ".lock":
                    continue
                if path.is_symlink() or not path.resolve().is_relative_to(expected):
                    raise ValueError("Unsafe simulation child path")
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
        try:
            self.directory.rmdir()
        except OSError:
            # A later writer may already have begun; its new state is preserved.
            pass
        return {"reset": True, "path": str(self.directory)}
