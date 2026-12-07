"""The editor's HTTP contract on the trio fixture, including byte-exact history."""

import json
from copy import deepcopy
from fractions import Fraction

import pytest
from test_editor_support import editor_packages  # noqa: F401

from scorista import formats
from scorista.edits.operations import OPS
from scorista.edits.replay import Assemblies, Reading
from scorista.formats.validate import _check_obj
from scorista.pipeline import edit

pytestmark = pytest.mark.usefixtures("editor_packages")

PID = "0001"
CELL = {"page": PID, "cell": "c1"}
STAFF = {"page": PID, "staff": "st1"}


def _get(client, route):
    status, obj = client.json("GET", route)
    assert status == 200, obj
    return obj


def _save(client, revision, ops, request=None):
    body = dict(
        request=request or f"r{revision}", base_revision=revision, label="Correction", ops=ops
    )
    status, result = client.json("POST", "/editor/commands", body)
    assert status == 200, result
    return result


def _xml(client):
    status, _, xml = client.call("GET", "/musicxml")
    assert status == 200, xml
    return xml


def _step(client, action, revision):
    status, obj = client.json(
        "POST", "/editor/" + action, dict(request=f"{action}-{revision}", base_revision=revision)
    )
    assert status == 200, obj
    return obj


def _examples(s):
    view = s.snapshot()
    reading = view.reading(PID)
    key, (_, event, _) = next(
        (k, f) for k, f in reading.keys.items() if k.startswith("h:") and f[0] == "c1"
    )
    mid = key[2:]
    head = reading.marks[mid]
    cell = {"page": PID, "cell": "c1"}
    staff = {"page": PID, "staff": "st1"}

    def m(op, **args):
        return dict(op=op, page=PID, **args)

    def t(op, **args):
        return m(op, target=key, **args)

    n = dict(id="u00000002", position=15, accidental=None)
    b = view.effective[PID]["layout"]["systems"][0]["barlines"][1]
    return [
        t("note.position", value=head["position"] + 2),
        t("note.accidental", value="sharp"),
        t("note.add", value=n),
        t("note.delete"),
        t("note.tie", value=True),
        t("event.duration", value={"type": "whole", "dots": 1}),
        t("event.articulation", value={"name": "accent", "on": True}),
        t("event.rest"),
        t("event.delete"),
        m(
            "event.insert",
            value=dict(
                id="u00000001",
                cell="c1",
                voice=event["voice"],
                before=key,
                kind="note",
                type="quarter",
                dots=1,
                notes=[n],
            ),
        ),
        m(
            "mark.add",
            value=dict(id="u00000003", staff=head["staff"], cls="artic.staccato", box=head["box"]),
        ),
        m("mark.class", target=mid, value="notehead.half"),
        m("mark.move", target=mid, value={"box": [x + 2 for x in head["box"]]}),
        m("mark.delete", target=mid),
        m(
            "barline.move",
            target=b["id"],
            value={
                "crossings": [
                    dict(staff=c["staff"], x=round(c["x"] + 2, 2)) for c in b["crossings"]
                ]
            },
        ),
        dict(
            op="score.change",
            target=cell,
            value=dict(kind="key", value={"fifths": -1}, through="next"),
        ),
        dict(op="part.name", target=staff, value="First violin"),
        dict(op="structure.assign", value={"staves": [dict(page=PID, staff="st4", part_of=staff)]}),
        dict(op="review.set", target=cell, value={"layer": "notes", "checked": True}),
    ]


def _replayed(s):
    view = s.snapshot()
    ops = [
        (t["id"], i, o)
        for t in view.log["transactions"]
        for i, o in enumerate(t["ops"])
        if o.get("page") == PID
    ]
    fresh = Reading(view.base[PID], ops, Assemblies(), lambda: s.pixels(PID)[1])
    for name in ("layout", "events", "symbols", "flags"):
        assert fresh.files[name] == s.stage(PID, name)
        if name != "flags":
            assert _check_obj(fresh.files[name], name + ".json") == []


