"""Start the local service the editor talks to.

    python -m scorista.service --project DIR [--port 8765] [--fake]
    python -m scorista.service --project DIR --layout-weights L.pt --reader-weights R.pt

With --fake it serves the fixture page with its ground truth as model output (made in DIR
when DIR holds no project) and loads no model. Otherwise both models are loaded once.
"""

from __future__ import annotations

import argparse
import socket
import sys
from pathlib import Path

from .app import Service
from .fake import FakeModels, ensure_fake_project
from .project import Project
from .server import make_server


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m scorista.service", description=__doc__.split("\n")[0]
    )
    ap.add_argument("--project", required=True, type=Path)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--layout-weights", type=Path)
    ap.add_argument("--reader-weights", type=Path)
    ap.add_argument("--device", default=None, help="cuda, cpu or mps (default: cuda if present)")
    ap.add_argument(
        "--allow-origin",
        action="append",
        default=[],
        help="a web origin allowed to call the service, exactly as the browser sends it "
        "(the editor's development page, for example http://localhost:5173); repeatable",
    )
    args = ap.parse_args(argv)
    if args.fake:
        project = ensure_fake_project(args.project)
        models = FakeModels()
    else:
        if args.layout_weights is None or args.reader_weights is None:
            ap.error("give --layout-weights and --reader-weights, or --fake")
        from scorista.pipeline.read import Models

        project = Project(args.project)
        models = Models(args.layout_weights, args.reader_weights, args.device)
    server = make_server(Service(project, models, fake=args.fake), args.port, args.allow_origin)
    print(
        f"scorista service on {socket.gethostname()}, http://127.0.0.1:{args.port}, "
        f"project {args.project}{' (fake)' if args.fake else ''}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
