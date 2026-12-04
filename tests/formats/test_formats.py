"""The stage file formats against the end-to-end fixture tests/data/fixtures/trio.

* the fixture validates, holds what docs/formats.md promises, and stays small;
* every file round-trips byte for byte through `load` and `dumps`;
* deliberately broken copies each fail with a message that names the problem;
* ids are opaque: relabelled and shuffled marks validate after canonical sorting;
* predictions, edits, a hidden staff, a multi-bar rest, a through-group barline and an
  unresolved span are representable;
* truth sources resolve in the committed score file;
* the fixture builder reproduces the committed files.

The reconstruction of events from the public files alone is in test_reconstruct.py.
"""

import copy
import hashlib
import importlib.util
import json
import random
import shutil
from pathlib import Path

import pytest
from lxml import etree

from scorista import formats
from scorista.formats import geometry as geo
from scorista.formats.schema import family

FIXTURE = Path(__file__).parents[1] / "data" / "fixtures" / "trio"
PAGE = FIXTURE / "pages" / "0001"
SCORE_FILE = Path(__file__).parents[1] / "data" / "fixture_trio.mei"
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


def score_copy(tmp_path) -> Path:
    out = tmp_path / "trio"
    shutil.copytree(FIXTURE, out)
    return out


def marks_of(files, fam):
    return [m for m in files["symbols"]["marks"] if family(m["cls"]) == fam or m["cls"] == fam]


def mark(files, fam, nth=0):
    return marks_of(files, fam)[nth]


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
    parts = [[st["part"] for st in s["staves"]] for s in layout["systems"]]
    assert parts[0] == parts[1] == ["P1", "P2", "P3"]

    # slurs and ties are one class; three of them cross the system break, two of them from
    # the violin staff (competing spans), each as two fragments open on the inner sides
    by_source = {}
    for m in marks_of(f, "curve"):
        by_source.setdefault(truth["marks"][m["id"]]["source"], []).append(m)
    crossing = {s: ms for s, ms in by_source.items() if len(ms) == 2}
    assert len(crossing) == 3
    for ms in crossing.values():
        ms.sort(key=lambda m: truth["marks"][m["id"]]["fragment"])
        assert [m["open"] for m in ms] == [["right"], ["left"]]
        assert idx.staff_system[ms[0]["staff"]] != idx.staff_system[ms[1]["staff"]]
    violin = [ms for ms in crossing.values() if idx.staves[ms[0]["staff"]]["part"] == "P1"]
    assert len(violin) == 2

    # an eighth and two sixteenths: two beam strokes, the second one over two events only
    strokes = {}
    for m in marks_of(f, "beam"):
        strokes.setdefault(truth["marks"][m["id"]]["source"], []).append(truth["marks"][m["id"]])
    partial = [s for s in strokes.values() if len(s) == 2]
    assert sorted((r["level"], len(r["events"])) for r in partial[0]) == [(1, 3), (2, 2)]

    # visible glyphs: filled and hollow heads, clef signs, accidentals in and out of the key
    classes = {m["cls"] for m in symbols["marks"]}
    assert {
        "notehead.black",
        "notehead.half",
        "clef.g",
        "clef.c",
        "clef.f",
        "clef.c.change",
        "accidental.sharp",
        "accidental.natural",
        "timesig.3",
        "timesig.4",
        "rest.quarter",
        "artic.staccato",
        "dot",
        "hairpin.cresc",
    } <= classes
    clefs = {(m["cls"], m["position"]) for m in marks_of(f, "clef")}
    assert clefs == {("clef.g", -2), ("clef.c", 0), ("clef.f", 2), ("clef.c.change", 2)}

    events = [e for c in f["events"]["cells"] for e in c["events"]]
    assert any(len(e["notes"]) > 1 for e in events)
    assert any(e["voice"] == 2 for e in events)
    rows = truth["cells"].values()
    assert any(len(r["clefs"]) > 1 for r in rows)
    assert any(r["ledger_lines_max"] >= 1 for r in rows)
    roles = {t["role"] for t in layout["text_blocks"]}
    assert {"dynamic", "tempo", "instrument_name", "title", "bar_number"} <= roles
    strings = {b["string"] for b in f["text"]["blocks"]}
    assert {"Allegro", "Violin", "Viola", "Violoncello", "p", "f"} <= strings

    # the courtesy clef after the last barline of system 1 lies in the staff's trailing region
    trailing = [m for m in symbols["marks"] if m["staff"] is not None and m["cell"] is None]
    assert [m["cls"] for m in trailing] == ["clef.f"]
    last = idx.cell_x_range(idx.staff_cells[trailing[0]["staff"]][-1])[1]
    assert trailing[0]["box"][0] > last

    singles = [b for s in layout["systems"] for b in s["barlines"] if b["kind"] == "single"]
    assert all(len(b["ink"]) == 3 and len(b["crossings"]) == 3 for b in singles)
    for m in marks_of(f, "notehead"):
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
    sources = set(f["truth"]["sources"].values()) | {
        r["source"] for r in f["truth"]["marks"].values() if r["source"]
    }
    assert not [s for s in sources if f'"{s}"' in text]
    # ids are not the sort rank either
    ids = [m["id"] for m in f["symbols"]["marks"]]
    assert ids != sorted(ids)


