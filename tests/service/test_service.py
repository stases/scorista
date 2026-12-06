"""The service in fake mode, over HTTP: every call, undo and redo byte for byte, re-reads that
keep the person's work, barline edits that run no model, malformed input that changes
nothing, and the downstream stages through the adapter."""

from __future__ import annotations

import copy
import http.client
import json
import threading

import pytest

from scorista import formats
from scorista.formats import geometry as geo
from scorista.service.fake import FakeModels

PNG = b"\x89PNG\r\n\x1a\n"


def test_every_call(served, without_downstream):
    c, _ = served()
    status, proj = c.json("GET", "/project")
    assert status == 200 and proj["fake"] and [p["id"] for p in proj["pages"]] == ["0001"]
    page = proj["pages"][0]
    assert page["state"] == "read" and page["stale_staves"] == [] and page["right"] == []
    assert "notehead.black" in proj["classes"] and not any("_" in k for k in proj["classes"])
    assert proj["undo"] is None and proj["redo"] is None and proj["score_flags"] is None

    status, headers, data = c.call("GET", "/pages/0001/image")
    assert status == 200 and headers["Content-Type"] == "image/png" and data.startswith(PNG)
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

    res = c.finish(c.json("POST", "/pages/0001/right", {"cell": "c2"}))
    assert res["right"] == ["c2"]
    res = c.finish(c.json("POST", "/pages/0001/accept", {}))
    assert res["state"] == "accepted"
    status, proj = c.json("GET", "/project")
    assert proj["pages"][0]["state"] == "accepted" and proj["pages"][0]["right"] == ["c2"]
    assert proj["edits"] == 6 and proj["undo"] == "e6"

    status, obj = c.json("GET", "/musicxml")
    assert status == 501 and "assembly" in obj["error"]
    status, hist = c.json("GET", "/history")
    assert [e["call"] for e in hist["edits"]][-1] == "POST /pages/0001/accept"
    status, obj = c.json("POST", "/undo", {"edit": "e6"})
    assert status == 200 and obj["undone"] == "e6"
    status, obj = c.json("POST", "/redo", {})
    assert status == 200 and obj["redone"] == "e6"
    status, obj = c.json("POST", "/pages", raw=b"\x89PNG....")
    assert status == 501
    status, obj = c.json("GET", "/jobs/j99")
    assert status == 404
    status, obj = c.json("GET", "/pages/0002/layout")
    assert status == 404 and obj["error"]


def test_every_body_is_read_on_a_kept_alive_connection(served):
    c, _ = served()
    conn = http.client.HTTPConnection("127.0.0.1", c.port)
    for method, path, body in [
        ("POST", "/pages/0001/accept", b"{}"),
        ("GET", "/project", None),
        ("POST", "/nowhere", b'{"x": 1}'),
        ("GET", "/project", None),
        ("POST", "/undo", b"{}"),
        ("GET", "/project", None),
    ]:
        conn.request(method, path, body=body, headers={"Content-Type": "application/json"})
        r = conn.getresponse()
        data = r.read()
        if path == "/project":
            assert r.status == 200 and json.loads(data)["title"]
    conn.close()


def test_undo_and_redo_restore_files_byte_for_byte_at_every_step(served, kit):
    c, root = served()
    states = [kit.tree(root)]
    _, sym = c.json("GET", "/pages/0001/symbols")
    sym["marks"] = sym["marks"][1:]  # delete a mark
    c.finish(c.json("PUT", "/pages/0001/symbols", sym))
    states.append(kit.tree(root))
    _, ev = c.json("GET", "/pages/0001/events")
    ev["cells"][1]["events"] = ev["cells"][1]["events"][:-1]
    c.finish(c.json("PUT", "/pages/0001/events", ev))
    states.append(kit.tree(root))
    _, lay = c.json("GET", "/pages/0001/layout")
    for line in lay["systems"][0]["staves"][0]["lines"]:
        for p in line:
            p[1] = round(p[1] + 1.0, 2)  # a staff moved: refit, read again
    c.finish(c.json("PUT", "/pages/0001/layout", lay))
    states.append(kit.tree(root))
    c.finish(c.json("POST", "/pages/0001/accept"))
    states.append(kit.tree(root))
    assert len({json.dumps({k: v.hex() for k, v in s.items()}) for s in states}) == 5
    for k in range(4, 0, -1):
        assert c.json("POST", "/undo")[0] == 200
        assert kit.tree(root) == states[k - 1], f"undo to step {k - 1}"
    assert c.json("POST", "/undo")[0] == 409
    for k in range(1, 5):
        assert c.json("POST", "/redo")[0] == 200
        assert kit.tree(root) == states[k], f"redo to step {k}"
    assert c.json("POST", "/redo")[0] == 409
    # a new edit after undo drops the redo
    c.json("POST", "/undo")
    c.finish(c.json("POST", "/pages/0001/right", {"cell": "c1"}))
    assert c.json("POST", "/redo")[0] == 409
    assert c.json("GET", "/project")[1]["redo"] is None


