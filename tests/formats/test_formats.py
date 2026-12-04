"""The stage file formats against the end-to-end fixture tests/data/fixtures/trio.

* the fixture validates, holds what docs/formats.md promises, and stays small;
* every file round-trips byte for byte through `load` and `dumps`;
* deliberately broken copies each fail with a message that names the problem;
* ids are opaque: relabelled and shuffled marks validate after canonical sorting;
* predictions, edits and a system that hides a staff are representable;
* the fixture builder reproduces the committed files.
"""

import copy
import importlib.util
import json
import random
import shutil
from pathlib import Path

import pytest

from scorista import formats
from scorista.formats import geometry as geo

FIXTURE = Path(__file__).parents[1] / "data" / "fixtures" / "trio"
PAGE = FIXTURE / "pages" / "0001"
NAMES = {
    "page": "page.json",
    "layout": "layout.json",
    "cells": "cells.json",
    "symbols": "symbols.json",
    "text": "text.json",
    "truth": "truth.json",
    "events": "events.json",
}


def read_all(folder=PAGE) -> dict:
    return {k: formats.load(folder / v) for k, v in NAMES.items()}


def write_copy(tmp_path, files, drop=()) -> Path:
    out = tmp_path / "0001"
    shutil.copytree(PAGE, out)
    for k, obj in files.items():
        formats.dump(obj, out / NAMES[k])
    for k in drop:
        (out / NAMES[k]).unlink()
    return out


def mark(files, cls, nth=0):
    return [m for m in files["symbols"]["marks"] if m["cls"] == cls][nth]


# ---- the fixture ------------------------------------------------------------------------------
def test_fixture_validates():
    assert formats.validate_score_set(FIXTURE) == []
    assert formats.validate_page_set(PAGE) == []
    for path in [FIXTURE / "score.json", *PAGE.glob("*.json")]:
        assert formats.validate_file(path) == [], path


def test_fixture_is_small():
    total = sum(p.stat().st_size for p in FIXTURE.rglob("*") if p.is_file())
    assert total < 300_000, total


def test_fixture_contents():
    f = read_all()
    layout, symbols, truth = f["layout"], f["symbols"], f["truth"]
    idx = formats.LayoutIndex(layout)
    assert len(layout["systems"]) >= 2
    assert all(len(s["staves"]) >= 2 for s in layout["systems"])
    # every staff keeps its part across systems
    parts = [[st["part"] for st in s["staves"]] for s in layout["systems"]]
    assert parts[0] == parts[1] == ["P1", "P2", "P3"]

    # a slur and a tie cross the system break: two fragments each, open on the inner sides
    for cls in ("slur", "tie"):
        by_source = {}
        for m in symbols["marks"]:
            if m["cls"] == cls:
                by_source.setdefault(truth["marks"][m["id"]]["source"], []).append(m)
        crossing = [ms for ms in by_source.values() if len(ms) == 2]
        assert crossing, cls
        ms = sorted(crossing[0], key=lambda m: truth["marks"][m["id"]]["fragment"])
        assert [m["open"] for m in ms] == [["right"], ["left"]]
        systems = [idx.staff_system[m["staff"]] for m in ms]
        assert systems[0] != systems[1]

    # an eighth and two sixteenths: two beam strokes, the second one over two events only
    strokes = {}
    for m in symbols["marks"]:
        if m["cls"] == "beam":
            strokes.setdefault(truth["marks"][m["id"]]["source"], []).append(
                truth["marks"][m["id"]]
            )
    partial = [s for s in strokes.values() if len(s) == 2]
    assert partial
    levels = sorted((r["level"], len(r["events"])) for r in partial[0])
    assert levels == [(1, 3), (2, 2)]

    events = [e for c in f["events"]["cells"] for e in c["events"]]
    assert any(len(e["notes"]) > 1 for e in events)  # a chord
    assert any(e["voice"] == 2 for e in events)  # a second voice
    rows = truth["cells"].values()
    assert any(len(r["clefs"]) > 1 for r in rows)  # a clef change inside a bar
    assert any(r["ledger_lines_max"] >= 1 for r in rows)
    roles = {t["role"] for t in layout["text_blocks"]}
    assert {"dynamic", "tempo", "instrument_name", "title", "bar_number"} <= roles
    strings = {b["string"] for b in f["text"]["blocks"]}
    assert {"Allegro", "Violin", "Viola", "Violoncello", "p", "f"} <= strings

    # the courtesy clef after the last barline of system 1 lies in the staff's trailing region
    trailing = [m for m in symbols["marks"] if m["staff"] is not None and m["cell"] is None]
    assert [m["cls"] for m in trailing] == ["clef"]
    last = idx.cell_x_range(idx.staff_cells[trailing[0]["staff"]][-1])[1]
    assert trailing[0]["box"][0] > last

    # Verovio draws barlines staff by staff: three ink intervals per barline of a 3-staff system
    singles = [b for s in layout["systems"] for b in s["barlines"] if b["kind"] == "single"]
    assert all(len(b["ink"]) == 3 and len(b["crossings"]) == 3 for b in singles)

    # every ground-truth notehead agrees with the position computed from pitch and clef
    for m in symbols["marks"]:
        if m["cls"] == "notehead":
            assert m["position"] == truth["marks"][m["id"]]["position_from_pitch"], m["id"]