def test_truth_sources_resolve_in_the_score_file():
    page = formats.load(PAGE / "page.json")
    assert hashlib.sha256(SCORE_FILE.read_bytes()).hexdigest() == page["score"]["sha256"]
    ids = {
        e.get("{http://www.w3.org/XML/1998/namespace}id") for e in etree.parse(SCORE_FILE).iter()
    }
    truth = formats.load(PAGE / "truth.json")
    used = set(truth["sources"].values()) | {
        r["source"] for r in truth["marks"].values() if r["source"]
    }
    assert used and used <= ids, sorted(used - ids)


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
    del files["layout"]["cells"][1]


def _cell_of_other_staff(files):
    m = mark(files, "notehead")
    m["cell"] = next(c for c in files["layout"]["cells"] if c["staff"] != m["staff"])["id"]


def _neighbour_cell(files):
    m = mark(files, "notehead")
    row = formats.LayoutIndex(files["layout"]).staff_cells[m["staff"]]
    m["cell"] = row[(row.index(m["cell"]) + 1) % len(row)]


def _beam_box(files):
    mark(files, "beam")["box"][3] += 3


def _reverse_beam(files):
    seg = mark(files, "beam")["geometry"]["segments"][0]
    seg.reverse()


def _stem_without_geometry(files):
    mark(files, "stem")["geometry"] = None


def _head_without_position(files):
    mark(files, "notehead")["position"] = None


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


def _reorder_keys(files):
    m = mark(files, "notehead")
    files["symbols"]["marks"][files["symbols"]["marks"].index(m)] = dict(reversed(list(m.items())))


def _precision(files):
    mark(files, "notehead")["box"][0] += 0.001


def _window_one_cell(files):
    cut = next(c for c in files["cells"]["cuts"] if c["kind"] == "window")
    cut["cells"] = cut["cells"][:1]


def _cut_too_small(files):
    files["cells"]["cuts"][0]["width"] = 10


def _cut_too_wide(files):
    files["cells"]["cuts"][0]["width"] += 4000


def _cut_absolute_image(files):
    files["cells"]["cuts"][0]["image"] = "/tmp/cut.png"


def _unknown_block(files):
    files["text"]["blocks"][0]["block"] = "t999"


def _ink_invisible(files):
    files["layout"]["systems"][0]["barlines"][1]["kind"] = "invisible"


def _zero_width(files):
    files["layout"]["systems"][0]["barlines"][1]["width"] = 0


def _ink_off_staves(files):
    b = files["layout"]["systems"][0]["barlines"][1]
    b["ink"] = [[1, 2]]


def _string_whitespace(files):
    files["text"]["blocks"][0]["string"] = " " + files["text"]["blocks"][0]["string"]


def _two_editors(files):
    files["symbols"]["edited_by"] = [
        {"kind": "person", "name": "a"},
        {"kind": "person", "name": "a"},
    ]


def _person_edit_model_editor(files):
    mark(files, "notehead")["by"] = "person"
    files["symbols"]["edited_by"] = [{"kind": "model", "name": "x"}]


def _unknown_split(files):
    files["page"]["split"] = "training"


def _render_without_score(files):
    files["page"]["score"] = None