def test_a_retried_undo_names_its_edit(served):
    c, _ = served()
    c.finish(c.json("POST", "/pages/0001/accept"))
    c.finish(c.json("POST", "/pages/0001/right", {"cell": "c1"}))
    assert c.json("POST", "/undo", {"edit": "e2"})[0] == 200
    status, obj = c.json("POST", "/undo", {"edit": "e2"})  # the retry
    assert status == 409 and "e1" in obj["error"]
    assert c.json("GET", "/project")[1]["pages"][0]["state"] == "accepted"


def test_reread_keeps_marks_the_person_changed_added_moved_or_deleted(served, without_downstream):
    c, _ = served()
    _, sym = c.json("GET", "/pages/0001/symbols")
    st1 = [m for m in sym["marks"] if m["staff"] == "st1"]
    mine = next(m for m in st1 if m["cls"] == "notehead.black")
    mine["cls"] = "notehead.half"
    added = {
        **copy.deepcopy(mine),
        "id": None,
        "cls": "accidental.natural",
        "box": [mine["box"][0] - 30, mine["box"][1] - 10, mine["box"][0] - 20, mine["box"][3] + 10],
        "position": None,
    }
    sym["marks"].append(added)
    gone = next(m for m in st1 if m["cls"] == "artic.staccato")
    sym["marks"].remove(gone)
    moved = next(m for m in st1 if m["cls"] == "rest.quarter")
    moved["box"] = [v + (40 if k % 2 == 0 else 0) for k, v in enumerate(moved["box"])]
    c.finish(c.json("PUT", "/pages/0001/symbols", sym))
    _, mid = c.json("GET", "/pages/0001/symbols")
    people = [m for m in mid["marks"] if m["by"] == "person"]
    assert len(people) == 3
    others = [m for m in mid["marks"] if m["staff"] != "st1"]

    res = c.finish(c.json("POST", "/pages/0001/reread", {"staves": ["st1"]}))
    _, after = c.json("GET", "/pages/0001/symbols")
    for p in people:
        assert p in after["marks"]
    assert [m for m in after["marks"] if m["staff"] != "st1"] == others
    same = [m for m in after["marks"] if m["box"] == mine["box"]]
    assert len(same) == 1 and same[0]["cls"] == "notehead.half"
    assert not any(m["cls"] == "artic.staccato" and m["box"] == gone["box"] for m in after["marks"])
    rests = [m for m in after["marks"] if m["cls"] == "rest.quarter" and m["staff"] == "st1"]
    assert len(rests) == 1 and rests[0]["by"] == "person"  # the moved rest only
    new_model = [m for m in after["marks"] if m["staff"] == "st1" and m["by"] == "model"]
    assert new_model and not {m["id"] for m in new_model} & {m["id"] for m in mid["marks"]}
    assert any(ch["op"] == "add" for ch in res["changes"])

    # a JSON string is not a yes
    status, obj = c.json(
        "POST", "/pages/0001/reread", {"staves": ["st1"], "replace_person_marks": "false"}
    )
    assert status == 400 and "boolean" in obj["error"]
    # asked for, the re-read replaces the person's marks and brings deleted ones back
    c.finish(
        c.json("POST", "/pages/0001/reread", {"staves": ["st1"], "replace_person_marks": True})
    )
    _, last = c.json("GET", "/pages/0001/symbols")
    assert not [m for m in last["marks"] if m["staff"] == "st1" and m["by"] == "person"]
    assert any(m["cls"] == "artic.staccato" and m["staff"] == "st1" for m in last["marks"])


