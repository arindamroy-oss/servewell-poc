"""Durable local writes and process-identity-checked writer locks."""
import ctypes
import hashlib
import json
import os
import re
import tempfile
import time
import uuid
from pathlib import Path


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def fingerprint(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def safe_name(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", value) or ".." in value:
        raise ValueError("Identifier must be a simple local filename")
    return value


def atomic_json(path: Path, value, *, exclusive=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive and path.exists():
        raise FileExistsError(path)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".tmp-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write((canonical(value) + "\n").encode())
            stream.flush(); os.fsync(stream.fileno())
        if exclusive:
            os.link(temporary, path)
            os.unlink(temporary)
        else:
            os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def append_event(path: Path, event: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as stream:
        stream.write((canonical(event) + "\n").encode())
        stream.flush(); os.fsync(stream.fileno())


def read_events(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def process_start(pid: int) -> str | None:
    if os.name == "nt":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        kernel.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.c_void_p]*4
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return None if ctypes.get_last_error() == 87 else "unknown-live"
        try:
            times = [ctypes.c_ulonglong() for _ in range(4)]
            if not kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
                return "unknown-live"
            return str(times[0].value)
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        stat = Path(f"/proc/{pid}/stat")
        return stat.read_text().split()[21] if stat.exists() else "unknown-live"
    except ProcessLookupError:
        return None
    except PermissionError:
        return "unknown-live"


class FileLock:
    def __init__(self, path: Path):
        self.path = path
        self.token = uuid.uuid4().hex
        self.stale_taken_over = False

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.record = {"pid": os.getpid(), "start_time": process_start(os.getpid()),
                       "token": self.token, "created_at": time.time()}
        for _ in range(2):
            try:
                # Windows denies deletion while this handle is open. A stale
                # contender therefore cannot unlink a newly acquired live lock
                # between its ownership check and its stale-file cleanup.
                self.handle = self.path.open("x", encoding="utf-8")
                try:
                    self.handle.write(canonical(self.record)); self.handle.flush(); os.fsync(self.handle.fileno())
                except BaseException:
                    self.handle.close()
                    raise
                return self
            except FileExistsError:
                owner = json.loads(self.path.read_text(encoding="utf-8"))
                alive = process_start(int(owner["pid"]))
                if alive is not None and (alive == "unknown-live" or alive == str(owner["start_time"])):
                    raise ValueError("Writer lock is held by a live process") from None
                if json.loads(self.path.read_text(encoding="utf-8")) == owner:
                    self.path.unlink()
                    self.stale_taken_over = True
        raise ValueError("Writer lock acquisition race; retry after current writer exits")

    def __exit__(self, *args):
        self.handle.close()
        if self.path.exists() and json.loads(self.path.read_text(encoding="utf-8")).get("token") == self.token:
            self.path.unlink()