def _source_as_id(files):
    m = mark(files, "notehead")
    row = files["truth"]["marks"].pop(m["id"])
    m["id"] = row["source"]
    files["truth"]["marks"][m["id"]] = row
    formats.sort_marks(files["symbols"])


def _beam_without_events(files):
    m = mark(files, "beam")
    files["truth"]["marks"][m["id"]]["events"] = []


def _clef_with_level(files):
    files["truth"]["marks"][mark(files, "clef")["id"]]["level"] = 3


def _head_linked_to_event(files):
    m = mark(files, "notehead")
    event = files["events"]["cells"][0]["events"][0]["id"]
    files["truth"]["marks"][m["id"]]["events"] = [event]


def _head_linked_elsewhere(files):
    m = mark(files, "notehead")
    other = next(c for c in files["events"]["cells"] if c["cell"] != m["cell"])
    files["truth"]["marks"][m["id"]]["events"] = [other["events"][0]["notes"][0]["id"]]


def _duplicate_fragment(files):
    curves = marks_of(files, "curve")
    rows = files["truth"]["marks"]
    two = [m for m in curves if rows[m["id"]]["fragment"] == 1]
    rows[two[0]["id"]]["fragment"] = 0


def _attributes(files):
    files["truth"]["cells"][files["layout"]["cells"][0]["id"]]["noteheads"] = 999


def _reverse_chord(files):
    ev = next(e for c in files["events"]["cells"] for e in c["events"] if len(e["notes"]) > 1)
    ev["notes"].reverse()


def _courtesy_cell(files):
    """The courtesy strip after system 1's last barline turned into a fourth cello cell."""
    layout = files["layout"]
    idx = formats.LayoutIndex(layout)
    clef = next(m for m in files["symbols"]["marks"] if m["staff"] and m["cell"] is None)
    last = idx.cells[idx.staff_cells[clef["staff"]][-1]]
    new = {
        "id": "c99",
        "staff": clef["staff"],
        "left": last["right"],
        "right": None,
        "bar": {"number": "4", "index": 3, "count": 1},
    }
    layout["cells"].insert(layout["cells"].index(last) + 1, new)
    clef["cell"] = "c99"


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
    ("format list", _set(lambda f: f["symbols"], "format", ["x"]), "is not a stage file format"),
    ("page id", _set(lambda f: f["symbols"], "page", "other/0001"), "is not this page's id"),
    ("image size", _set(lambda f: f["page"], "width", 2481), "page.png: image is 2480x"),
    ("unknown split", _unknown_split, "expected one of render_train"),
    ("render without score", _render_without_score, "names the score it was rendered from"),
    ("unknown key", _voice_in_symbols, "unknown keys ['voice']"),
    ("missing key", _drop_key, "missing keys ['position']"),
    ("key order", _reorder_keys, "keys not in the specified order"),
    ("precision", _precision, "at most two decimals"),
    ("mark order", _swap_marks, "marks not in canonical order"),
    (
        "unknown cell",
        _set(lambda f: f["symbols"]["marks"][0], "cell", "c999"),
        "'c999' is not a cell of the layout",
    ),
    ("cell of another staff", _cell_of_other_staff, "not to the mark's staff"),
    ("cell not at anchor", _neighbour_cell, "but the mark names cell"),
    ("box not from geometry", _beam_box, "is not the box of its geometry"),
    ("reversed beam", _reverse_beam, "does not start at its left"),
    ("stem without geometry", _stem_without_geometry, "its family needs segments"),
    ("head without position", _head_without_position, "carry one, others none"),
    ("position", _position, "but the staff lines of"),
    ("open on a box mark", _open_box, "on a mark without geometry"),
    ("id clash across files", _id_clash, "ids used twice in the page folder"),
    ("model mark in ground truth", _model_mark, "by 'model' in a ground-truth file"),
    ("editor twice", _two_editors, "names an editor twice"),
    ("person edit, model editor", _person_edit_model_editor, "names no such editor"),
    ("lines unordered", _swap_lines, "lines not ordered top to bottom"),
    (
        "staff space",
        _set(lambda f: f["layout"]["systems"][0]["staves"][0], "staff_space", 30.0),
        "is not the mean line distance",
    ),
    ("part twice", _part_twice, "a part appears on two staves of one system"),
    ("crossing of another system", _crossing_other_system, "crosses a staff that is not in system"),
    ("invisible with ink", _ink_invisible, "printed barlines have ink and width"),
    ("printed without width", _zero_width, "printed barlines have ink and width"),
    ("ink off the staves", _ink_off_staves, "neither on nor between the staves"),
    ("cells do not tile", _remove_cell, "cells do not tile the staff"),
    ("bar index", _bar_index, "does not follow"),
    ("title owned by a cell", _title_in_cell, "a title block owned by a cell; expected page"),
    ("unknown text block", _unknown_block, "block 't999' is not a text block of the layout"),
    ("string whitespace", _string_whitespace, "without leading, trailing"),
    ("truth row missing", _drop_truth_row, "do not match the marks of symbols.json one to one"),
    ("truth event", _truth_unknown_event, "are not events or notes of events.json"),
    ("mark id is a source id", _source_as_id, "equal score source ids"),
    ("beam without events", _beam_without_events, "its family links to one or more events"),
    ("clef with a level", _clef_with_level, "level 3 on a clef"),
    ("head linked to an event", _head_linked_to_event, "its family links to one note"),
    ("head linked to another cell", _head_linked_elsewhere, "linked to events of cells"),
    ("duplicate fragment", _duplicate_fragment, "not one run of indices"),
    ("attributes", _attributes, "do not match the marks, events and page"),
    ("fraction", _duration, "expected an exact fraction"),
    ("rest with notes", _rest_with_notes, "a rest with 1 notes"),
    ("chord order", _reverse_chord, "low to high"),
    ("window cut", _window_one_cell, "a window cut answers for 2 cell(s), not 1"),
    ("cut too small", _cut_too_small, "outside the 10x400 cut"),
    ("cut too wide", _cut_too_wide, "runs from its first border to its last"),
    ("cut image path", _cut_absolute_image, "not a relative '/'-separated path"),
    ("courtesy as a cell", _courtesy_cell, "a ground-truth events file lists every cell"),
]