@pytest.mark.parametrize("kind", sorted(OPS))
def test_apply_undo_redo_and_replay(kind, served):
    c, root = served()
    s = c.service
    before = _xml(c)
    ops = {op["op"]: op for op in _examples(s)}
    assert set(ops) == set(OPS)
    raw = {f.name: f.read_bytes() for f in (root / "pages" / PID).glob("*.json")}
    res = _save(c, 0, [ops[kind]])
    assert res["transaction"] == "t1"
    assert res["pages"] == [PID]
    after = _xml(c)
    assert b"scorista-review" in after
    _replayed(s)
    _step(c, "undo", 1)
    assert _xml(c) == before
    assert not (root / "pages" / PID / "edited").exists()
    _step(c, "redo", 2)
    assert _xml(c) == after
    _replayed(s)
    assert raw == {f.name: f.read_bytes() for f in (root / "pages" / PID).glob("*.json")}


def test_reading_old_project_is_read_only_until_first_save(served, kit):
    c, root = served()
    before = kit.tree(root, skip=())
    doc = _get(c, "/editor/document")
    assert doc["progress"] == {"checked": 0, "total": 18}
    assert doc["revision"] == 0 and doc["undo"] is doc["redo"] is None
    assert before == kit.tree(root, skip=())
    pages = c.service.effective_pages()
    assert _xml(c) == edit.rescore([p[1:] for p in pages])[1].encode()
    op = _examples(c.service)[0]
    _save(c, 0, [op])
    for route in ("layout", "events", "symbols", "reread", "right", "accept"):
        method = "PUT" if route in ("layout", "events", "symbols") else "POST"
        assert c.json(method, f"/pages/{PID}/{route}", {})[0] == 409
    for route in ("undo", "redo"):
        assert c.json("POST", f"/{route}")[0] == 409


def test_receipts_conflicts_and_invalid_batch(served, kit):
    c, root = served()
    op = _examples(c.service)[0]
    before = kit.tree(root, skip=())
    body = dict(request="repeat", base_revision=0, label="Move", ops=[op])
    assert c.json("POST", "/editor/commands", {**body, "ops": [op, {"op": "invalid"}]})[0] == 400
    assert before == kit.tree(root, skip=())
    status, first = c.json("POST", "/editor/commands", body)
    assert status == 200 and first["revision"] == 1
    assert c.json("POST", "/editor/commands", body) == (200, first)
    for conflict in ({**body, "label": "Other"}, {**body, "request": "stale"}):
        status, result = c.json("POST", "/editor/commands", conflict)
        assert status == 409 and result["revision"] == 1
    noop = _save(c, 1, [op])
    assert noop["transaction"] is None and noop["revision"] == 2


def test_checks_and_dormant_head(served):
    c, _ = served()
    ops = {o["op"]: o for o in _examples(c.service)}
    checked = ops["review.set"]
    _save(c, 0, [checked, {**checked, "target": {"page": PID, "cell": "c2"}}])
    change = ops["note.position"]
    changed = _save(c, 1, [change])
    assert changed["reopened"] == [CELL]
    cells = {c["cell"]: c for c in _get(c, "/editor/document")["cells"]}
    assert cells["c1"]["expired"] and not cells["c1"]["checked"]
    assert cells["c2"]["checked"] and not cells["c2"]["expired"]
    _save(c, 2, [ops["mark.add"]])
    actual = _get(c, "/editor/bar?part=P1&bar=0&context=0")
    notes = [n for v in actual["voices"] for e in v["events"] for n in e["notes"]]
    assert next(n for n in notes if n["key"] == change["target"])["position"] == change["value"]
    _save(c, 3, [ops["mark.delete"]])
    actual = _get(c, "/editor/bar?part=P1&bar=0&context=0")
    assert [(u["transaction"], u["op"]) for u in actual["unresolved"]] == [("t2", 0)]


def test_duration_insert_and_delete_shift_one_voice(served):
    c, _ = served()
    ops = {o["op"]: o for o in _examples(c.service)}
    insert = deepcopy(ops["event.insert"])
    insert["value"].update(voice=2, before=None)
    _save(c, 0, [insert])

    def voices():
        cell = c.service.stage(PID, "events")["cells"][0]
        return [[e for e in cell["events"] if e["voice"] == v] for v in (1, 2)]

    before, second = voices()
    _save(c, 1, [ops["event.duration"]])
    longer, other = voices()
    assert second == other and len(longer) == len(before)
    delta = Fraction(longer[0]["duration"]) - Fraction(before[0]["duration"])
    assert delta > 0
    assert all(
        Fraction(a["onset"]) - Fraction(b["onset"]) == delta
        for a, b in zip(longer[1:], before[1:], strict=True)
    )
    insert = deepcopy(ops["event.insert"])
    insert["value"].update(id="u00000003", kind="rest", notes=[])
    _save(c, 2, [insert])
    with_rest, other = voices()
    assert other == second and len(with_rest) == len(longer) + 1
    assert Fraction(with_rest[1]["onset"]) == Fraction(with_rest[0]["duration"])
    _save(c, 3, [dict(op="event.delete", page=PID, target="u:u00000003")])
    assert voices() == [longer, second]


