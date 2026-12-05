"""Stand-in for the app's engine, until the engine bundle (packaging/engine) exists.

    python app/standin/engine.py --project-root DIR --models DIR --port 0 --token T --parent-pid PID

It is the repository's local service (src/scorista/service) started the way the app starts its
engine: on 127.0.0.1 at a free port, printing one line `{"port": N}` when ready, refusing every
request without the header `X-Scorista-Token: T` (403), and exiting when the process PID is gone.
Every project under DIR is addressed as `/projects/<name>/<call of docs/editor/service.md>`; its
folder is made on first use.

What it does not do: read. Reading a page, as in the service's --fake mode, hands back the fixture
page tests/data/fixtures/trio as the models' output (layout and marks with the fixture's ground
truth, scores of 0.9); an image of another size gets a page without staves. Bar numbers are left out, as the layout model leaves them. Everything after the
models runs for real: assembly, checks, the score and its MusicXML. SCORISTA_STANDIN_DELAY (seconds
per page, default 0.5) slows reading down so that progress and stopping can be seen.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from scorista import formats
from scorista.pipeline import read as pipeline_read
from scorista.service import app as service_app
from scorista.service.app import Service
from scorista.service.project import Project
from scorista.service.server import Handler, make_server

FIXTURE = Path(__file__).resolve().parents[2] / "tests" / "data" / "fixtures" / "trio" / "pages" / "0001"
STANDIN = {"kind": "model", "name": "stand-in (fixture ground truth)", "version": "1"}
DELAY = float(os.environ.get("SCORISTA_STANDIN_DELAY", "0.5"))
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")


def _as_model(obj: dict) -> None:
    obj["by"] = "model"
    obj["score"] = 0.9


def fake_read(image, models, page_id, page_number=None, progress=None, seed=0):
    """page.json, layout.json and symbols.json of a page, as pipeline.read.read_page returns them."""
    report = progress or (lambda stage, done, total: None)
    report("layout", 0, 1)
    time.sleep(DELAY / 2)
    head = {"page": page_id, "kind": "prediction", "producer": dict(STANDIN), "edited_by": []}
    layout = {**formats.load(FIXTURE / "layout.json"), **head}
    symbols = {**formats.load(FIXTURE / "symbols.json"), **head}
    page = pipeline_read.page_file(page_id, image.size, page_number)
    if list(image.size) != [page["width"], page["height"]] or image.size != (2480, 3507):
        layout.update(systems=[], cells=[], text_blocks=[])
        symbols["marks"] = []
    for s in layout["systems"]:
        for o in (s, *s["staves"], *s["barlines"], *s["groups"]):
            _as_model(o)
    for o in (*layout["text_blocks"], *symbols["marks"]):
        _as_model(o)
    for c in layout["cells"]:  # the layout model reads no bar numbers
        c["bar"] = {**c["bar"], "number": None, "index": None}
    staves = sum(len(s["staves"]) for s in layout["systems"])
    report("reading staves", 0, staves)
    time.sleep(DELAY / 2)
    report("reading staves", staves, staves)
    return {"page.json": page, "layout.json": layout, "symbols.json": symbols}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--project-root", required=True, type=Path)
    ap.add_argument("--models", required=True, type=Path)
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--token", required=True)
    ap.add_argument("--parent-pid", type=int, required=True)
    args = ap.parse_args(argv)
    service_app.read_page = fake_read
    root = args.project_root
    root.mkdir(parents=True, exist_ok=True)
    services: dict[str, Service] = {}
    lock = threading.Lock()

    def service(name: str) -> Service:
        with lock:
            if name not in services:
                services[name] = Service(Project(root / name), models=None)
            return services[name]

    class RootHandler(Handler):
        def _dispatch(self, method):
            if self.headers.get("X-Scorista-Token") != args.token:
                self.close_connection = True
                return self._error(403, "wrong or missing token")
            m = re.fullmatch(r"/projects/([^/]+)(/[^?]*)(\?.*)?", self.path)
            if m is None or not NAME.fullmatch(m[1]):
                self.close_connection = True
                return self._error(404, f"no route {method} {self.path}")
            self.service = service(m[1])
            self.path = m[2] + (m[3] or "")
            return super()._dispatch(method)

    server = make_server(None, args.port)
    server.RequestHandlerClass = type("Bound", (RootHandler,), {"port": server.server_address[1]})

    def watch():
        while True:
            try:
                os.kill(args.parent_pid, 0)
            except ProcessLookupError:
                os._exit(0)
            except PermissionError:
                pass
            if os.getppid() == 1:
                os._exit(0)
            time.sleep(0.5)

    threading.Thread(target=watch, daemon=True).start()
    print(json.dumps({"port": server.server_address[1]}), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