@pytest.mark.parametrize("name,mutate,expected", BROKEN, ids=[b[0] for b in BROKEN])
def test_broken_copy_fails(tmp_path, name, mutate, expected):
    files = read_all()
    mutate(files)
    problems = formats.validate_page_set(write_copy(tmp_path, files))
    assert any(expected in p for p in problems), problems


RAW = [
    ("duplicate key", '{"format": "scorista-text", "format": "scorista-text"}', "duplicate keys"),
    ("NaN", '{"format": NaN}', "is not a JSON number"),
    ("null", "null", "expected a JSON object, got None"),
]


@pytest.mark.parametrize("name,text,expected", RAW, ids=[r[0] for r in RAW])
def test_unparsable_files_fail(tmp_path, name, text, expected):
    out = write_copy(tmp_path, {})
    (out / "text.json").write_text(text)
    assert any(expected in p for p in formats.validate_page_set(out))
    assert any(expected in p for p in formats.validate_file(out / "text.json"))


def test_png_is_decoded(tmp_path):
    out = write_copy(tmp_path / "a", {})
    data = (out / "page.png").read_bytes()
    (out / "page.png").write_bytes(data[:24])
    assert any("page.png" in p for p in formats.validate_page_set(out))
    from PIL import Image

    out = write_copy(tmp_path / "b", {})
    Image.open(out / "page.png").convert("RGB").save(out / "page.png")
    assert any("8-bit grey" in p for p in formats.validate_page_set(out))


def test_truth_next_to_predictions_fails(tmp_path):
    f = read_all()
    f["events"]["kind"] = "prediction"
    f["events"]["producer"] = {"kind": "rule", "name": "assembler", "version": "0"}
    problems = formats.validate_page_set(write_copy(tmp_path, {"events": f["events"]}))
    assert any("never holds truth.json" in p for p in problems), problems


def test_invisible_predicted_event_fails(tmp_path):
    f = read_all()
    f["events"]["kind"] = "prediction"
    f["events"]["producer"] = {"kind": "rule", "name": "assembler", "version": "0"}
    f["events"]["cells"][0]["events"][0]["visible"] = False
    out = write_copy(tmp_path, {"events": f["events"]}, drop=("truth",))
    assert any("always visible" in p for p in formats.validate_page_set(out))


