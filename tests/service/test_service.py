"""The service in fake mode, over HTTP: every call, undo byte for byte, re-reads that keep the
person's marks, barline edits that run no model, and malformed input that changes nothing."""

from __future__ import annotations

import copy
import json
import threading
import urllib.error
import urllib.request

import pytest

from scorista import formats
from scorista.formats import geometry as geo
from scorista.service.app import Service
from scorista.service.fake import FakeModels, init_fake_project
from scorista.service.server import make_server

PNG = b"\x89PNG\r\n\x1a\n"


class NoModels:
    """Fails any test that runs a model."""

    names = {"layout": "none", "reader": "none"}

    def detect_layout(self, *a, **k):
        raise AssertionError("a model ran")

    def read(self, *a, **k):
        raise AssertionError("a model ran")


@pytest.fixture
def served(tmp_path):
    def start(models=None):
        project = init_fake_project(tmp_path / "proj")
        service = Service(project, models or FakeModels(), fake=True)
        server = make_server(service, 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        started.append(server)
        return Client(server.server_address[1], service), tmp_path / "proj"

    started = []
    yield start
    for server in started:
        server.shutdown()
        server.server_close()


class Client:
    def __init__(self, port, service):
        self.base = f"http://127.0.0.1:{port}"
        self.service = service

    def call(self, method, path, body=None, raw=None, ctype="application/json"):
        data = raw if raw is not None else None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", ctype)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.headers.get("Content-Type"), r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type"), e.read()

    def json(self, method, path, body=None, raw=None):
        status, _, data = self.call(method, path, body, raw)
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


def tree(root):
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


def test_every_call(served):
    c, _ = served()
    status, proj = c.json("GET", "/project")
    assert status == 200 and proj["fake"] and [p["id"] for p in proj["pages"]] == ["0001"]
    assert proj["pages"][0]["state"] == "read"

    status, ctype, data = c.call("GET", "/pages/0001/image")
    assert status == 200 and ctype == "image/png" and data.startswith(PNG)
    for what in ("layout", "symbols", "events", "text"):
        status, obj = c.json("GET", f"/pages/0001/{what}")
        assert status == 200 and obj["kind"] == "prediction"
    status, obj = c.json("GET", "/pages/0001/flags")
    assert status == 404 and "assembly" in obj["error"]

    status, sym = c.json("GET", "/pages/0001/symbols")
    low = [m for m in sym["marks"] if m["score"] < 0.5]
    assert 0 < len(low) < len(sym["marks"]) / 3  # doubtful marks to show
    sym["marks"][0]["cls"] = (
        "notehead.half" if sym["marks"][0]["cls"] != "notehead.half" else "notehead.black"
    )
    res = c.finish(c.json("PUT", "/pages/0001/symbols", sym))
    assert res["edit"] == "e1" and res["assembled"] is False and "not available" in res["note"]
    assert res["changes"][0]["after"]["by"] == "person"

    status, ev = c.json("GET", "/pages/0001/events")
    ev["cells"][0]["events"][0]["articulations"] = ["accent"]
    res = c.finish(c.json("PUT", "/pages/0001/events", ev))
    assert res["files"] == ["events.json"]

    status, lay = c.json("GET", "/pages/0001/layout")
    lay["text_blocks"][0]["role"] = "other"
    lay["text_blocks"][0]["owner"] = None
    res = c.finish(c.json("PUT", "/pages/0001/layout", lay))
    assert res["files"] == ["layout.json"] and res["reread"] == []

    res = c.finish(c.json("POST", "/pages/0001/reread", {"staves": ["st2"]}))
    assert res["reread"] == ["st2"]

    res = c.finish(c.json("POST", "/pages/0001/accept"))
    assert res["state"] == "accepted"
    status, proj = c.json("GET", "/project")
    assert proj["pages"][0]["state"] == "accepted" and proj["edits"] == 5

    status, obj = c.json("GET", "/musicxml")
    assert status == 501 and "assembly" in obj["error"]
    status, hist = c.json("GET", "/history")
    assert [e["call"] for e in hist["edits"]][-1] == "POST /pages/0001/accept"
    status, obj = c.json("POST", "/undo")
    assert status == 200 and obj["undone"] == "e5"
    status, obj = c.json("POST", "/pages", raw=b"\x89PNG....")
    assert status == 501
    status, obj = c.json("GET", "/jobs/j99")
    assert status == 404
    status, obj = c.json("GET", "/pages/0002/layout")
    assert status == 404