def test_moved_barline_changes_cells_but_runs_no_model(served, kit):
    c, root = served(kit.NoModels())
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
        assert idx.cells[m["cell"]]["left"] == bar["id"]
    assert {m["id"] for m in new_sym["marks"]} == {m["id"] for m in sym["marks"]}
    assert formats.validate_page_set(root / "pages" / "0001") == []


def test_layout_edit_can_put_off_the_reread(served, kit):
    c, _ = served(kit.NoModels())
    _, lay = c.json("GET", "/pages/0001/layout")
    for line in lay["systems"][0]["staves"][1]["lines"]:
        for p in line:
            p[1] = round(p[1] + 1.0, 2)
    status, res = c.json("PUT", "/pages/0001/layout?reread=false", lay)
    assert status == 200 and res["reread"] == [] and res["stale_staves"] == ["st2"]
    assert c.json("GET", "/project")[1]["pages"][0]["stale_staves"] == ["st2"]
    assert c.json("PUT", "/pages/0001/layout?reread=maybe", lay)[0] == 400


def test_reread_clears_stale_staves(served):
    c, _ = served()
    _, lay = c.json("GET", "/pages/0001/layout")
    for line in lay["systems"][0]["staves"][1]["lines"]:
        for p in line:
            p[1] = round(p[1] + 1.0, 2)
    c.json("PUT", "/pages/0001/layout?reread=false", lay)
    c.finish(c.json("POST", "/pages/0001/reread", {"staves": ["st2"]}))
    assert c.json("GET", "/project")[1]["pages"][0]["stale_staves"] == []


def test_text_block_deleted_with_its_transcription(served, kit):
    c, root = served(kit.NoModels())
    _, lay = c.json("GET", "/pages/0001/layout")
    gone = lay["text_blocks"].pop(1)["id"]
    res = c.finish(c.json("PUT", "/pages/0001/layout", lay))
    assert "text.json" in res["files"]
    _, text = c.json("GET", "/pages/0001/text")
    assert gone not in {b["block"] for b in text["blocks"]}
    assert formats.validate_page_set(root / "pages" / "0001") == []


def test_unchanged_input_changes_nothing(served, kit, without_downstream):
    c, root = served()
    before = kit.tree(root)
    _, sym = c.json("GET", "/pages/0001/symbols")
    res = c.finish(c.json("PUT", "/pages/0001/symbols", sym))
    assert res["edit"] is None
    _, ev = c.json("GET", "/pages/0001/events")
    assert c.finish(c.json("PUT", "/pages/0001/events", ev))["edit"] is None
    _, lay = c.json("GET", "/pages/0001/layout")
    assert c.finish(c.json("PUT", "/pages/0001/layout", lay))["edit"] is None
    assert kit.tree(root) == before
    assert c.json("GET", "/project")[1]["pages"][0]["stale"] == ["flags"]


def test_malformed_input_gives_an_error_and_changes_nothing(served, kit):
    c, root = served()
    before = kit.tree(root, skip=())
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
    assert c.json("POST", "/pages/0001/right", {"cell": "nope"})[0] == 400
    assert c.json("POST", "/pages/0001/right", {"cell": "c1", "right": "yes"})[0] == 400
    assert c.json("GET", "/nowhere")[0] == 404
    assert kit.tree(root, skip=()) == before