def test_cutter_rule_on_ground_truth_layout(tmp_path):
    f = read_all()
    f["cells"]["producer"] = {"kind": "rule", "name": "cutter", "version": "0"}
    assert formats.validate_page_set(write_copy(tmp_path, {"cells": f["cells"]})) == []


# ---- score folders --------------------------------------------------------------------------
def _score_mutation(tmp_path, change):
    out = score_copy(tmp_path)
    score = formats.load(out / "score.json")
    layout = formats.load(out / "pages/0001/layout.json")
    change(score, layout, out)
    formats.dump(score, out / "score.json")
    if (out / "pages/0001").exists():
        formats.dump(layout, out / "pages/0001/layout.json")
    return formats.validate_score_set(out)


def test_score_set_catches_mismatches(tmp_path):
    def printed_number(score, layout, out):
        for c in layout["cells"]:
            if c["bar"]["index"] == 3:
                c["bar"]["number"] = "40"

    def initial_state(score, layout, out):
        score["measures"][0]["changes"] = [
            c for c in score["measures"][0]["changes"] if c["kind"] != "time"
        ]

    def pitch(score, layout, out):
        score["measures"][0]["events"][0]["notes"][0]["octave"] += 1

    def folder_name(score, layout, out):
        (out / "pages/0001").rename(out / "pages/junk")

    cases = [
        (printed_number, "differs from score.json's"),
        (initial_state, "a complete score states clef, key and time"),
        (pitch, "events differ from score.json"),
        (folder_name, "named by its page number"),
    ]
    for i, (change, expected) in enumerate(cases):
        problems = _score_mutation(tmp_path / str(i), change)
        assert any(expected in p for p in problems), (change.__name__, problems)


def test_renumbered_second_system_fails(tmp_path):
    f = read_all()
    second = {st["id"] for st in f["layout"]["systems"][1]["staves"]}
    for c in f["layout"]["cells"]:
        if c["staff"] in second:
            c["bar"]["index"] -= 3
            c["bar"]["number"] = str(c["bar"]["index"] + 1)
    out = write_copy(tmp_path, {"layout": f["layout"]}, drop=("truth", "events", "text"))
    assert any("but the system before ends at 3" in p for p in formats.validate_page_set(out))


# ---- ids and references ---------------------------------------------------------------------
def test_relabelled_and_shuffled_marks():
    f = read_all()
    symbols, truth = formats.relabel_marks(f["symbols"], f["truth"], seed=7)
    assert {m["id"] for m in symbols["marks"]}.isdisjoint(m["id"] for m in f["symbols"]["marks"])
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


def test_position_follows_the_actual_lines():
    """On an unevenly spaced staff the position comes from the two lines around the head."""
    staff = {"lines": [[[0, y], [100, y]] for y in (100, 110, 129, 130, 140)]}
    assert geo.measured_position(staff, [40, 127, 60, 131]) == 0  # on the middle line
    assert geo.measured_position(staff, [40, 75, 60, 85]) == 8  # two top gaps above the top line


# ---- predictions, edits, hidden staves, multi-bar rests, spans ------------------------------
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
    assert any("names no such editor" in p for p in formats.validate_page_set(out))
    f["symbols"]["edited_by"] = [{"kind": "person", "name": "owner"}]
    out = write_copy(tmp_path / "b", {"symbols": f["symbols"]}, drop=("truth",))
    assert formats.validate_page_set(out) == []


def _drop_staff(layout, symbols, staff_id):
    """Remove a staff from its system as a score that hides it would: its crossings, its
    ink, its place in groups, its cells and its marks."""
    idx = formats.LayoutIndex(layout)
    system = idx.systems[idx.staff_system[staff_id]]
    system["staves"] = [st for st in system["staves"] if st["id"] != staff_id]
    bottom = system["staves"][-1]
    for b in system["barlines"]:
        b["crossings"] = [c for c in b["crossings"] if c["staff"] != staff_id]
        end = geo.line_y(bottom["lines"][4], b["crossings"][-1]["x"])
        b["ink"] = [[y0, min(y1, round(end, 2))] for y0, y1 in b["ink"] if y0 < end]
    for g in system["groups"]:
        g["staves"] = [s for s in g["staves"] if s != staff_id]
    dropped = {c["id"] for c in layout["cells"] if c["staff"] == staff_id}
    layout["cells"] = [c for c in layout["cells"] if c["staff"] != staff_id]
    layout["text_blocks"] = [
        t for t in layout["text_blocks"] if t["owner"] not in dropped | {staff_id}
    ]
    symbols["marks"] = [m for m in symbols["marks"] if m["staff"] != staff_id]


