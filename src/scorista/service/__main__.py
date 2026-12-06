"""Start the local service: for the editor on the cluster, or as the engine of the Mac app.

    python -m scorista.service --project DIR [--port 8765] [--fake]
    python -m scorista.service --project DIR --layout-weights L.pt --reader-weights R.pt
    python -m scorista.service --project-root DIR --models MODELS --port 0 --token T \\
        --parent-pid PID

With --fake it serves the fixture page with its ground truth as model output (made in DIR
when DIR holds no project) and loads no model. Otherwise both models are loaded once: from a
models folder (manifest.json, through `scorista.infer`) or from two PyTorch checkpoints.

--project serves one project (made on first use); --project-root names the folder whose
projects the service lists, makes and opens through calls (docs/editor/service.md), and with
it alone no project is open at start. The engine's log is `<root>/logs/engine.log` (the root
is the folder that holds --project when no --project-root is given), rotated by size.

One engine at a time: with --project-root the engine takes an exclusive lock on the root
before anything else, and every project it opens takes its own; when another process holds
either, the engine does not start: stdout carries `{"error": ..., "reason": "in use"}` in place
of the port line and the exit status is 3. App mode (--project-root or --parent-pid) needs a
non-empty token, and --parent-pid must be the engine's own parent.

Stdout carries one line, `{"port": N}`, once the service listens; anything else written to
stdout, by Python or a library, goes to stderr. SIGTERM, SIGINT or the end of the process
--parent-pid stop the service cleanly: no new requests, a running job is cancelled (reading
new pages stops between pages, nothing of it is published), and the process exits holding the
project lock, so that no change of the project folder is cut in half (each change is a
journalled transaction in any case; `project.py`).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import signal
import socket
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from scorista import __version__

from .app import Service
from .fake import FakeModels, ensure_fake_project
from .jobs import NotRunning
from .project import Locked, Project, hold
from .server import make_server

log = logging.getLogger("scorista.service")
LOG_BYTES, LOG_FILES = 1_000_000, 3  # engine.log and up to three older ones
STOP_WAIT = 10  # seconds a running job gets to stop at shutdown
IN_USE = 3  # exit status when another engine holds the root or the project


def load_models(folder: Path):
    """The models of a models folder (manifest.json), through ONNX Runtime."""
    # ONNX Runtime 1.32 sends usage events to Microsoft (DNS and HTTPS calls, measured under
    # strace) and keeps a device id and an event store under ~/.cache unless this is set
    # before it starts; the engine makes no network call and writes nothing outside the root.
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    from scorista.infer import load

    return load(folder)


def port_channel():
    """A stream to the real stdout for the port line; stdout itself then goes to stderr."""
    out = os.fdopen(os.dup(1), "w")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return out


def setup_logging(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        folder / "engine.log", maxBytes=LOG_BYTES, backupCount=LOG_FILES, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(process)d %(levelname)s %(message)s"))
    logger = logging.getLogger("scorista")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def parent_gone(pid: int) -> bool:
    """Whether our parent `pid` has ended: then our parent pid changes, also when it was
    killed, and a later process with the same pid cannot be taken for it."""
    return os.getppid() != pid


def refuse(out, message: str) -> int:
    """Stop before serving: one line `{"error": ..., "reason": "in use"}` on stdout (in place
    of the port line) and the message on stderr; exit status 3."""
    print(json.dumps({"error": message, "reason": "in use"}), file=out, flush=True)
    print(f"scorista engine: {message}", file=sys.stderr, flush=True)
    return IN_USE


def shut_down(server, service: Service, why: str) -> None:
    """Stop serving, cancel a running job and wait for it a little, then take the project lock
    for good (no transaction is half applied while it is held) and close."""
    log.info("stopping: %s", why)
    server.shutdown()
    job = service.jobs.running()
    if job is not None:
        try:
            service.jobs.cancel(job["id"])
        except NotRunning:
            pass
        end = time.monotonic() + STOP_WAIT
        while service.jobs.running() is not None and time.monotonic() < end:
            time.sleep(0.05)
    service.lock.acquire()  # never released: the process ends holding it
    server.server_close()
    log.info("stopped")
    logging.shutdown()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m scorista.service", description=__doc__.split("\n")[0]
    )
    ap.add_argument("--project", type=Path, help="serve this project (made on first use)")
    ap.add_argument(
        "--project-root",
        type=Path,
        help="the folder of all projects: listed, made and opened through calls",
    )
    ap.add_argument("--port", type=int, default=8765, help="0: any free port")
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--models", type=Path, help="models folder (default: $SCORISTA_MODELS)")
    ap.add_argument("--layout-weights", type=Path)
    ap.add_argument("--reader-weights", type=Path)
    ap.add_argument("--device", default=None, help="cuda, cpu or mps (default: cuda if present)")
    ap.add_argument(
        "--token",
        default=os.environ.get("SCORISTA_TOKEN"),
        help="every request must carry it in X-Scorista-Token (default: $SCORISTA_TOKEN; the "
        "environment is not visible to other users, the command line is)",
    )
    ap.add_argument("--parent-pid", type=int, help="stop when this process has ended")
    ap.add_argument(
        "--allow-origin",
        action="append",
        default=[],
        help="a web origin allowed to call the service, exactly as the browser sends it "
        "(the editor's development page, for example http://localhost:5173); repeatable",
    )
    args = ap.parse_args(argv)
    if args.project is None and args.project_root is None:
        ap.error("give --project or --project-root")
    if args.fake and args.project is None:
        ap.error("--fake serves one project: give --project")
    models_folder = args.models or (
        Path(os.environ["SCORISTA_MODELS"]) if os.environ.get("SCORISTA_MODELS") else None
    )
    if (
        not args.fake
        and models_folder is None
        and not (args.layout_weights and args.reader_weights)
    ):
        ap.error("give --models (or SCORISTA_MODELS), both --*-weights, or --fake")
    if args.token is not None and not args.token.strip():
        ap.error("the token is empty")
    if (args.project_root or args.parent_pid is not None) and args.token is None:
        ap.error("an engine for the app (--project-root, --parent-pid) needs a token")
    if args.parent_pid is not None and (args.parent_pid <= 1 or args.parent_pid != os.getppid()):
        ap.error(f"--parent-pid {args.parent_pid} is not this process's parent")

    stop = threading.Event()
    why = ["signal"]
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    out = port_channel()
    root = (args.project_root or args.project.resolve().parent).resolve()
    project = None
    try:  # the root's or the project's lock comes before any recovery or log line
        if args.project_root is not None:
            hold(root)
        if args.fake:
            project = ensure_fake_project(args.project)
        elif args.project is not None:
            project = Project(args.project)
    except Locked as e:
        return refuse(out, str(e))
    setup_logging(root / "logs")
    log.info(
        "scorista %s, Python %s, %s, pid %d, parent %s",
        __version__,
        platform.python_version(),
        platform.platform(),
        os.getpid(),
        args.parent_pid,
    )
    try:
        if args.fake:
            models = FakeModels()
        else:
            if models_folder is not None:
                models = load_models(models_folder)
            else:
                from scorista.pipeline.read import Models

                models = Models(args.layout_weights, args.reader_weights, args.device)
        service = Service(project, models, fake=args.fake, root=root)
        server = make_server(service, args.port, args.allow_origin, args.token)
    except Exception:
        log.exception("start failed")
        raise
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("listening on 127.0.0.1:%d, models %s", port, getattr(models, "names", None))
    print(json.dumps({"port": port}), file=out, flush=True)
    print(
        f"scorista service on {socket.gethostname()}, http://127.0.0.1:{port}"
        f"{' (fake)' if args.fake else ''}",
        file=sys.stderr,
        flush=True,
    )
    while not stop.wait(1):
        if args.parent_pid is not None and parent_gone(args.parent_pid):
            why[0] = f"parent process {args.parent_pid} has ended"
            break
    shut_down(server, service, why[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