def test_symbols_hold_only_visible_fields():
    """Decision 1: nothing the score alone knows is in symbols.json."""
    f = read_all()
    keys = set().union(*(m.keys() for m in f["symbols"]["marks"]))
    assert keys == {
        "id",
        "cls",
        "box",
        "geometry",
        "open",
        "staff",
        "cell",
        "position",
        "by",
        "score",
    }
    text = (PAGE / "symbols.json").read_text()
    for source in list(f["truth"]["sources"].values())[:20]:
        assert f'"{source}"' not in text


# ---- round trip -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    "path", sorted([*PAGE.glob("*.json"), FIXTURE / "score.json"]), ids=lambda p: p.name
)
def test_round_trip_is_identity(path):
    text = path.read_text(encoding="utf-8")
    assert formats.dumps(formats.load(path)) == text


# ---- broken copies --------------------------------------------------------------------------
def _set(f, key, value):
    def mutate(files):
        f(files)[key] = value

    return mutate


def _swap_marks(files):
    ms = files["symbols"]["marks"]
    ms[3], ms[4] = ms[4], ms[3]


def _remove_cell(files):
    cells = files["layout"]["cells"]
    del cells[1]


def _cell_of_other_staff(files):
    m = mark(files, "notehead")
    other = next(c for c in files["layout"]["cells"] if c["staff"] != m["staff"])
    m["cell"] = other["id"]


def _neighbour_cell(files):
    m = mark(files, "notehead")
    row = formats.LayoutIndex(files["layout"]).staff_cells[m["staff"]]
    m["cell"] = row[(row.index(m["cell"]) + 1) % len(row)]


def _beam_box(files):
    mark(files, "beam")["box"][3] += 3


def _position(files):
    mark(files, "notehead")["position"] += 1


def _swap_lines(files):
    lines = files["layout"]["systems"][0]["staves"][0]["lines"]
    lines[0], lines[1] = lines[1], lines[0]


def _crossing_other_system(files):
    s0, s1 = files["layout"]["systems"][:2]
    s0["barlines"][1]["crossings"][0]["staff"] = s1["staves"][0]["id"]


def _bar_index(files):
    files["layout"]["cells"][1]["bar"]["index"] += 5


def _title_in_cell(files):
    t = next(t for t in files["layout"]["text_blocks"] if t["role"] == "title")
    t["owner"] = files["layout"]["cells"][0]["id"]