def test_edit_and_undo_restore_files_byte_for_byte(served):
    c, root = served()
    before = tree(root)
    _, sym = c.json("GET", "/pages/0001/symbols")
    sym["marks"] = sym["marks"][1:]  # delete a mark
    sym["marks"][3]["position"] = (
        (sym["marks"][3]["position"] or 0) + 1
        if sym["marks"][3]["cls"].startswith("notehead")
        else sym["marks"][3]["position"]
    )
    c.finish(c.json("PUT", "/pages/0001/symbols", sym))
    _, lay = c.json("GET", "/pages/0001/layout")
    st = lay["systems"][0]["staves"][0]
    for line in st["lines"]:
        for p in line:
            p[1] = round(p[1] + 1.0, 2)  # a staff moved: refit, read again
    c.finish(c.json("PUT", "/pages/0001/layout", lay))
    c.finish(c.json("POST", "/pages/0001/accept"))
    assert tree(root) != before
    for _ in range(3):
        assert c.json("POST", "/undo")[0] == 200
    assert tree(root) == before
    assert c.json("POST", "/undo")[0] == 409


def test_reread_keeps_marks_the_person_changed_or_added(served):
    c, _ = served()
    _, sym = c.json("GET", "/pages/0001/symbols")
    mine = next(m for m in sym["marks"] if m["staff"] == "st1" and m["cls"] == "notehead.black")
    mine["cls"] = "notehead.half"
    added = {
        **copy.deepcopy(mine),
        "id": None,
        "cls": "accidental.natural",
        "box": [mine["box"][0] - 30, mine["box"][1] - 10, mine["box"][0] - 20, mine["box"][3] + 10],
        "position": None,
    }
    sym["marks"].append(added)
    c.finish(c.json("PUT", "/pages/0001/symbols", sym))
    _, mid = c.json("GET", "/pages/0001/symbols")
    people = [m for m in mid["marks"] if m["by"] == "person"]
    assert len(people) == 2
    others = [m for m in mid["marks"] if m["staff"] != "st1"]

    res = c.finish(c.json("POST", "/pages/0001/reread", {"staves": ["st1"]}))
    _, after = c.json("GET", "/pages/0001/symbols")
    for p in people:
        assert p in after["marks"]
    assert [m for m in after["marks"] if m["staff"] != "st1"] == others
    # the model's notehead under the person's half note is not added a second time
    same = [m for m in after["marks"] if m["box"] == mine["box"]]
    assert len(same) == 1 and same[0]["cls"] == "notehead.half"
    new_model = [m for m in after["marks"] if m["staff"] == "st1" and m["by"] == "model"]
    assert new_model and not {m["id"] for m in new_model} & {m["id"] for m in mid["marks"]}
    assert any(ch["op"] == "add" for ch in res["changes"])

    # asked for, the re-read replaces the person's marks too
    c.finish(
        c.json("POST", "/pages/0001/reread", {"staves": ["st1"], "replace_person_marks": True})
    )
    _, last = c.json("GET", "/pages/0001/symbols")
    assert not [m for m in last["marks"] if m["staff"] == "st1" and m["by"] == "person"]


def test_moved_barline_changes_cells_but_runs_no_model(served):
    c, root = served(NoModels())
    _, lay = c.json("GET", "/pages/0001/layout")
    _, sym = c.json("GET", "/pages/0001/symbols")
    bar = lay["systems"][0]["barlines"][1]
    assert bar["kind"] == "single"
    old_x = {x["staff"]: x["x"] for x in bar["crossings"]}
    start = lay["systems"][0]["barlines"][0]["crossings"][0]["x"]
    shift = round(0.4 * (old_x["st1"] - start), 2)
    for x in bar["crossings"]:
        x["x"] = round(x["x"] - shift, 2)  # into the bar before
    reply = c.json("PUT", "/pages/0001/layout", lay)
    assert reply[0] == 200  # no job
    res = reply[1]
    assert set(res["files"]) >= {"layout.json", "symbols.json"} and res["reread"] == []
    _, new_lay = c.json("GET", "/pages/0001/layout")
    _, new_sym = c.json("GET", "/pages/0001/symbols")
    idx = geo.LayoutIndex(new_lay)
    moved = [
        m
        for m in new_sym["marks"]
        if m["staff"] in old_x and old_x[m["staff"]] - shift <= geo.anchor(m)[0] < old_x[m["staff"]]
    ]
    assert moved
    for m in moved:  # these marks now belong to the bar after the moved barline
        cell = idx.cells[m["cell"]]
        assert cell["left"] == bar["id"]
    assert {m["id"] for m in new_sym["marks"]} == {m["id"] for m in sym["marks"]}
    assert formats.validate_page_set(root / "pages" / "0001") == []