def test_downstream_stages_are_called_through_the_adapter(served, monkeypatch, kit):
    """With assembly and score code present (stubs here), edits assemble the page again,
    flags are stored, and MusicXML is made from the current state."""
    import scorista.export
    import scorista.stitch

    c, root = served(kit.NoModels())
    _, events = c.json("GET", "/pages/0001/events")
    stub = kit.StubDownstream(monkeypatch, events)
    monkeypatch.setattr(
        scorista.stitch, "build_score", lambda pages: {"pages": len(pages)}, raising=False
    )
    monkeypatch.setattr(
        scorista.export, "musicxml", lambda score: "<score-partwise/>", raising=False
    )

    _, sym = c.json("GET", "/pages/0001/symbols")
    sym["marks"][2]["score"] = 0.5  # any change
    sym["marks"][2]["by"] = "person"
    sym["marks"][2]["score"] = None
    res = c.finish(c.json("PUT", "/pages/0001/symbols", sym))
    assert res["assembled"] is True and stub.calls == ["assemble", "flags"]
    status, fl = c.json("GET", "/pages/0001/flags")
    assert status == 200 and fl["flags"][0]["kind"] == "stub"
    _, proj = c.json("GET", "/project")
    assert proj["pages"][0]["flags"] == 1 and proj["pages"][0]["stale"] == []
    flagged = c.json("GET", "/pages/0001/flags")[1]["flags"][0]["cell"]
    c.finish(c.json("POST", "/pages/0001/right", {"cell": flagged}))
    page = c.json("GET", "/project")[1]["pages"][0]
    assert page["flags"] == 1 and page["flags_open"] == 0
    c.json("POST", "/undo")
    status, headers, xml = c.call("GET", "/musicxml")
    assert status == 200 and xml == b"<score-partwise/>"
    assert "musicxml" in headers["Content-Type"]
    assert json.loads((root / "score.json").read_text()) == {"pages": 1}
    assert c.json("GET", "/project")[1]["score_flags"] == []

    # an event edit refreshes the flags; an undo removes the score of the undone state
    _, ev = c.json("GET", "/pages/0001/events")
    n = sum(len(x["events"]) for x in ev["cells"])
    ev["cells"][0]["events"] = ev["cells"][0]["events"][1:]
    c.finish(c.json("PUT", "/pages/0001/events", ev))
    assert c.json("GET", "/pages/0001/flags")[1]["flags"][0]["text"] == f"{n - 1} events"
    assert not (root / "score.json").exists()
    c.call("GET", "/musicxml")
    c.json("POST", "/undo")
    assert not (root / "score.json").exists()


def test_deleted_event_stays_deleted_after_an_edit_elsewhere(served, monkeypatch, kit):
    c, _ = served(kit.NoModels())
    _, events = c.json("GET", "/pages/0001/events")
    kit.StubDownstream(monkeypatch, copy.deepcopy(events))  # assembly would bring it back
    first = events["cells"][0]
    gone = first["events"][-1]["id"]
    first["events"] = first["events"][:-1]
    c.finish(c.json("PUT", "/pages/0001/events", events))
    _, sym = c.json("GET", "/pages/0001/symbols")
    other = next(m for m in sym["marks"] if m["cell"] not in (None, first["cell"]))
    other["by"], other["score"] = "person", None
    res = c.finish(c.json("PUT", "/pages/0001/symbols", sym))
    assert res["assembled"] is True
    _, after = c.json("GET", "/pages/0001/events")
    ids = {e["id"] for x in after["cells"] for e in x["events"]}
    assert gone not in ids


def test_reread_cannot_overwrite_an_edit_made_while_it_runs(served):
    gate, started = threading.Event(), threading.Event()

    class SlowModels(FakeModels):
        def read(self, gray, staves):
            started.set()
            gate.wait(10)
            return super().read(gray, staves)

    c, _ = served(SlowModels())
    _, sym = c.json("GET", "/pages/0001/symbols")
    status, obj = c.json("POST", "/pages/0001/reread", {"staves": ["st1"]})
    assert status == 202
    started.wait(10)
    mark = next(m for m in sym["marks"] if m["staff"] == "st3" and m["cls"] == "notehead.black")
    mark["cls"] = "notehead.half"
    status, busy = c.json("PUT", "/pages/0001/symbols", sym)
    assert status == 409 and busy["job"]["id"] == obj["job"]["id"]
    assert c.json("POST", "/pages/0001/reread", {})[0] == 409
    assert c.json("POST", "/undo", {})[0] in (409,)  # nothing to undo yet, or busy
    gate.set()
    c.service.jobs.wait(obj["job"]["id"])
    assert c.finish(c.json("PUT", "/pages/0001/symbols", sym))["edit"]
    _, after = c.json("GET", "/pages/0001/symbols")
    assert any(m["id"] == mark["id"] and m["cls"] == "notehead.half" for m in after["marks"])


