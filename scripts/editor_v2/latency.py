"""Measure the warm editor over HTTP on a disposable copy of a real-model project."""

import argparse
import json
import math
import shutil
import statistics
import tempfile
import threading
import uuid
from pathlib import Path
from time import perf_counter
from urllib.request import Request, urlopen

from scorista.service.app import Service
from scorista.service.project import Project
from scorista.service.server import make_server


def measure(project, repeats):
    project = Project(project)
    server = make_server(Service(project, None), 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"

    def call(path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        start = perf_counter()
        with urlopen(
            Request(base + path, data=data, headers={"Content-Type": "application/json"})
        ) as r:
            result = json.load(r)
        return result, 1000 * (perf_counter() - start)

    try:
        doc, _ = call("/editor/document")
        for cell in doc["cells"]:
            route = f"/editor/bar?part={cell['part']}&bar={cell['bar']}&context=0"
            bar, _ = call(route)
            note = next(
                (
                    n
                    for voice in bar["voices"]
                    for e in voice["events"]
                    for n in e["notes"]
                    if n["head"]
                ),
                None,
            )
            if note:
                break
        else:
            raise ValueError("The project has no selectable printed note")
        revision = doc["revision"]
        times = {"save": [], "refresh": []}
        for i in range(repeats):
            step = 1 if note["position"] < 20 else -1
            value = note["position"] + (step if i % 2 == 0 else 0)
            result, elapsed = call(
                "/editor/commands",
                dict(
                    request=str(uuid.uuid4()),
                    base_revision=revision,
                    label="Move note",
                    ops=[
                        dict(op="note.position", page=cell["page"], target=note["key"], value=value)
                    ],
                ),
            )
            assert result["transaction"] is not None, result
            revision = result["revision"]
            bar, refresh = call(route)
            assert bar["revision"] == revision and any(
                n["key"] == note["key"] and n["position"] == value
                for v in bar["voices"]
                for e in v["events"]
                for n in e["notes"]
            )
            times["save"].append(elapsed)
            times["refresh"].append(refresh)
        return dict(
            repetitions=repeats,
            pages=len({c["page"] for c in doc["cells"]}),
            staves=len({(c["page"], c["staff_id"]) for c in doc["cells"]}),
            cells=len(doc["cells"]),
            **{
                k: dict(
                    median_ms=round(statistics.median(v), 1),
                    p95_ms=round(sorted(v)[math.ceil(0.95 * len(v)) - 1], 1),
                )
                for k, v in times.items()
            },
        )
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
        project.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--repeats", type=int, default=30)
    parser.add_argument("--scratch", type=Path, help="measure writes on this filesystem")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=args.scratch) as tmp:
        copy = Path(tmp) / "project"
        shutil.copytree(args.project, copy)
        print(json.dumps(measure(copy, args.repeats), indent=2))


if __name__ == "__main__":
    main()