def test_system_that_hides_a_staff(tmp_path):
    """System 2 shows two of the three parts: the cello staff is left out."""
    f = read_all()
    gone = f["layout"]["systems"][1]["staves"][-1]["id"]
    _drop_staff(f["layout"], f["symbols"], gone)
    out = write_copy(
        tmp_path, {"layout": f["layout"], "symbols": f["symbols"]}, drop=("truth", "events", "text")
    )
    assert formats.validate_page_set(out) == []
    layout = formats.load(out / "layout.json")
    assert [st["part"] for st in layout["systems"][1]["staves"]] == ["P1", "P2"]


def test_multibar_rest_shares_borders(tmp_path):
    """The cello's bars 1 and 2 as one multi-bar rest cell: its right border is shared with
    the other staves' bar-2 cells (index + count agree), and the barline between bars 1 and
    2 does not cross the cello staff."""
    f = read_all()
    layout = f["layout"]
    idx = formats.LayoutIndex(layout)
    cello = layout["systems"][0]["staves"][2]["id"]
    first, second = idx.staff_cells[cello][:2]
    a, b = idx.cells[first], idx.cells[second]
    barline = idx.barlines[a["right"]]
    top, bottom = (
        geo.line_y(idx.staves[cello]["lines"][0], 0),
        geo.line_y(idx.staves[cello]["lines"][4], 0),
    )
    barline["crossings"] = [c for c in barline["crossings"] if c["staff"] != cello]
    barline["ink"] = [i for i in barline["ink"] if not (i[0] >= top - 1 and i[1] <= bottom + 1)]
    a["right"], a["bar"]["count"] = b["right"], 2
    layout["cells"].remove(b)
    for m in f["symbols"]["marks"]:
        if m["cell"] == second:
            m["cell"] = first
    for t in layout["text_blocks"]:
        if t["owner"] == second:
            t["owner"] = first
    out = write_copy(
        tmp_path,
        {"layout": layout, "symbols": f["symbols"]},
        drop=("truth", "events", "text", "cells"),
    )
    assert formats.validate_page_set(out) == []


def test_unresolved_span_is_valid(tmp_path):
    """A curve that leaves the page's last system, or whose continuation is missing, stays
    open and unresolved; nothing requires a partner on the page."""
    f = read_all()
    second = [m for m in marks_of(f, "curve") if f["truth"]["marks"][m["id"]]["fragment"] == 1][0]
    f["symbols"]["marks"].remove(second)
    del f["truth"]["marks"][second["id"]]
    attrs = f["truth"]["cells"][second["cell"]]
    attrs["classes"]["curve"] -= 1
    if not attrs["classes"]["curve"]:
        del attrs["classes"]["curve"]
    out = write_copy(tmp_path, {"symbols": f["symbols"], "truth": f["truth"]})
    assert formats.validate_page_set(out) == []


def test_through_group_barline(tmp_path):
    """A barline drawn through the bracket group is one ink interval over all its staves."""
    f = read_all()
    b = f["layout"]["systems"][0]["barlines"][1]
    b["ink"] = [[b["ink"][0][0], b["ink"][-1][1]]]
    assert formats.validate_page_set(write_copy(tmp_path, {"layout": f["layout"]})) == []


# ---- robustness and the builder -------------------------------------------------------------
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


def test_builder_reproduces_fixture(tmp_path):
    from scorista.generator import render

    path = Path(__file__).with_name("build_fixture.py")
    spec = importlib.util.spec_from_file_location("build_fixture", path)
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