def test_requests_from_web_pages_are_refused(served, kit):
    c, root = served(origins=["http://localhost:5173", "http://127.0.0.1:*"])
    before = kit.tree(root, skip=())
    evil = {"Origin": "https://evil.example"}
    assert c.json("POST", "/pages/0001/accept", {}, headers=evil)[0] == 403
    assert c.json("POST", "/pages/0001/accept", {}, headers={"Origin": "null"})[0] == 403
    assert c.json("GET", "/project", headers={"Host": "attacker.example:80"})[0] == 403
    assert c.json("GET", "/project", headers={"Host": "127.0.0.1:18766"})[0] == 200  # a tunnel
    assert c.json("GET", "/musicxml", headers={"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert kit.tree(root, skip=()) == before
    status, headers, _ = c.call("GET", "/project", headers={"Origin": "http://localhost:5173"})
    assert status == 200 and headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    assert c.call("GET", "/project")[0] == 200  # the app's main process sends no Origin
    dev = {"Origin": "http://127.0.0.1:41234", "Sec-Fetch-Site": "same-site"}
    assert c.call("GET", "/project", headers=dev)[0] == 200
    assert c.call("GET", "/project", headers={"Origin": "http://127.0.0.1.evil:1"})[0] == 403


def test_musicxml_through_the_real_stages(served):
    """Assembly, checks, stitcher and writer of the other tasks, through the adapter."""
    c, root = served()
    _, sym = c.json("GET", "/pages/0001/symbols")
    sym["marks"][3]["by"], sym["marks"][3]["score"] = "person", None
    res = c.finish(c.json("PUT", "/pages/0001/symbols", sym))
    assert res["assembled"] is True, res["note"]
    status, headers, xml = c.call("GET", "/musicxml")
    assert status == 200 and b"<score-partwise" in xml
    flags = c.json("GET", "/project")[1]["score_flags"]
    assert isinstance(flags, list) and (root / "score.json").exists()


def test_moved_instrument_box_discards_previous_model_name(served, kit):
    from scorista.stitch.instruments import LABEL_MODEL

    c, root = served(kit.NoModels())
    folder = root / "pages" / "0001"
    lay = c.json("GET", "/pages/0001/layout")[1]
    name = next(t for t in lay["text_blocks"] if t["role"] == "instrument_name")
    text = formats.load(folder / "text.json")
    text["producer"]["name"] = LABEL_MODEL
    read = next(b for b in text["blocks"] if b["block"] == name["id"])
    text["blocks"] = [read]
    formats.dump(text, folder / "text.json")
    name["box"][0] += 1
    c.finish(c.json("PUT", "/pages/0001/layout", lay))
    assert c.json("GET", "/pages/0001/text")[1]["blocks"] == []


def test_export_names_an_older_project_without_a_text_stage(served, kit):
    from xml.etree import ElementTree as ET

    class LabelReader:
        def read(self, crop):
            return "Flûte", 0.999

    models = kit.NoModels()
    models.label_reader = LabelReader()
    c, root = served(models)
    (root / "pages" / "0001" / "text.json").unlink()
    status, _, xml = c.call("GET", "/musicxml")
    assert status == 200
    assert "Flûte" in [n.text for n in ET.fromstring(xml).findall(".//part-name")]


@pytest.mark.parametrize("with_reader", [False, True])
@pytest.mark.parametrize("saved_version", ["614ffc2d6d39", "614ffc2d6d39.2"])
def test_export_rechecks_old_model_names_and_keeps_corrections(
    served, kit, with_reader, saved_version
):
    from xml.etree import ElementTree as ET

    from scorista.stitch.instruments import LABEL_MODEL

    class Reader:
        def read(self, crop):
            return "Viola", 0.999

    models = kit.NoModels()
    if with_reader:
        models.label_reader = Reader()
    c, root = served(models)
    folder = root / "pages" / "0001"
    text = formats.load(folder / "text.json")
    text["producer"].update(name=LABEL_MODEL, version=saved_version)
    text["blocks"] = [b for b in text["blocks"] if b["role"] == "instrument_name"]
    for b in text["blocks"]:
        b.update(string="Violon", by="model", score=0.9999)
    text["blocks"][0].update(string="Bassoon", by="person", score=None)
    formats.dump(text, folder / "text.json")
    status, _, xml = c.call("GET", "/musicxml")
    assert status == 200
    parts = [n.text for n in ET.fromstring(xml).findall(".//part-name")]
    assert "Bassoon" in parts
    assert ("Violon" in parts) == (saved_version == "614ffc2d6d39.2" and not with_reader)
    assert ("Viola" in parts) == with_reader
