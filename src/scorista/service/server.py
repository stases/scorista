"""The HTTP side of the service: routes, JSON in and out, the page image as PNG.

Built on the standard library's threading HTTP server: the service has one local user and a
dozen calls, so a framework would add a dependency and nothing the editor needs. It binds to
127.0.0.1 only. Errors are JSON `{"error": message, "problems": [...]}` with status 400
(malformed input), 403 (a request from a web page), 404 (no such page, file or route), 409
(busy, nothing to undo), 411 and 413 (body without length, too large), 501 (a stage whose code
has not landed, or no models in fake mode).

Who may call: the editor app's main process, which sends no `Origin` header, and the origins
given with `--allow-origin` (the editor's development page in a browser; `http://127.0.0.1:*`
allows that origin on any port). Before a request is dispatched the `Host` header must name
this computer (127.0.0.1 or localhost, with any port, since a tunnel may forward another
one: no DNS rebinding), an `Origin` header must be one of the allowed origins, and a
browser's `Sec-Fetch-Site` other than same-origin or none needs an allowed `Origin`. So a web
page open in a browser on the same machine can neither change nor read the project.
"""

from __future__ import annotations

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .app import STAGES, Busy, NotAvailable, ProjectError, Service

MAX_BODY = 512 * 1024 * 1024  # a large scanned PDF
PAGE = r"/pages/(?P<pid>\d{4})"


class Handler(BaseHTTPRequestHandler):
    service: Service  # set by make_server
    origins: frozenset = frozenset()
    port: int = 0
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
        ("POST", PAGE + r"/right", "right"),
        ("GET", r"/musicxml", "musicxml"),
        ("GET", r"/history", "history"),
        ("POST", r"/undo", "undo"),
        ("POST", r"/redo", "redo"),
        ("GET", r"/jobs/(?P<jid>j\d+)", "job"),
    ]

    # ---------------------------------------------------------------- plumbing
    def log_message(self, fmt, *args):
        sys.stderr.write(f"{self.address_string()} {fmt % args}\n")

    def _allowed(self, origin: str | None) -> bool:
        """An origin given with --allow-origin, exactly, or one with any port where the
        allowed origin ends in ":*" (a development server on a random port)."""
        if origin is None:
            return False
        for allowed in self.origins:
            if origin == allowed:
                return True
            if allowed.endswith(":*"):
                head, _, port = origin.rpartition(":")
                if head == allowed[:-2] and port.isdigit():
                    return True
        return False

    def _cors(self) -> None:
        origin = self.headers.get("Origin")
        if self._allowed(origin):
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

    def _admitted(self) -> str | None:
        """Why the request is refused before dispatch, or None."""
        # any port: an SSH tunnel may forward another local port to this one
        host, _, port = (self.headers.get("Host") or "").rpartition(":")
        if host not in ("127.0.0.1", "localhost") or not port.isdigit():
            return f"Host {self.headers.get('Host')!r} is not this service"
        origin = self.headers.get("Origin")
        if origin is not None and not self._allowed(origin):
            return (
                f"requests from {origin!r} are not allowed (start the service with --allow-origin)"
            )
        site = self.headers.get("Sec-Fetch-Site")
        if site not in (None, "same-origin", "none") and not self._allowed(origin):
            return "requests from other web pages are not allowed"
        return None

    def _body(self) -> bytes:
        return self.raw

    def _read_body(self) -> bytes:
        """The request's body, read in full before dispatch, so that nothing of it is left on
        a kept-alive connection (one whose body is refused unread is closed)."""
        keep, self.close_connection = self.close_connection, True
        if self.headers.get("Transfer-Encoding"):
            raise ProjectError("send the body with a Content-Length", status=411)
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError as e:
            raise ProjectError("Content-Length is not a number") from e
        if n < 0 or n > MAX_BODY:
            raise ProjectError(f"request body of {n} bytes is too large", status=413)
        data = self.rfile.read(n) if n else b""
        if len(data) != n:
            raise ProjectError(f"the body has {len(data)} of the {n} bytes its length says")
        self.close_connection = keep
        return data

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

    def _object(self) -> dict:
        body = self._body_json(default={})
        if not isinstance(body, dict):
            raise ProjectError("the body is a JSON object")
        return body

    def do_OPTIONS(self):  # CORS preflight from the editor's development page
        refused = self._admitted()
        if refused:
            return self._error(403, refused)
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
        refused = self._admitted()
        if refused:
            self.close_connection = True
            return self._error(403, refused)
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
        try:
            self.raw = b""
            self.raw = self._read_body()
            if found is None:
                raise ProjectError(f"no route {method} {url.path}", status=404)
            name, match = found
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
        reread = query.get("reread", ["true"])[-1]
        if reread not in ("true", "false"):
            raise ProjectError("reread is true or false")
        self._reply(self.service.put_layout(pid, self._body_json(), reread == "true"))

    def h_put_symbols(self, query, pid):
        self._reply(self.service.put_symbols(pid, self._body_json()))

    def h_put_events(self, query, pid):
        self._reply(self.service.put_events(pid, self._body_json()))

    def h_reread(self, query, pid):
        body = self._object()
        staves = body.get("staves")
        if staves is not None and not (
            isinstance(staves, list) and all(isinstance(s, str) for s in staves)
        ):
            raise ProjectError("staves is a list of staff ids")
        replace = body.get("replace_person_marks", False)
        if not isinstance(replace, bool):
            raise ProjectError("replace_person_marks is true or false (a JSON boolean)")
        self._reply(self.service.reread(pid, staves, replace))

    def h_accept(self, query, pid):
        self._reply(self.service.accept(pid))

    def h_right(self, query, pid):
        body = self._object()
        cell, right = body.get("cell"), body.get("right", True)
        if not isinstance(cell, str) or not isinstance(right, bool):
            raise ProjectError('the body is {"cell": cell id, "right": true or false}')
        self._reply(self.service.right(pid, cell, right))

    def h_musicxml(self, query):
        self._send(
            200,
            self.service.musicxml().encode("utf-8"),
            "application/vnd.recordare.musicxml+xml; charset=utf-8",
        )

    def h_history(self, query):
        self._json(200, self.service.history())

    def _expected(self) -> str | None:
        edit = self._object().get("edit")
        if edit is not None and not isinstance(edit, str):
            raise ProjectError("edit is an edit id")
        return edit

    def h_undo(self, query):
        self._reply(self.service.undo(self._expected()))

    def h_redo(self, query):
        self._reply(self.service.redo(self._expected()))

    def h_job(self, query, jid):
        job = self.service.jobs.get(jid)
        if job is None:
            raise ProjectError(f"no job {jid}", status=404)
        self._json(200, job)


def make_server(service: Service, port: int, origins=()) -> ThreadingHTTPServer:
    """The service's server on 127.0.0.1:`port` (0: any free port); `origins` are the web
    origins allowed to call it (exactly as the browser sends them)."""
    handler = type("BoundHandler", (Handler,), {"service": service, "origins": frozenset(origins)})
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    handler.port = server.server_address[1]
    return server