def _drop_truth_row(files):
    files["truth"]["marks"].pop(next(iter(files["truth"]["marks"])))


def _truth_unknown_event(files):
    next(r for r in files["truth"]["marks"].values() if r["events"])["events"] = ["e999"]


def _duration(files):
    files["events"]["cells"][0]["events"][0]["duration"] = "2/8"


def _rest_with_notes(files):
    ev = next(e for c in files["events"]["cells"] for e in c["events"] if e["kind"] == "rest")
    ev["notes"] = [{"id": "n999", "step": "C", "alter": 0, "octave": 4, "tie": False}]


def _id_clash(files):
    files["symbols"]["marks"][0]["id"] = files["layout"]["cells"][0]["id"]


def _model_mark(files):
    mark(files, "notehead")["by"] = "model"


def _open_box(files):
    mark(files, "notehead")["open"] = ["right"]


def _part_twice(files):
    staves = files["layout"]["systems"][0]["staves"]
    staves[1]["part"] = staves[0]["part"]


def _voice_in_symbols(files):
    mark(files, "notehead")["voice"] = 1


def _drop_key(files):
    del mark(files, "notehead")["position"]


def _window_one_cell(files):
    cut = next(c for c in files["cells"]["cuts"] if c["kind"] == "window")
    cut["cells"] = cut["cells"][:1]


def _cut_too_small(files):
    files["cells"]["cuts"][0]["width"] = 10


def _unknown_block(files):
    files["text"]["blocks"][0]["block"] = "t999"


def _ink_invisible(files):
    files["layout"]["systems"][0]["barlines"][1]["kind"] = "invisible"


BROKEN = [
    (
        "version",
        _set(lambda f: f["layout"], "version", 2),
        "layout.json: version 2 is not supported",
    ),
    (
        "format",
        _set(lambda f: f["symbols"], "format", "scorista-symbol"),
        "is not a stage file format",
    ),
    ("page id", _set(lambda f: f["symbols"], "page", "other/0001"), "is not this page's id"),
    ("image size", _set(lambda f: f["page"], "width", 2481), "page.png: image is 2480x"),
    ("unknown key", _voice_in_symbols, "unknown keys ['voice']"),
    ("missing key", _drop_key, "missing keys ['position']"),
    ("mark order", _swap_marks, "marks not in canonical order"),
    (
        "unknown cell",
        _set(lambda f: f["symbols"]["marks"][0], "cell", "c999"),
        "'c999' is not a cell of the layout",
    ),
    ("cell of another staff", _cell_of_other_staff, "not to the mark's staff"),
    ("cell not at anchor", _neighbour_cell, "but the mark names cell"),
    ("box not from geometry", _beam_box, "is not the box of its geometry"),
    ("position", _position, "but the staff lines of"),
    ("open on a box mark", _open_box, "on a mark without geometry"),
    ("id clash across files", _id_clash, "ids used twice in the page folder"),
    ("model mark in ground truth", _model_mark, "by 'model' in a ground-truth file"),
    ("lines unordered", _swap_lines, "lines not ordered top to bottom"),
    (
        "staff space",
        _set(lambda f: f["layout"]["systems"][0]["staves"][0], "staff_space", 30.0),
        "is not the mean line distance",
    ),
    ("part twice", _part_twice, "a part appears on two staves of one system"),
    ("crossing of another system", _crossing_other_system, "crosses a staff that is not in system"),
    ("invisible with ink", _ink_invisible, "kind 'invisible' with 3 ink intervals"),
    ("cells do not tile", _remove_cell, "cells do not tile the staff"),
    ("bar index", _bar_index, "does not follow"),
    ("title owned by a cell", _title_in_cell, "a title block owned by a cell; expected page"),
    ("unknown text block", _unknown_block, "block 't999' is not a text block of the layout"),
    ("truth row missing", _drop_truth_row, "do not match the marks of symbols.json one to one"),
    ("truth event", _truth_unknown_event, "are not events or notes of events.json"),
    ("fraction", _duration, "expected an exact fraction"),
    ("rest with notes", _rest_with_notes, "a rest with 1 notes"),
    ("window cut", _window_one_cell, "a window cut answers for 2 cell(s), not 1"),
    ("cut too small", _cut_too_small, "outside the 10x400 cut"),
]


