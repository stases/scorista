"""The HTTP side of the service: routes, JSON in and out, the page image as PNG.

Built on the standard library's threading HTTP server: the service has one local user and a
dozen calls, so a framework would add a dependency and nothing the editor needs. It binds to
127.0.0.1 only. Errors are JSON `{"error": message, "problems": [...]}` with status 400
(malformed input), 404 (no such page, file or route), 409 (busy, nothing to undo), 413 (too
large), 501 (a stage whose code has not landed, or no models in fake mode).
"""

from __future__ import annotations

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .app import STAGES, Busy, NotAvailable, ProjectError, Service

MAX_BODY = 512 * 1024 * 1024  # a large scanned PDF
ORIGIN = re.compile(r"(null|file://.*|app://.*|https?://(localhost|127\.0\.0\.1)(:\d+)?)")
PAGE = r"/pages/(?P<pid>\d{4})"


class Handler(BaseHTTPRequestHandler):
    service: Service  # set by serve()
    protocol_version = "HTTP/1.1"

    ROUTES = [
        ("GET", r"/project", "project"),
        ("POST", r"/pages", "add_pages"),
        ("GET", PAGE + r"/image", "image"),
        ("GET", PAGE + r"/(?P<what>layout|symbols|events|flags|text)", "stage"),
        ("PUT", PAGE + r"/layout", "put_layout"),
        ("PUT", PAGE + r"/symbols", "put_symbols"),
        ("PUT", PAGE + r"/events", "put_events"),
        ("POST", PAGE + r"/reread", "reread"),
        ("POST", PAGE + r"/accept", "accept"),
        ("GET", r"/musicxml", "musicxml"),
        ("GET", r"/history", "history"),
        ("POST", r"/undo", "undo"),
        ("GET", r"/jobs/(?P<jid>j\d+)", "job"),
    ]

    # ---------------------------------------------------------------- plumbing
    def log_message(self, fmt, *args):
        sys.stderr.write(f"{self.address_string()} {fmt % args}\n")

    def _cors(self) -> None:
        origin = self.headers.get("Origin")
        if origin and ORIGIN.fullmatch(origin):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, obj) -> None:
        self._send(
            status,
            json.dumps(obj, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
        )

    def _error(self, status: int, message: str, problems=None, **extra) -> None:
        self._json(status, {"error": message, "problems": problems or [], **extra})

    def _body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ProjectError(f"request body of {n} bytes is too large", status=413)
        return self.rfile.read(n) if n else b""

    def _body_json(self, default=None):
        raw = self._body()
        if not raw:
            if default is not None:
                return default
            raise ProjectError("the request needs a JSON body")
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as e:
            raise ProjectError(f"the body is not JSON: {e}") from e

    def do_OPTIONS(self):  # CORS preflight from the editor
        self.send_response(204)
        self._cors()
        self.send_header("Access-Control-Allow-Methods", "GET, PUT, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def _dispatch(self, method: str) -> None:
        url = urlparse(self.path)
        path = url.path.rstrip("/") or "/"
        found = next(
            (
                (name, match)
                for m, pattern, name in self.ROUTES
                if m == method and (match := re.fullmatch(pattern, path))
            ),
            None,
        )
        if found is None:
            self._body()
            return self._error(404, f"no route {method} {url.path}")
        name, match = found
        try:
            getattr(self, "h_" + name)(query=parse_qs(url.query), **match.groupdict())
        except ProjectError as e:
            self._error(e.status, str(e), e.problems)
        except Busy as e:
            self._error(409, str(e), job=e.job)
        except NotAvailable as e:
            self._error(501, str(e))

    # ---------------------------------------------------------------- calls
    def _reply(self, result: dict) -> None:
        self._json(202 if "job" in result else 200, result)

    def h_project(self, query):
        self._json(200, self.service.summary())

    def h_add_pages(self, query):
        data = self._body()
        if not data:
            raise ProjectError("send the image or PDF as the request body")
        name = query.get("name", ["upload"])[0]
        self._reply(self.service.add_pages(data, self.headers.get("Content-Type", ""), name))

    def h_image(self, query, pid):
        self._send(200, self.service.image(pid), "image/png")

    def h_stage(self, query, pid, what):
        assert what in STAGES
        self._json(200, self.service.stage(pid, what))

    def h_put_layout(self, query, pid):
        self._reply(self.service.put_layout(pid, self._body_json()))

    def h_put_symbols(self, query, pid):
        self._reply(self.service.put_symbols(pid, self._body_json()))

    def h_put_events(self, query, pid):
        self._reply(self.service.put_events(pid, self._body_json()))

    def h_reread(self, query, pid):
        body = self._body_json(default={})
        if not isinstance(body, dict):
            raise ProjectError("the body is a JSON object")
        staves = body.get("staves")
        if staves is not None and not (
            isinstance(staves, list) and all(isinstance(s, str) for s in staves)
        ):
            raise ProjectError("staves is a list of staff ids")
        self._reply(self.service.reread(pid, staves, bool(body.get("replace_person_marks"))))

    def h_accept(self, query, pid):
        self._reply(self.service.accept(pid))

    def h_musicxml(self, query):
        self._send(
            200,
            self.service.musicxml().encode("utf-8"),
            "application/vnd.recordare.musicxml+xml; charset=utf-8",
        )

    def h_history(self, query):
        self._json(200, self.service.history())

    def h_undo(self, query):
        self._body()
        self._reply(self.service.undo())

    def h_job(self, query, jid):
        job = self.service.jobs.get(jid)
        if job is None:
            raise ProjectError(f"no job {jid}", status=404)
        self._json(200, job)


def make_server(service: Service, port: int) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"service": service})
    return ThreadingHTTPServer(("127.0.0.1", port), handler)