# ---- revision 2026-12-04: cases the quartet corpus needs --------------------------------------
def test_tie_without_a_target_is_valid(tmp_path):
    """A tie flag records that a tie starts; its end may be in another voice, spelled
    enharmonically or missing (tie_to is a gap of section 12)."""

    def dangling(score, layout, out):
        last = [m for m in score["measures"] if m["part"] == "P1"][-1]
        last["events"][-1]["notes"][0]["tie"] = True
        page = formats.load(out / "pages/0001/events.json")
        cell = [c for c in page["cells"] if c["cell"] in _last_cells(layout, "P1")][-1]
        cell["events"][-1]["notes"][0]["tie"] = True
        formats.dump(page, out / "pages/0001/events.json")

    assert _score_mutation(tmp_path, dangling) == []


def _last_cells(layout, part):
    idx = formats.LayoutIndex(layout)
    return [c["id"] for c in layout["cells"] if idx.staves[c["staff"]]["part"] == part]


def test_unison_lists_a_pitch_twice(tmp_path):
    f = read_all()
    cell, ev = next(
        (c, e) for c in f["events"]["cells"] for e in c["events"] if e["kind"] == "note"
    )
    f["truth"]["cells"][cell["cell"]]["chord"] = True
    ev["notes"].append({**ev["notes"][-1], "id": "n9999"})
    ev["notes"].sort(key=lambda n: ("CDEFGAB".index(n["step"]) + 7 * n["octave"], n["alter"]))
    f["truth"]["sources"]["n9999"] = f["truth"]["sources"][ev["notes"][0]["id"]]
    assert formats.validate_page_set(write_copy(tmp_path, f)) == []


def test_beam_hook_links_one_event(tmp_path):
    f = read_all()
    beam = next(m for m in marks_of(f, "beam") if len(f["truth"]["marks"][m["id"]]["events"]) == 2)
    row = f["truth"]["marks"][beam["id"]]
    row["events"] = row["events"][:1]
    assert formats.validate_page_set(write_copy(tmp_path, f)) == []


def test_grace_events_share_an_onset_under_a_beam(tmp_path):
    f = read_all()
    beam = next(m for m in marks_of(f, "beam") if len(f["truth"]["marks"][m["id"]]["events"]) == 3)
    first, second, _ = f["truth"]["marks"][beam["id"]]["events"]
    events = {e["id"]: e for c in f["events"]["cells"] for e in c["events"]}
    events[first]["onset"] = events[second]["onset"]
    problems = formats.validate_page_set(write_copy(tmp_path / "a", f))
    assert any("beam events not listed left to right" in p for p in problems)
    events[first]["grace"] = True  # a grace note takes the onset of the note it precedes
    problems = formats.validate_page_set(write_copy(tmp_path / "b", f))
    assert not any("beam events" in p for p in problems), problems


def test_accidental_over_an_ornament_has_no_position(tmp_path):
    f = read_all()
    mark(f, "accidental")["position"] = None
    assert formats.validate_page_set(write_copy(tmp_path, f)) == []
    f["symbols"]["marks"][0]["position"] = None
    for m in marks_of(f, "notehead")[:1]:
        m["position"] = None
    problems = formats.validate_page_set(write_copy(tmp_path / "b", f))
    assert any("position None on a notehead" in p for p in problems), problems


def test_repeat_start_after_leading_material(tmp_path):
    """A repeat start after a system's clef and key opens its first cell; the stretch from the
    start line to it is a leading region of no cell."""
    f = read_all()
    system = f["layout"]["systems"][1]
    start, first = system["barlines"][0], system["barlines"][1]
    staves = [st["id"] for st in system["staves"]]
    cells = [c for c in f["layout"]["cells"] if c["staff"] in staves and c["left"] == start["id"]]
    x = round((start["crossings"][0]["x"] + first["crossings"][0]["x"]) / 2 - 40, 2)
    ink = [list(i) for i in first["ink"]]
    opened = {**first, "id": "b99", "kind": "repeat_start", "ink": ink}
    opened["crossings"] = [{**c, "x": x} for c in first["crossings"]]
    system["barlines"].insert(1, opened)
    for c in cells:
        c["left"] = "b99"
    problems = formats.validate_page_set(write_copy(tmp_path, f))
    assert not any("tile" in p or "repeat start" in p for p in problems), problems
    opened["kind"] = "single"
    problems = formats.validate_page_set(write_copy(tmp_path / "b", f))
    assert any("do not tile" in p for p in problems), problems
