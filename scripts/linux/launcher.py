#!/usr/bin/env python3
"""Tiny local helper that lets the desktop launcher page start and stop My Tuition Room."""
import hmac
import json
import os
import secrets
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PORT = 8079
HOST = f"127.0.0.1:{PORT}"
TOKEN_FILE = Path.home() / ".config" / "my-tuition-room" / "launcher.token"

_lock = threading.Lock()
_state = {"busy": "", "error": ""}
IDLE_SECONDS = 600  # Background tabs may poll only once a minute.
_seen = time.monotonic()


def token() -> str:
    if not TOKEN_FILE.exists():
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(32))
    return TOKEN_FILE.read_text().strip()


def page() -> str:
    return (HERE / "launcher.html").read_text().replace("__TOKEN__", token())


def running() -> tuple[str, str]:
    try:
        out = subprocess.run(["docker", "ps", "--filter", "label=com.docker.compose.project=my-tuition-room", "--format", "{{.Names}}"],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return "error", "Docker is not responding."
    if out.returncode:
        return "error", "Cannot reach Docker. Check that Docker is running."
    if not out.stdout.strip():
        return "stopped", ""
    try:
        with urllib.request.urlopen("http://127.0.0.1:8080/api/health", timeout=4) as r:
            if r.status == 200:
                return "running", ""
    except OSError:
        pass
    return "partial", ""


def act(action: str) -> None:
    cmd = ["docker", "compose", "up", "-d"] if action == "start" else ["docker", "compose", "stop"]
    error = ""
    try:
        res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=300)
        if action == "start" and not res.returncode:
            # The app answers only after the services it needs are up.
            end = time.monotonic() + 180
            while running()[0] != "running":
                if time.monotonic() > end:
                    raise subprocess.TimeoutExpired(cmd, 180)
                time.sleep(1)
        if res.returncode:
            print(res.stderr[-2000:], flush=True)
            error = f"Could not {action} the app. " + (res.stderr.strip().splitlines() or [""])[-1][:200]
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(exc, flush=True)
        error = f"Could not {action} the app in time."
    with _lock:
        _state.update(busy="", error=error)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _allowed(self) -> bool:
        # Only this helper's own page may control the app.
        origin = self.headers.get("Origin")
        return (self.headers.get("Host") == HOST and origin in (None, f"http://{HOST}")
                and hmac.compare_digest(self.headers.get("X-Launcher", "").encode(), token().encode()))

    def do_GET(self):
        global _seen
        _seen = time.monotonic()
        if self.headers.get("Host") != HOST:
            return self._send(403, {"error": "forbidden"})
        if self.path == "/":
            return self._send(200, page().encode(), "text/html; charset=utf-8")
        if self.path == "/ping":
            return self._send(200, {"ok": True})
        if self.path == "/status" and self._allowed():
            with _lock:
                busy, error = _state["busy"], _state["error"]
            if busy:
                return self._send(200, {"state": busy, "error": ""})
            state, problem = running()
            return self._send(200, {"state": state, "error": error or problem})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        global _seen
        _seen = time.monotonic()
        action = self.path.strip("/")
        if not self._allowed() or self.headers.get("Origin") != f"http://{HOST}":
            return self._send(403, {"error": "forbidden"})
        if action not in ("start", "stop"):
            return self._send(404, {"error": "not found"})
        with _lock:
            if _state["busy"]:
                return self._send(409, {"state": _state["busy"], "error": ""})
            _state.update(busy="starting" if action == "start" else "stopping", error="")
            busy = _state["busy"]
        threading.Thread(target=act, args=(action,), daemon=True).start()
        self._send(202, {"state": busy, "error": ""})


def exit_when_idle() -> None:
    while True:
        time.sleep(30)
        if not _state["busy"] and time.monotonic() - _seen > IDLE_SECONDS:
            os._exit(0)


if __name__ == "__main__":
    token()
    threading.Thread(target=exit_when_idle, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
