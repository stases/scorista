"""Helpers of the service tests: a served project over HTTP, stand-in models and assembly."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import pytest

from scorista import formats
from scorista.service.app import Service
from scorista.service.fake import FIXTURE, FakeModels, init_fake_project
from scorista.service.server import make_server


class NoModels:
    """Fails any test that runs a model."""

    names = {"layout": "none", "reader": "none"}

    def detect_layout(self, *a, **k):
        raise AssertionError("a model ran")

    def read(self, *a, **k):
        raise AssertionError("a model ran")


class FixtureModels(FakeModels):
    """Both models on the fixture page: the layout model's boxes from its true layout."""

    names = {"layout": "fixture", "reader": "fixture"}

    def __init__(self, fail_on_page: int | None = None):
        super().__init__()
        self.layout = formats.load(FIXTURE / "pages" / "0001" / "layout.json")
        self.pages = 0
        self.fail_on_page = fail_on_page

    def detect_layout(self, gray, space=None):
        self.pages += 1
        if self.pages == self.fail_on_page:
            raise RuntimeError(f"the layout model failed on page {self.pages}")
        boxes = []
        for s in self.layout["systems"]:
            sts = s["staves"]
            ys = [p[1] for st in sts for line in st["lines"] for p in line]
            xs = [p[0] for st in sts for p in st["lines"][0]]
            boxes.append(
                {"cls": "system", "box": [min(xs), min(ys), max(xs), max(ys)], "score": 0.9}
            )
            for st in sts:
                x0, x1 = st["lines"][0][0][0], st["lines"][0][-1][0]
                y0, y1 = st["lines"][0][0][1], st["lines"][4][0][1]
                boxes.append({"cls": "staff", "box": [x0, y0, x1, y1], "score": 0.9})
                for b in s["barlines"]:
                    for c in b["crossings"]:
                        if c["staff"] == st["id"] and b["kind"] != "start":
                            box = [c["x"] - 10, y0, c["x"] + 10, y1]
                            boxes.append({"cls": "barline", "box": box, "score": 0.9})
        return boxes, 21.26


class StubDownstream:
    """Assembly and checks stand-ins: the page's events as they are (or the fixture's), one
    flag on the first cell; calls are counted."""

    def __init__(self, monkeypatch, events: dict):
        import scorista.assemble
        import scorista.checks

        self.calls: list[str] = []
        self.events = events

        def assemble_page(layout, symbols):
            self.calls.append("assemble")
            cells = {c["id"] for c in layout["cells"]}
            kept = [c for c in self.events["cells"] if c["cell"] in cells]
            return {**self.events, "page": layout["page"], "cells": kept}

        def flags(layout, symbols, events):
            self.calls.append("flags")
            n = sum(len(c["events"]) for c in events["cells"])
            return [
                {
                    "cell": layout["cells"][0]["id"],
                    "kind": "stub",
                    "marks": [],
                    "text": f"{n} events",
                }
            ]

        monkeypatch.setattr(scorista.assemble, "assemble_page", assemble_page, raising=False)
        monkeypatch.setattr(scorista.checks, "flags", flags, raising=False)


class Client:
    def __init__(self, port, service):
        self.port = port
        self.base = f"http://127.0.0.1:{port}"
        self.service = service

    def call(self, method, path, body=None, raw=None, ctype="application/json", headers=None):
        data = raw if raw is not None else None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", ctype)
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def json(self, method, path, body=None, raw=None, headers=None, ctype="application/json"):
        status, _, data = self.call(method, path, body, raw, ctype, headers)
        return status, json.loads(data)

    def finish(self, reply):
        """The result of a call, waiting for its job when it started one."""
        status, obj = reply
        if status == 202:
            job = self.service.jobs.wait(obj["job"]["id"])
            status2, polled = self.json("GET", f"/jobs/{job['id']}")
            assert status2 == 200 and polled["state"] == "done", polled
            return polled["result"]
        assert status == 200, obj
        return obj


@pytest.fixture
def served(tmp_path):
    """start(models=None, fake=True, origins=()) -> (Client, project folder)."""
    started = []

    def start(models=None, fake=True, origins=(), folder="proj"):
        root = tmp_path / folder
        project = init_fake_project(root)
        service = Service(project, models or FakeModels(), fake=fake)
        server = make_server(service, 0, origins)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        started.append(server)
        return Client(server.server_address[1], service), root

    yield start
    for server in started:
        server.shutdown()
        server.server_close()


def tree(root, skip=("edits.json", "history")) -> dict:
    """Every file of a project folder (by path) and its bytes, without the edit log."""
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.relative_to(root).parts[0] not in skip
    }


@pytest.fixture
def kit():
    """The helpers above, for test modules (which cannot import this conftest)."""
    from types import SimpleNamespace

    return SimpleNamespace(
        NoModels=NoModels,
        FixtureModels=FixtureModels,
        StubDownstream=StubDownstream,
        tree=tree,
    )


@pytest.fixture
def without_downstream(monkeypatch):
    """Assembly, checks and score as while their code had not landed."""
    from scorista.pipeline import downstream

    def missing(name):
        def call(*a, **k):
            raise downstream.NotAvailable(f"scorista.{name} is not available yet (test)")

        return call

    for name in ("assemble_page", "flags", "build_score", "musicxml"):
        monkeypatch.setattr(downstream, name, missing(name))
