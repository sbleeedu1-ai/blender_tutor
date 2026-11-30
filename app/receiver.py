"""Local HTTP receiver, all with the shared token:
POST /state       the add-on sends the work state (F10)
GET  /target?after=N  the add-on waits (up to WAIT seconds) for a screen target newer than N: {"seq", "target"}
POST /pointed     the add-on says whether it found that target on screen: {"seq", "found"}
POST /view        the add-on sends what to draw over Blender (app/overlay.py), on change and every 2 s
GET  /command?after=N  the add-on waits (up to WAIT seconds) for button presses newer than N: {"seq", "commands"}
"""

from __future__ import annotations

import hmac
import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

TOKEN_HEADER = "X-Tutor-Token"  # same as addon/blender_tutor/__init__.py
MAX_BODY = 5_000_000
WAIT = 20.0  # seconds a GET /target is held open; the add-on's request timeout must be longer


class Pointer:
    """The latest screen target the window asked for, handed to the add-on's waiting GET /target."""

    def __init__(self):
        self.seq, self.target = 0, None
        self._changed = threading.Condition()

    def point(self, target: dict) -> int:
        with self._changed:
            self.seq += 1
            self.target = target
            self._changed.notify_all()
            return self.seq

    def wait(self, after: int, timeout: float = WAIT) -> dict:
        with self._changed:
            self._changed.wait_for(lambda: self.seq > after, timeout)
            return {"seq": self.seq, "target": self.target if self.seq > after else None}


class Mailbox:
    """Commands from the overlay's buttons to the add-on, in order (two quick [다음] presses are two commands)."""

    KEEP = 100

    def __init__(self):
        self.seq, self.items = 0, []
        self._changed = threading.Condition()

    def send(self, command: dict) -> int:
        with self._changed:
            self.seq += 1
            self.items = (self.items + [(self.seq, command)])[-self.KEEP:]
            self._changed.notify_all()
            return self.seq

    def wait(self, after: int, timeout: float = WAIT) -> dict:
        """Commands newer than after. An add-on that counted past us (we started again) gets an answer at once."""
        with self._changed:
            if after <= self.seq:
                self._changed.wait_for(lambda: self.seq > after, timeout)
            return {"seq": self.seq, "commands": [c for s, c in self.items if s > after]}


def start_receiver(port: int, token: str, on_state: Callable[[dict], None], pointer: Pointer | None = None,
                   on_pointed: Callable[[int, bool], None] | None = None, mailbox: Mailbox | None = None,
                   on_view: Callable[[dict], None] | None = None) -> ThreadingHTTPServer:
    """Serve on 127.0.0.1:port in daemon threads (one per request, so a waiting GET blocks nothing).
    on_state(state), on_pointed(seq, found) and on_view(view) run in those threads. Call .shutdown() to stop."""
    pointer = pointer or Pointer()
    mailbox = mailbox or Mailbox()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            if url.path not in ("/target", "/command"):
                return self.reply(404, {"error": "not found"})
            if not self.token_ok():
                return self.reply(403, {"error": "bad token"})
            after = parse_qs(url.query).get("after", ["0"])[0]
            if not after.isdigit():
                return self.reply(400, {"error": "after must be a number"})
            self.reply(200, (pointer if url.path == "/target" else mailbox).wait(int(after)))

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            # read the body before any refusal: answering while the sender is still writing makes Windows abort the
            # connection (WinError 10053, CI 11-30) instead of handing the sender the refusal
            raw = self.rfile.read(length) if 0 < length <= MAX_BODY else None
            if self.path not in ("/state", "/pointed", "/view"):
                return self.reply(404, {"error": "not found"})
            if not self.token_ok():
                return self.reply(403, {"error": "bad token"})
            if raw is None:
                return self.reply(400, {"error": "bad length"})
            try:
                body = json.loads(raw)
            except ValueError:
                return self.reply(400, {"error": "not json"})
            if not isinstance(body, dict):
                return self.reply(400, {"error": "body must be an object"})
            if self.path == "/state":
                on_state(body)
            elif self.path == "/view":
                if on_view:
                    on_view(body)
            else:
                if not (isinstance(body.get("seq"), int) and isinstance(body.get("found"), bool)):
                    return self.reply(400, {"error": "need seq (int) and found (bool)"})
                if on_pointed:
                    on_pointed(body["seq"], body["found"])
            self.reply(200, {"ok": True})

        def token_ok(self) -> bool:
            return hmac.compare_digest(self.headers.get(TOKEN_HEADER, ""), token)

        def reply(self, code: int, body: dict):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):  # keep the console quiet
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