@pytest.mark.parametrize("name,mutate,expected", BROKEN, ids=[b[0] for b in BROKEN])
def test_broken_copy_fails(tmp_path, name, mutate, expected):
    files = read_all()
    mutate(files)
    problems = formats.validate_page_set(write_copy(tmp_path, files))
    assert any(expected in p for p in problems), problems


# ---- ids and references ---------------------------------------------------------------------
def test_relabelled_and_shuffled_marks():
    f = read_all()
    symbols, truth = formats.relabel_marks(f["symbols"], f["truth"], seed=7)
    assert {m["id"] for m in symbols["marks"]}.isdisjoint(m["id"] for m in f["symbols"]["marks"])
    # the same marks in the same canonical order; truth rows follow their marks
    strip = [{k: v for k, v in m.items() if k != "id"} for m in symbols["marks"]]
    assert strip == [{k: v for k, v in m.items() if k != "id"} for m in f["symbols"]["marks"]]
    for new, old in zip(symbols["marks"], f["symbols"]["marks"], strict=True):
        assert truth["marks"][new["id"]] == f["truth"]["marks"][old["id"]]


def test_relabelled_folder_validates(tmp_path):
    f = read_all()
    f["symbols"], f["truth"] = formats.relabel_marks(f["symbols"], f["truth"], seed=3)
    assert formats.validate_page_set(write_copy(tmp_path, f)) == []


def test_shuffled_marks_fail_until_sorted(tmp_path):
    f = read_all()
    f["symbols"]["marks"].reverse()
    problems = formats.validate_page_set(write_copy(tmp_path / "a", f))
    assert any("not in canonical order" in p for p in problems)
    formats.sort_marks(f["symbols"])
    assert formats.validate_page_set(write_copy(tmp_path / "b", f)) == []


def test_every_reference_resolves():
    f = read_all()
    idx = formats.LayoutIndex(f["layout"])
    for m in f["symbols"]["marks"]:
        assert m["staff"] is None or m["staff"] in idx.staves
        assert m["cell"] is None or idx.cells[m["cell"]]["staff"] == m["staff"]
    events = {e["id"] for c in f["events"]["cells"] for e in c["events"]}
    notes = {n["id"] for c in f["events"]["cells"] for e in c["events"] for n in e["notes"]}
    for row in f["truth"]["marks"].values():
        assert set(row["events"]) <= events | notes
    for cut in f["cells"]["cuts"]:
        to_cut = geo.invert(cut["to_page"])
        for cid in cut["cells"]:
            for p in idx.cell_region(cid):
                u, v = geo.apply(to_cut, p)
                assert -0.5 <= u <= cut["width"] + 0.5 and -0.5 <= v <= cut["height"] + 0.5
                assert geo.apply(cut["to_page"], (u, v)) == pytest.approx(p)


# ---- predictions, edits, hidden staves ------------------------------------------------------
def _as_prediction(files):
    s = files["symbols"]
    s["kind"] = "prediction"
    s["producer"] = {"kind": "model", "name": "reader-test", "version": "0"}
    for m in s["marks"]:
        m["by"], m["score"] = "model", 0.9
    return files


def test_prediction_validates(tmp_path):
    f = _as_prediction(read_all())
    out = write_copy(tmp_path, {"symbols": f["symbols"]}, drop=("truth",))
    assert formats.validate_page_set(out) == []


