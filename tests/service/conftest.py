"""Helpers of the service tests: a served project over HTTP, stand-in models and assembly."""

from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from scorista.service.app import Service
from scorista.service.fake import FakeModels, init_fake_project
from scorista.service.server import make_server

sys.path.insert(0, str(Path(__file__).parent))
from standin import (  # noqa: E402  (also used by the engine runner)
    BlankModels,
    FixtureModels,
    GatedModels,
    ShuffledModels,
)


class NoModels:
    """Fails any test that runs a model."""

    names = {"layout": "none", "reader": "none"}

    def detect_layout(self, *a, **k):
        raise AssertionError("a model ran")

    def read(self, *a, **k):
        raise AssertionError("a model ran")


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
    def __init__(self, port, service, token=None):
        self.port = port
        self.base = f"http://127.0.0.1:{port}"
        self.service = service
        self.token = token

    def call(self, method, path, body=None, raw=None, ctype="application/json", headers=None):
        data = raw if raw is not None else None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", ctype)
        for k, v in {"X-Scorista-Token": self.token, **(headers or {})}.items():
            if v is not None:  # None: the header is not sent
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
    """start(models=None, fake=True, origins=(), token=None) -> (Client, project folder)."""
    started = []

    def start(models=None, fake=True, origins=(), folder="proj", token=None, service=None):
        root = tmp_path / folder
        if service is None:
            service = Service(init_fake_project(root), models or FakeModels(), fake=fake)
        server = make_server(service, 0, origins, token)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        started.append(server)
        return Client(server.server_address[1], service, token), root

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
        GatedModels=GatedModels,
        BlankModels=BlankModels,
        ShuffledModels=ShuffledModels,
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