def test_assignment_settings_cursor_and_structure_routes(served):
    c, root = served()
    op = next(o for o in _examples(c.service) if o["op"] == "structure.assign")
    baseline = _xml(c)
    _save(c, 0, [op])
    answered = _xml(c)
    ask = c.service.snapshot().overrides
    assert ask["staff_map"] == [dict(page=0, staff="st4", part_of=dict(page=0, staff="st1"))]
    for base, setting in enumerate(("auto", "ask"), 1):
        assert c.json(
            "PUT",
            "/editor/settings",
            dict(settings={"instrument_rows": setting}, base_revision=base),
        ) == (200, {"revision": base + 1})
        assert c.service.snapshot().overrides == (ask if setting == "ask" else {})
        assert _xml(c) == (answered if setting == "ask" else baseline)
    cursor = dict(part="P1", bar=0, order="system")
    assert c.json("PUT", "/editor/cursor", cursor) == (200, {})
    doc = _get(c, "/editor/document")
    assert doc["cursor"] == cursor and doc["revision"] == 3
    stored = json.loads((root / "corrections.json").read_text())
    assert stored["cursor"] == {"part_anchor": STAFF, "cell": CELL, "order": "system"}
    assert _get(c, "/editor/structure")["settings"] == {"instrument_rows": "ask"}
    block = next(
        b["id"]
        for b in c.service.stage(PID, "layout")["text_blocks"]
        if b["role"] == "instrument_name"
    )
    assert c.json("POST", "/editor/structure/match", {"page": PID, "block": block})[0] == 200
    assert _get(c, "/editor/export-summary")["total"] == 18
    assert "notes" in _get(c, "/editor/play?part=all&first=0&last=1")


def test_crash_republishes_entire_revision(served, monkeypatch):
    from scorista.service.app import Service
    from scorista.service.project import Project, write_atomic

    c, root = served()
    op = _examples(c.service)[0]
    body = dict(request="crash", base_revision=0, label="Move", ops=[op])

    def stop(project, journal):
        writes = formats.load(journal / "manifest.json")["writes"]
        assert {name for name, _ in writes} >= {
            "corrections.json",
            f"pages/{PID}/edited/events.json",
        }
        rel, name = writes[0]
        write_atomic(project.path(rel), (journal / name).read_bytes())
        raise KeyboardInterrupt

    with monkeypatch.context() as mp:
        mp.setattr(Project, "_apply", stop)
        with pytest.raises(KeyboardInterrupt):
            c.service.editor_write("commands", body)
    c.service.project.close()
    recovered = Service(Project(root), None, fake=True)
    assert recovered.editor_write("commands", body)["transaction"] == "t1"
    assert len(recovered.project.corrections()["transactions"]) == 1
    _replayed(recovered)
    assert not (root / ".journal").exists()
    recovered.project.close()


def test_long_stitch_shares_one_score_and_leaves_stage_reads_free(served, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from scorista.edits import score as engine

    c, _ = served()
    build = engine.build
    started, release = Event(), Event()
    calls = []

    def delayed(pages, overrides):
        calls.append(1)
        started.set()
        assert release.wait(5)
        return build(pages, overrides)

    monkeypatch.setattr(engine, "build", delayed)
    with ThreadPoolExecutor(max_workers=3) as pool:
        read = pool.submit(_get, c, "/editor/document")
        assert started.wait(5)
        refresh = pool.submit(_get, c, "/editor/bar?part=P1&bar=0&context=0")
        try:
            assert pool.submit(_get, c, "/pages/0001/events").result(timeout=3)["cells"]
        finally:
            release.set()
        assert read.result()["revision"] == refresh.result()["revision"] == 0
    assert _get(c, "/editor/export-summary")["revision"] == 0
    assert _get(c, "/editor/play?part=P1&first=0&last=0")["notes"] is not None
    assert calls == [1]


def test_note_changes_after_mark_edit_reuse_assembly(served, monkeypatch):
    from scorista.pipeline import downstream

    c, _ = served()
    ops = {o["op"]: o for o in _examples(c.service)}
    _save(c, 0, [ops["mark.add"]])

    def repeated(*args):
        pytest.fail("A pitch edit re-read the ink")

    with monkeypatch.context() as patch:
        patch.setattr(downstream, "assemble_page", repeated)
        patch.setattr(downstream, "flags", repeated)
        _save(c, 1, [ops["note.position"]])
    _replayed(c.service)


def test_pitch_edit_leaves_every_other_trio_measure_intact(served):
    from xml.etree import ElementTree

    c, _ = served()

    def measures():
        return {
            (p.get("id"), m.get("number")): ElementTree.tostring(m)
            for p in ElementTree.fromstring(_xml(c)).findall("part")
            for m in p.findall("measure")
        }

    before = measures()
    _save(c, 0, [_examples(c.service)[0]])
    after = measures()
    assert [pair for pair in before if before[pair] != after[pair]] == [("P1", "1")]


def test_opening_old_project_preserves_contents_and_mtimes(served):
    from scorista.service.app import Service
    from scorista.service.project import Project

    c, root = served()
    c.service.project.close()

    def files():
        return {
            p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes())
            for p in root.rglob("*")
            if p.is_file()
        }

    before = files()
    project = Project(root)
    try:
        assert len(Service(project, None).editor_document()["cells"]) == 18
        assert files() == before
    finally:
        project.close()


