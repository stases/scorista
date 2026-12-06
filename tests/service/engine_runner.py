"""The engine (`python -m scorista.service`) with stand-in models, for the engine tests.

    python engine_runner.py [service arguments]

`--models` is answered by `standin.GatedModels` (each page takes SCORISTA_TEST_SECONDS) in
place of `scorista.infer`. With SCORISTA_TEST_BLOCK set, the packages the engine must not use
cannot be imported, and at exit the top-level modules that were imported and the network
calls made (audit events: bind, connect, name lookups, sendto) are written to the file it
names.
"""

from __future__ import annotations

import atexit
import importlib.abc
import json
import os
import sys

BLOCKED = {
    "torch",
    "torchvision",
    "ultralytics",
    "scipy",
    "pandas",
    "matplotlib",
    "wandb",
    "verovio",
    "resvg",
    "resvg_py",
    "svgelements",
    "lxml",
    "yaml",
    "requests",
    "huggingface_hub",
    "pyarrow",
    "pypdf",
}


class Blocker(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ImportError(f"{name} is blocked in the engine")
        return None


NETWORK = {
    "socket.bind",
    "socket.connect",
    "socket.sendto",
    "socket.sendmsg",
    "socket.getaddrinfo",
    "socket.gethostbyname",
    "socket.gethostbyaddr",
}
SOCKET_FIRST = {"bind", "connect", "sendto", "sendmsg"}
sockets: list = []
seen: dict = {}  # what the engine set up before loading the models


def audit(event: str, args) -> None:
    if event in NETWORK:  # the address: after the socket, or the name looked up
        sockets.append([event, args[1] if event.split(".")[1] in SOCKET_FIRST else args[0]])


def record(path: str) -> None:
    names = sorted({m.split(".")[0] for m in sys.modules})
    with open(path, "w") as f:
        json.dump({"modules": names, "sockets": sockets, "seen": seen}, f, default=repr)


if os.environ.get("SCORISTA_TEST_BLOCK"):
    sys.meta_path.insert(0, Blocker())
    sys.addaudithook(audit)
    atexit.register(record, os.environ["SCORISTA_TEST_BLOCK"])

from standin import GatedModels  # noqa: E402

import scorista.service.__main__ as engine  # noqa: E402

load_models = engine.load_models


def standin(folder):
    """The engine's own loader up to the import of scorista.infer, then the stand-in."""
    try:
        load_models(folder)
    except Exception:  # no scorista.infer yet, or no models folder: either is fine here
        pass
    seen["ORT_DISABLE_TELEMETRY"] = os.environ.get("ORT_DISABLE_TELEMETRY")
    return GatedModels(seconds=float(os.environ.get("SCORISTA_TEST_SECONDS", "0")))


engine.load_models = standin
sys.exit(engine.main())
