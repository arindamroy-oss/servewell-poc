"""Foreground loopback server for the ServeWell demo console."""

import argparse
import json
import secrets
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from servewell.config import ROOT
from servewell.itsm import ITSM
from servewell.storage import atomic_json, fingerprint
from tools.demo_ui import evidence, runtime_adapter as runtime
from tools.demo_ui.runtime_adapter import RequestError

HOST = "127.0.0.1"
PORT = 8765
MAX_BODY = 64 * 1024
STATIC = Path(__file__).with_name("static")
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/styles.css": ("styles.css", "text/css")}


class Console:
    def __init__(self, *, practice_only=False, state_parent=None):
        self.practice_only = practice_only
        self.state_parent = state_parent or ROOT / "outputs"
        self.evidence = evidence.Evidence(state_parent=self.state_parent)
        self.lock = threading.Lock()
        self.judgment_lock = threading.Lock()
        self.checked = self.current = None
        self.running = False

    def info(self):
        scenarios = [{"id": key, "title": title, "description": note, "mode": mode, "task": task, "source": source}
                     for key, title, note, mode, task, _, source in runtime.SCENARIOS]
        return {"practice_only": self.practice_only, "scenarios": scenarios,
                "sources": [evidence.TEST, evidence.EDGE, *evidence.DEV]}

    def check(self, form):
        with self.lock:
            if self.running:
                raise RequestError("A ticket is already running.", 409)
            self.checked = None
            checked = runtime.check_input(form, self.evidence)
            token = secrets.token_urlsafe(24)
            confirmation = secrets.token_urlsafe(24) if checked.mode == "live" else None
            digest = fingerprint({"form": form, "projection": checked.projection})
            self.checked = (token, confirmation, digest, checked)
            preview = {"token": token, "confirmation": confirmation, "mode": checked.mode,
                       "task": checked.task, "projection": checked.projection, "attempts": 0}
            if checked.saved:
                preview.update({k: checked.saved[k] for k in ("recorded_run_id", "model", "source")})
            return preview

    def run(self, form, token, confirmation=None):
        with self.lock:
            if self.running:
                raise RequestError("A ticket is already running.", 409)
            if not self.checked or self.checked[0] != token:
                raise RequestError("This Check is no longer current. Check the ticket again.", 409)
            _, expected, digest, checked = self.checked
            if fingerprint({"form": form, "projection": checked.projection}) != digest:
                self.checked = None
                raise RequestError("The ticket or mode changed. Check it again.", 409)
            if checked.mode == "live" and expected != confirmation:
                raise RequestError("Confirm this checked ticket before making a paid Live run.", 409)
            self.checked = self.current = None
            if checked.mode == "live" and self.practice_only:
                raise RequestError("Live disabled for this session", 503)
            self.running = True
        try:
            run_id, root = runtime.new_run(self.state_parent, checked.mode)
            provenance = None
            if checked.saved:
                result = checked.saved["result"]
                provenance = {k: checked.saved[k] for k in ("recorded_run_id", "model", "source")}
                proposals = result.get("proposed_actions") or []
                atomic_json(root / "replay-source.json", {**provenance, "ticket_id": result["ticket_id"],
                            "task": checked.task, "recorded_action_ids": [a["action_id"] for a in proposals]})
                actions = ITSM(root).propose(result["ticket_id"], result["projection"], proposals,
                                             run_id=run_id, backend="saved") if proposals else []
                outcome = {"attempts": 0, "auth_status": None}
            else:
                outcome = runtime.run_pipeline(checked, run_id, root)
                result = outcome["result"]
                actions = result.get("proposed_actions", [])
            ticket_id = result["ticket_id"]
            scoped = {a["action_id"]: a for a in actions if a["run_id"] == run_id
                      and a["ticket_id"] == ticket_id and a["status"] == "pending"}
            with self.lock:
                self.current = (run_id, root, ticket_id, scoped)
            return {"mode": checked.mode, "run_id": run_id, "result": result, "provenance": provenance,
                    "actions": list(scoped.values()), "stages": runtime.stages(result),
                    "attempts": outcome["attempts"], "auth_status": outcome["auth_status"]}
        finally:
            with self.lock:
                self.running = False

    def approve(self, run_id, action_id):
        with self.lock:
            if self.running or not self.current or self.current[0] != run_id or action_id not in self.current[3]:
                raise RequestError("Only pending actions from the current run can be approved.", 409)
            _, root, ticket_id, actions = self.current
            result = runtime.approve_action(root, run_id, ticket_id, action_id)
            actions.pop(action_id)
            return result

    def judge(self, body):
        with self.judgment_lock:
            return self.evidence.judge(body)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # Ticket data, filesystem paths and credentials are excluded from logs.
        pass

    def _send(self, status, data, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, payload, status=200):
        self._send(status, json.dumps(runtime.public(payload), ensure_ascii=True).encode())

    def _request(self, *, post):
        host = f"{HOST}:{self.server.server_port}"
        if self.headers.get("Host") != host or (post and self.headers.get("Origin") != f"http://{host}"):
            raise RequestError("This console accepts requests from its local origin only.", 403)
        if self.server.closing.is_set():
            raise RequestError("The console is shutting down.", 503)
        return self.server.console, urlsplit(self.path)

    def _body(self):
        if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding"):
            raise RequestError("Send a bounded JSON request.", 415)
        length = self.headers.get("Content-Length", "")
        if not length.isascii() or not length.isdecimal():
            raise RequestError("Content-Length is required.", 411)
        if len(length) > 5 or int(length) > MAX_BODY:
            raise RequestError("The ticket request exceeds 64 KiB.", 413)
        try:
            return runtime._json_object(self.rfile.read(int(length)).decode("utf-8"))
        except UnicodeDecodeError:
            raise RequestError("Send UTF-8 JSON.") from None

    def _get(self):
        console, url = self._request(post=False)
        if url.path in FILES:
            name, mime = FILES[url.path]
            self._send(200, (STATIC / name).read_bytes(), mime)
            return None
        if url.path == "/api/info":
            return console.info()
        if url.path == "/api/edge":
            return console.evidence.edge_table()
        if url.path == "/api/edge/result":
            ticket_id = parse_qs(url.query).get("ticket_id", [""])[0]
            return console.evidence.edge_result(ticket_id)
        if url.path == "/api/results":
            return console.evidence.results()
        if url.path == "/api/spend":
            try:
                return runtime.spend_data()
            except (ValueError, OSError, TypeError, KeyError):
                raise RequestError("Readiness or the local spend ledger is unavailable.", 503) from None
        raise RequestError("This page does not exist.", 404)

    def _post(self):
        console, url = self._request(post=True)
        body = self._body()
        if url.path == "/api/check":
            return console.check(body)
        if url.path == "/api/run" and set(body) <= {"form", "token", "confirmation"}:
            form, token, confirmation = body.get("form"), body.get("token"), body.get("confirmation")
            if isinstance(form, dict) and isinstance(token, str) and (confirmation is None or isinstance(confirmation, str)):
                return console.run(form, token, confirmation)
        if url.path == "/api/approve" and set(body) == {"run_id", "action_id"} and all(isinstance(v, str) for v in body.values()):
            return console.approve(body["run_id"], body["action_id"])
        if url.path == "/api/edge/judgment":
            return console.judge(body)
        raise RequestError("Unknown operation or invalid request fields.")

    def _respond(self, operation):
        try:
            payload = operation()
            if payload is not None:
                self._json(payload)
        except (ConnectionError, TimeoutError):
            pass
        except RequestError as exc:
            self._json({"error": str(exc)}, exc.status)
        except (OSError, ValueError, KeyError, TypeError, StopIteration):
            self._json({"error": "The local operation could not finish. Check its input and local artifacts."}, 503)

    def do_GET(self):
        self._respond(self._get)

    def do_POST(self):
        self._respond(self._post)


class Server(ThreadingHTTPServer):
    daemon_threads = False
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, console, port=PORT):
        self.console = console
        self.closing = threading.Event()
        super().__init__((HOST, port), Handler)

    def server_bind(self):
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def get_request(self):
        client, address = super().get_request()
        client.settimeout(10)
        return client, address

    def handle_error(self, request, client_address):
        print("A local request disconnected or failed.", file=sys.stderr, flush=True)


def serve(practice_only=False, *, state_parent=None):
    try:
        server = Server(Console(practice_only=practice_only, state_parent=state_parent))
    except OSError:
        print(f"Could not bind {HOST}:{PORT}. Check whether another process owns that address.", file=sys.stderr)
        return 1
    try:
        print(f"ServeWell demo at http://{HOST}:{PORT}/ · Ctrl+C to stop", flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping ServeWell. Waiting for any admitted request to finish.", flush=True)
    finally:
        server.closing.set()
        server.server_close()
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--practice-only", action="store_true", help="Disable paid Live runs for this session")
    sys.exit(serve(parser.parse_args().practice_only))