def test_malformed_input_gives_an_error_and_changes_nothing(served):
    c, root = served()
    before = tree(root)
    _, sym = c.json("GET", "/pages/0001/symbols")
    broken = copy.deepcopy(sym)
    del broken["marks"][0]["open"]
    status, obj = c.json("PUT", "/pages/0001/symbols", broken)
    assert status == 400 and obj["problems"]
    status, obj = c.json("PUT", "/pages/0001/symbols", raw=b"{not json")
    assert status == 400 and "not JSON" in obj["error"]
    bad_staff = copy.deepcopy(sym)
    bad_staff["marks"][0]["staff"] = "st99"
    assert c.json("PUT", "/pages/0001/symbols", bad_staff)[0] == 400
    _, lay = c.json("GET", "/pages/0001/layout")
    crossed = copy.deepcopy(lay)
    st = crossed["systems"][0]["staves"][0]
    st["lines"][0], st["lines"][4] = st["lines"][4], st["lines"][0]  # lines out of order
    crossed["systems"][0]["barlines"].append(copy.deepcopy(crossed["systems"][0]["barlines"][1]))
    status, obj = c.json("PUT", "/pages/0001/layout", crossed)
    assert status == 400, obj
    _, ev = c.json("GET", "/pages/0001/events")
    ev["cells"][0]["events"][0]["duration"] = "0"
    status, obj = c.json("PUT", "/pages/0001/events", ev)
    assert status == 400 and obj["problems"]
    assert c.json("POST", "/pages/0001/reread", {"staves": ["nope"]})[0] == 400
    assert c.json("POST", "/pages/0001/reread", {"staves": "st1"})[0] == 400
    assert c.json("GET", "/nowhere")[0] == 404
    assert tree(root) == before


def test_downstream_stages_are_called_through_the_adapter(served, monkeypatch):
    """With assembly and score code present (stubs here), edits assemble the page again,
    flags are stored, and MusicXML is made from the current state."""
    import scorista.assemble
    import scorista.checks
    import scorista.export
    import scorista.stitch

    calls = []
    c, root = served(NoModels())
    _, events = c.json("GET", "/pages/0001/events")

    def assemble_page(layout, symbols):
        calls.append("assemble")
        return {
            **events,
            "cells": [
                e for e in events["cells"] if e["cell"] in {x["id"] for x in layout["cells"]}
            ],
        }

    def flags(layout, symbols, ev):
        calls.append("flags")
        return [{"cell": layout["cells"][0]["id"], "check": "stub", "detail": "doubtful"}]

    monkeypatch.setattr(scorista.assemble, "assemble_page", assemble_page, raising=False)
    monkeypatch.setattr(scorista.checks, "flags", flags, raising=False)
    monkeypatch.setattr(
        scorista.stitch, "build_score", lambda pages: {"pages": len(pages)}, raising=False
    )
    monkeypatch.setattr(
        scorista.export, "musicxml", lambda score: "<score-partwise/>", raising=False
    )

    _, sym = c.json("GET", "/pages/0001/symbols")
    sym["marks"][2]["cls"] = (
        "rest.quarter" if sym["marks"][2]["geometry"] is None else sym["marks"][2]["cls"]
    )
    sym["marks"][2]["position"] = (
        None if sym["marks"][2]["cls"] == "rest.quarter" else sym["marks"][2]["position"]
    )
    res = c.finish(c.json("PUT", "/pages/0001/symbols", sym))
    assert res["assembled"] is True and calls == ["assemble", "flags"]
    status, fl = c.json("GET", "/pages/0001/flags")
    assert status == 200 and fl["flags"][0]["check"] == "stub"
    _, proj = c.json("GET", "/project")
    assert proj["pages"][0]["flags"] == 1 and proj["pages"][0]["stale"] == []
    status, ctype, xml = c.call("GET", "/musicxml")
    assert status == 200 and xml == b"<score-partwise/>" and "musicxml" in ctype
    assert json.loads((root / "score.json").read_text()) == {"pages": 1}