def test_concurrent_commands_have_one_published_result(served):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    c, _ = served()
    op = _examples(c.service)[0]
    both = Barrier(2)

    def submit(request):
        both.wait(timeout=5)
        return c.json(
            "POST",
            "/editor/commands",
            dict(request=request, base_revision=0, label="Move", ops=[op]),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, ["left", "right"]))
    assert sorted(status for status, _ in results) == [200, 409]
    assert all(result["revision"] == 1 for _, result in results)
    assert len(c.service.project.corrections()["transactions"]) == 1


@pytest.mark.parametrize(
    "kind,value",
    [
        ("clef", {"sign": "F", "line": 4, "octave": 0}),
        ("key", {"fifths": -2}),
        ("time", {"beats": 6, "beat_type": 8}),
    ],
)
def test_carried_signs_resolve_relative_to_page_order(served, kind, value):
    c, _ = served()
    op = dict(op="score.change", target=CELL, value=dict(kind=kind, value=value, through="end"))
    _save(c, 0, [op])
    assert c.service.snapshot().overrides == {"changes": [dict(page=0, cell="c1", **op["value"])]}
    assert [
        c["bar"] for c in _get(c, "/editor/document")["cells"] if c["part"] == "P1" and c["edited"]
    ] == list(range(6))


def test_unresolved_insert_and_empty_undo_do_not_create_stages(served):
    c, root = served()
    assert c.json("POST", "/editor/undo", {"request": "empty", "base_revision": 0})[0] == 409
    insert = next(o for o in _examples(c.service) if o["op"] == "event.insert")
    insert["value"]["before"] = "h:missing"
    assert _save(c, 0, [insert])["transaction"] is None
    assert not (root / "pages" / PID / "edited").exists()


def test_mark_coordinates_round_only_when_written(served):
    c, _ = served()
    op = next(o for o in _examples(c.service) if o["op"] == "mark.add")
    op["value"]["box"] = [x + 0.0009 for x in op["value"]["box"]]
    result = _save(c, 0, [op])
    (mid,) = result["created"]
    mark = next(m for m in c.service.stage(PID, "symbols")["marks"] if m["id"] == mid)
    assert mark["box"] == [round(x, 2) for x in op["value"]["box"]]
    assert mark["by"] == "person" and mark["score"] is None


def test_duplicate_user_ids_reject_the_whole_transaction(served, kit):
    c, root = served()
    add = next(o for o in _examples(c.service) if o["op"] == "note.add")
    before = kit.tree(root, skip=())
    body = dict(request="r", base_revision=0, label="Two tones", ops=[add, add])
    assert c.json("POST", "/editor/commands", body)[0] == 400
    assert kit.tree(root, skip=()) == before


def test_mark_outside_page_rejected_before_publication(served, kit):
    c, root = served()
    op = next(o for o in _examples(c.service) if o["op"] == "mark.move")
    op["value"]["box"] = [-11, -11, 0, 0]
    before = kit.tree(root, skip=())
    status, _ = c.json(
        "POST", "/editor/commands", dict(request="r", base_revision=0, label="Move mark", ops=[op])
    )
    assert status == 400
    assert kit.tree(root, skip=()) == before
