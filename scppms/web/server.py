"""
Tiny HTTP server (standard library only) that serves the single-page UI in
``static/`` and forwards ``/api/*`` calls to `WebApi`.

Run:   python -m scppms.web                # http://127.0.0.1:8000
       python -m scppms.web --demo         # adds the time machine + "fail next payment"

It binds to 127.0.0.1 by default: this is a coursework prototype with a fake
payment gateway and demo passwords, so it must not be exposed to a network.
"""
from __future__ import annotations

import argparse
import json
import os
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from ..app import load_or_seed_app
from ..clock import OffsetClock
from .api import InboxNotifier, WebApi

STATIC_DIR = Path(__file__).with_name("static")
STATIC_FILES = {                        # a fixed whitelist: no path is ever built from user input
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/qr.js": ("qr.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/logo.svg": ("logo.svg", "image/svg+xml"),
    "/img/auth-bg.jpg": ("img/auth-bg.jpg", "image/jpeg"),
    "/img/logo-chrome.png": ("img/logo-chrome.png", "image/png"),
    "/img/logo-chrome2.png": ("img/logo-chrome2.png", "image/png"),
}
MAX_BODY = 64 * 1024


def build_api(db_path: str = "scppms.db", demo: bool = False, clock=None) -> tuple[WebApi, object]:
    inbox = InboxNotifier()
    if clock is None and demo:
        clock = OffsetClock()
    app, repo = load_or_seed_app(db_path, clock, inbox, check_same_thread=False)
    return WebApi(app, repo, inbox, demo=demo), repo


def make_handler(api: WebApi):
    class Handler(BaseHTTPRequestHandler):
        server_version = "SCPPMS"
        protocol_version = "HTTP/1.0"

        def log_message(self, fmt, *args):                  # quieter console
            if os.environ.get("SCPPMS_WEB_LOG") == "1":
                super().log_message(fmt, *args)

        # ---- plumbing
        def _send(self, status: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _token(self) -> str | None:
            header = self.headers.get("Authorization", "")
            return header[7:] if header.startswith("Bearer ") else None

        def _dispatch(self, method: str):
            url = urlsplit(self.path)
            if method == "GET" and not url.path.startswith("/api/"):
                if url.path == "/favicon.ico":                  # no icon file: answer "no content", not 404
                    return self._send(204, b"", "image/x-icon")
                entry = STATIC_FILES.get(url.path)
                if entry is None:
                    return self._send(404, b"Not found", "text/plain; charset=utf-8")
                name, ctype = entry
                extra = {"Content-Security-Policy": "default-src 'self'; style-src 'self'; script-src 'self'; "
                                                    "img-src 'self' data:; frame-ancestors 'none'"}
                return self._send(200, (STATIC_DIR / name).read_bytes(), ctype, extra)

            body: dict = {}
            if method == "POST":
                length = int(self.headers.get("Content-Length") or 0)
                if length > MAX_BODY:
                    return self._json(413, {"error": "Request too large"})
                raw = self.rfile.read(length) if length else b""
                if raw:
                    try:
                        body = json.loads(raw)
                    except json.JSONDecodeError:
                        return self._json(400, {"error": "Body must be valid JSON"})
                    if not isinstance(body, dict):
                        return self._json(400, {"error": "Body must be a JSON object"})
            try:
                reply = api.handle(method, url.path, dict(parse_qsl(url.query)), body, self._token())
            except Exception:                                    # a bug must not drop the connection silently
                traceback.print_exc()
                return self._json(500, {"error": "Internal error. See the server console"})
            if reply.filename:
                return self._send(reply.status, reply.data, reply.content_type,
                                  {"Content-Disposition": f'attachment; filename="{reply.filename}"'})
            self._json(reply.status, reply.data)

        def _json(self, status: int, payload):
            self._send(status, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

    return Handler


def serve(host: str = "127.0.0.1", port: int = 8000, db_path: str = "scppms.db", demo: bool = False) -> None:
    api, repo = build_api(db_path, demo)
    httpd = ThreadingHTTPServer((host, port), make_handler(api))
    httpd.daemon_threads = True
    print(f"SCPPMS web UI: http://{host}:{port}   (database: {db_path}{', demo mode' if demo else ''})")
    print("Press Ctrl+C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        repo.save(api.app.store)
        repo.close()
        httpd.server_close()
        print("Goodbye.")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="python -m scppms.web", description="SCPPMS web UI")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--db", default="scppms.db", help="SQLite file (shared with the CLI)")
    p.add_argument("--demo", action="store_true", help="enable the time machine and fail-next-payment tools")
    a = p.parse_args(argv)
    serve(a.host, a.port, a.db, a.demo)