def test_edited_prediction_must_say_so(tmp_path):
    f = _as_prediction(read_all())
    m = f["symbols"]["marks"][0]
    m["by"], m["score"] = "person", None
    out = write_copy(tmp_path / "a", {"symbols": f["symbols"]}, drop=("truth",))
    assert any("edited_by is empty" in p for p in formats.validate_page_set(out))
    f["symbols"]["edited_by"] = [{"kind": "person", "name": "owner"}]
    out = write_copy(tmp_path / "b", {"symbols": f["symbols"]}, drop=("truth",))
    assert formats.validate_page_set(out) == []


def test_system_that_hides_a_staff(tmp_path):
    """System 2 shows two of the three parts: the cello staff is left out."""
    f = read_all()
    layout = f["layout"]
    system = layout["systems"][1]
    gone = system["staves"].pop()["id"]
    for b in system["barlines"]:
        b["crossings"] = [c for c in b["crossings"] if c["staff"] != gone]
    for g in system["groups"]:
        g["staves"] = [s for s in g["staves"] if s != gone]
    dropped = {c["id"] for c in layout["cells"] if c["staff"] == gone}
    layout["cells"] = [c for c in layout["cells"] if c["staff"] != gone]
    layout["text_blocks"] = [t for t in layout["text_blocks"] if t["owner"] not in dropped | {gone}]
    f["symbols"]["marks"] = [m for m in f["symbols"]["marks"] if m["staff"] != gone]
    out = write_copy(
        tmp_path, {"layout": layout, "symbols": f["symbols"]}, drop=("truth", "events", "text")
    )
    assert formats.validate_page_set(out) == []
    assert [st["part"] for st in formats.load(out / "layout.json")["systems"][1]["staves"]] == [
        "P1",
        "P2",
    ]


def test_through_group_barline(tmp_path):
    """A barline drawn through the bracket group is one ink interval over all its staves."""
    f = read_all()
    b = f["layout"]["systems"][0]["barlines"][1]
    b["ink"] = [[b["ink"][0][0], b["ink"][-1][1]]]
    assert formats.validate_page_set(write_copy(tmp_path, {"layout": f["layout"]})) == []


# ---- the builder ----------------------------------------------------------------------------
def test_builder_reproduces_fixture(tmp_path):
    from scorista.generator import render

    spec = importlib.util.spec_from_file_location(
        "build_fixture", Path(__file__).with_name("build_fixture.py")
    )
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    page = json.loads((PAGE / "page.json").read_text())
    font = render.resvg_fonts().get("serif_family", "resvg default serif")
    if font != page["render"]["text_font"]:
        pytest.skip(f"text font here is {font}, the fixture used {page['render']['text_font']}")
    out = tmp_path / "trio"
    build.build(out)
    names = sorted(p.relative_to(FIXTURE) for p in FIXTURE.rglob("*"))
    assert sorted(p.relative_to(out) for p in out.rglob("*")) == names
    for rel in names:
        if rel.suffix == ".json":
            assert (out / rel).read_text() == (FIXTURE / rel).read_text(), rel


def _leaves(obj, path=()):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _leaves(v, (*path, k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _leaves(v, (*path, i))
    yield path


def test_random_damage_is_reported_not_raised(tmp_path):
    """Values replaced at random never make a validator crash."""
    rng = random.Random(0)
    base = read_all()
    out = write_copy(tmp_path, {})
    for _ in range(200):
        key = rng.choice(list(NAMES))
        obj = copy.deepcopy(base[key])
        path = rng.choice([p for p in _leaves(obj) if p])
        parent = obj
        for step in path[:-1]:
            parent = parent[step]
        parent[path[-1]] = rng.choice([None, -1, 1e9, "x", "c1", [], {}, [0, 0, 0, 0], True])
        formats.dump(obj, out / NAMES[key])
        problems = formats.validate_page_set(out)
        assert not any("validator bug" in p for p in problems), (key, path, problems)
        formats.dump(base[key], out / NAMES[key])
