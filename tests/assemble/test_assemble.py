"""Assembly: the fixture page read back to its events, and one small hand-built cell per rule.

A hand-built cell is one staff of five lines (staff space 20 px, the middle line at y 140)
with marks placed as an engraver places them: a notehead 24 x 20 px, a stem up at its right
edge, a stem down at its left edge, beams at the free end of the stems.
"""

import shutil
from fractions import Fraction

import pytest

from scorista import formats
from scorista.assemble import assemble_page, read_page
from scorista.formats.schema import family

PAGE = "tests/data/fixtures/trio/pages/0001/"


S = 20  # staff space, px
MID = 140  # y of the middle line
TOP, BOTTOM = 40, 240  # free ends of stems up and down: beams lie there


def y_of(position: int) -> float:
    return MID - position * S / 2


class Cell:
    """One bar from x 0 to 1000 on `staves` staves (300 px apart), and marks placed on the
    current staff (`on`) like an engraver. With `lead`, the bar opens with a repeat barline at
    that x and the stretch before it belongs to no cell. `count` bars in one cell."""

    def __init__(self, staves=1, lead=None, count=1):
        self.marks, self.staves, self.lead, self.count, self.k = [], staves, lead, count, 0

    def on(self, k):
        self.k = k
        return self

    def layout(self) -> dict:
        ids = [f"st{k + 1}" for k in range(self.staves)]
        staves = [
            {
                "id": sid,
                "part": f"P{k + 1}",
                "lines": [
                    [[0, 100 + j * S + 300 * k], [1000, 100 + j * S + 300 * k]] for j in range(5)
                ],
                "staff_space": S,
            }
            for k, sid in enumerate(ids)
        ]

        def crossing(x):
            return [{"staff": sid, "x": x} for sid in ids]

        barlines = [
            {"id": "b1", "kind": "start", "crossings": crossing(0)},
            {"id": "b2", "kind": "single", "crossings": crossing(1000)},
        ]
        if self.lead is not None:
            barlines.insert(
                1, {"id": "b3", "kind": "repeat_start", "crossings": crossing(self.lead)}
            )
        return {
            "page": "test/0001",
            "systems": [{"id": "sy1", "staves": staves, "barlines": barlines, "groups": []}],
            "cells": [
                {
                    "id": f"c{k + 1}",
                    "staff": sid,
                    "left": "b1" if self.lead is None else "b3",
                    "right": "b2",
                    "bar": {"number": "1", "index": 0, "count": self.count},
                }
                for k, sid in enumerate(ids)
            ],
            "text_blocks": [],
        }

    def symbols(self) -> dict:
        return {"vocabulary": "glyph-1", "marks": [dict(m) for m in self.marks]}

    def add(self, cls, box, geometry=None, position=None, score=None, open_=()):
        dy = 300 * self.k  # drawn on staff k: every y moves down
        box = [v + (dy if i % 2 else 0) for i, v in enumerate(box)]
        if geometry and geometry["kind"] == "segments":
            geometry["segments"] = [[[x, y + dy] for x, y in seg] for seg in geometry["segments"]]
        elif geometry:
            geometry["points"] = [[x, y + dy] for x, y in geometry["points"]]
        m = {
            "id": f"m{len(self.marks) + 1}",
            "cls": cls,
            "box": [round(v, 2) for v in box],
            "geometry": geometry,
            "open": list(open_),
            "staff": f"st{self.k + 1}",
            "cell": None,
            "position": position,
            "by": "generator" if score is None else "model",
            "score": score,
        }
        ax = (
            min(p[0] for seg in geometry["segments"] for p in seg)
            if geometry and (geometry["kind"] == "segments")
            else (geometry["points"][0][0] if geometry else (box[0] + box[2]) / 2)
        )
        x0 = 0 if self.lead is None else self.lead
        m["cell"] = f"c{self.k + 1}" if x0 <= ax < 1000 else None
        self.marks.append(m)
        return m

    def stroke(self, cls, p, q, offset):
        g = {"kind": "segments", "segments": [[list(p), list(q)]], "offset": list(offset)}
        box = [
            min(p[0], q[0]) - abs(offset[0]),
            min(p[1], q[1]) - abs(offset[1]),
            max(p[0], q[0]) + abs(offset[0]),
            max(p[1], q[1]) + abs(offset[1]),
        ]
        return self.add(cls, box, g)

    def note(
        self,
        x,
        positions,
        head="black",
        stem="up",
        flag=None,
        dots=0,
        small=False,
        score=None,
        nudge=0,
        stem_gap=0,
    ):
        positions = positions if isinstance(positions, list) else [positions]
        cls = {"diamond": "notehead.diamond.half"}.get(head, f"notehead.{head}")
        w = 17 if small else 24
        cls += ".small" if small else ""
        heads = [
            self.add(
                cls,
                [x, y_of(p) + nudge - w / 2.4, x + w, y_of(p) + nudge + w / 2.4],
                position=p,
                score=score,
            )
            for p in positions
        ]
        ys = [y_of(p) for p in positions]
        h = {"heads": heads, "x0": x, "x1": x + w, "ys": ys, "stem": stem, "small": small}
        if head != "whole" and stem is not None:
            if stem == "up":
                xs, a, b = x + w - 1, (TOP + 30 if small else TOP), max(ys) - stem_gap
            else:
                xs, a, b = x + 1, min(ys) + stem_gap, BOTTOM
            h["xs"], h["top"], h["bottom"] = xs, a, b
            self.stroke("stem", (xs, a), (xs, b), (1, 0))
            if flag:
                fy = a if stem == "up" else b - 50
                self.add(
                    f"flag.{flag}.{stem}" + (".small" if small else ""),
                    [xs - 1, fy, xs + 15, fy + 50],
                )
        for k in range(dots):
            dy = -S / 2 if positions[0] % 2 == 0 else 0
            dx = x + w + 10 + 16 * k
            self.add("dot", [dx - 4, ys[0] + dy - 4, dx + 4, ys[0] + dy + 4])
        return h

    def rest(self, x, kind, dots=0):
        r = self.add(f"rest.{kind}", [x, 120, x + 20, 160])
        for k in range(dots):
            dx = x + 30 + 16 * k
            self.add("dot", [dx - 4, 126, dx + 4, 134])
        return {"heads": [], "x0": x, "x1": x + 20, "ys": [140], "rest": r}

    def beam(self, a, b, level):
        up = a["stem"] == "up"
        y = TOP + (level - 1) * 15 if up else BOTTOM - (level - 1) * 15
        self.stroke("beam", (a["xs"], y), (b["xs"], y), (0, 5))

    def hook(self, a, level, right):
        up = a["stem"] == "up"
        y = TOP + (level - 1) * 15 if up else BOTTOM - (level - 1) * 15
        x2 = a["xs"] + (20 if right else -20)
        self.stroke("beam", (min(a["xs"], x2), y), (max(a["xs"], x2), y), (0, 5))

    def curve(self, p0, p3, sag, open_=()):
        c1 = [p0[0] + (p3[0] - p0[0]) / 3, p0[1] + sag]
        c2 = [p0[0] + 2 * (p3[0] - p0[0]) / 3, p3[1] + sag]
        g = {"kind": "curve", "points": [list(p0), c1, c2, list(p3)], "width": 3}
        ys = [p0[1], p3[1], p0[1] + sag * 0.75]
        box = [p0[0] - 1.5, min(ys) - 1.5, p3[0] + 1.5, max(ys) + 1.5]
        return self.add("curve", box, g, open_=open_)

    def tie(self, a, b):
        y = a["ys"][0] + 12
        if b is None:
            return self.curve((a["x1"] + 5, y), (995, y), 6, open_=("right",))
        return self.curve((a["x1"] + 5, y), (b["x0"] - 5, b["ys"][0] + 12), 6)

    def slur(self, a, b):
        return self.curve(
            ((a["x0"] + a["x1"]) / 2, min(a["ys"]) - 25),
            ((b["x0"] + b["x1"]) / 2, min(b["ys"]) - 25),
            -15,
        )

    def glyph(self, cls, h, below=False, on_stem=False):
        cx = (h["x0"] + h["x1"]) / 2
        if on_stem:
            cx, cy = h["xs"], (h["top"] + h["bottom"]) / 2
        elif below:
            cy = max(h["ys"]) + 30
        else:
            cy = min(h["ys"]) - 40
        return self.add(cls, [cx - 8, cy - 6, cx + 8, cy + 6])

    def tuplet(self, x, n, a):
        return self.add(f"tuplet.{n}", [x - 6, 10, x + 6, 28])

    def tremolo_beam(self, a, b):
        self.stroke("beam.tremolo", (a["x1"] + 10, 90), (b["x0"] - 10, 80), (0, 4))

    def time(self, x, beats, beat_type):
        self.add(f"timesig.{beats}", [x, 100, x + 22, 140])
        self.add(f"timesig.{beat_type}", [x, 140, x + 22, 180])

    def clef(self, x, sign, position, change=False):
        cls = f"clef.{sign}" + (".change" if change else "")
        return self.add(cls, [x, 80, x + 40, 200], position=position)

    def accidental(self, x, kind, position):
        y = y_of(position)
        return self.add(f"accidental.{kind}", [x, y - 20, x + 16, y + 20], position=position)

    def stray(self, kind, x):
        if kind == "dot":
            self.add("dot", [x, 136, x + 8, 144])
        elif kind == "flag":
            self.add("flag.8th.up", [x, 40, x + 16, 90])
        elif kind == "accidental":
            self.accidental(x, "sharp", 0)
        elif kind == "stem":
            self.stroke("stem", (x, 60), (x, 130), (1, 0))
        elif kind == "beam":
            self.stroke("beam", (x, TOP), (x + 60, TOP), (0, 5))


def _events(cell: Cell) -> list:
    """(onset, duration, voice, kind, grace, positions, ties) of the one cell, in file order."""
    ev = assemble_page(cell.layout(), cell.symbols())
    (entry,) = ev["cells"]
    return [
        (
            e["onset"],
            e["duration"],
            e["voice"],
            e["kind"],
            e["grace"],
            [n["position"] for n in e["notes"]],
            [n["tie"] for n in e["notes"]],
        )
        for e in entry["events"]
    ]


def _entry(cell: Cell) -> dict:
    (entry,) = assemble_page(cell.layout(), cell.symbols())["cells"]
    return entry


# ---- the fixture -------------------------------------------------------------------------------
def _truth_rows():
    symbols = formats.load(PAGE + "symbols.json")
    truth = formats.load(PAGE + "truth.json")
    pos = {
        truth["marks"][m["id"]]["events"][0]: m["position"]
        for m in symbols["marks"]
        if family(m["cls"]) == "notehead"
    }
    out = {}
    for c in formats.load(PAGE + "events.json")["cells"]:
        out[c["cell"]] = [
            (
                e["onset"],
                e["duration"],
                e["voice"],
                e["kind"],
                [pos[n["id"]] for n in e["notes"]],
                [n["tie"] for n in e["notes"]],
                e["articulations"],
            )
            for e in c["events"]
        ]
    return out


def _rows(events):
    return {
        c["cell"]: [
            (
                e["onset"],
                e["duration"],
                e["voice"],
                e["kind"],
                [n["position"] for n in e["notes"]],
                [n["tie"] for n in e["notes"]],
                e["articulations"],
            )
            for e in c["events"]
        ]
        for c in events["cells"]
    }


def test_fixture_page_reads_back_exactly():
    layout, symbols = formats.load(PAGE + "layout.json"), formats.load(PAGE + "symbols.json")
    got = _rows(assemble_page(layout, symbols))
    want = _truth_rows()
    # the cello tie over the system break ends on the next system: the stitcher pairs the
    # two open fragments; here the tie flag of its first note must already be set
    assert got == want


def test_fixture_signs_and_spans():
    layout, symbols = formats.load(PAGE + "layout.json"), formats.load(PAGE + "symbols.json")
    ev = assemble_page(layout, symbols)
    first = ev["cells"][0]
    assert [(s["kind"], s["value"]) for s in first["signs"]] == [
        ("clef", {"sign": "G", "line": 2, "octave": 0}),
        ("key", {"fifths": 1}),
        ("time", {"beats": 3, "beat_type": 4}),
    ]
    spans = [sp for c in ev["cells"] for sp in c["spans"]]
    assert sum(1 for sp in spans if sp["kind"] == "tie") >= 3
    assert all(sp["open"] or (sp["start"] and sp["end"]) for sp in spans)
    opened = [sp for sp in spans if "right" in sp["open"]]
    assert opened and all(sp["end"] is None and sp["start"] for sp in opened)


def test_fixture_output_is_valid(tmp_path):
    layout, symbols = formats.load(PAGE + "layout.json"), formats.load(PAGE + "symbols.json")
    run = tmp_path / "0001"
    run.mkdir()
    for f in ("page.json", "page.png", "layout.json", "symbols.json"):
        shutil.copy(PAGE + f, run / f)
    formats.dump(assemble_page(layout, symbols), run / "events.json")
    assert formats.validate_page_set(run) == []
    assert formats.validate_page_set(PAGE) == []  # ground truth without the new fields


def test_pitch_may_be_left_out_only_in_a_prediction(tmp_path):
    layout, symbols = formats.load(PAGE + "layout.json"), formats.load(PAGE + "symbols.json")
    ev = assemble_page(layout, symbols)
    ev["kind"] = "ground-truth"
    ev["producer"] = {"kind": "generator", "name": "test", "version": "0"}
    formats.dump(ev, tmp_path / "events.json")
    assert any("no pitch" in p for p in formats.validate_file(tmp_path / "events.json"))
    ev["kind"] = "prediction"
    ev["cells"][0]["events"][0]["notes"][0]["position"] = None
    formats.dump(ev, tmp_path / "events.json")
    assert any("no pitch" in p for p in formats.validate_file(tmp_path / "events.json"))


def test_fixture_ignores_mark_ids_and_order():
    layout, symbols = formats.load(PAGE + "layout.json"), formats.load(PAGE + "symbols.json")
    base = _rows(assemble_page(layout, symbols))
    again = _rows(assemble_page(layout, formats.relabel_marks(symbols, seed=5)))
    assert again == base


def test_predicted_layout_without_parts_or_bar_indices(tmp_path):
    """A layout model's layout: no parts, no bar indices or counts. Events stay valid, their
    ids collide with no mark or layout id, and the flags serialise as JSON."""
    import json

    from scorista.checks import flags

    layout, symbols = formats.load(PAGE + "layout.json"), formats.load(PAGE + "symbols.json")
    for sy in layout["systems"]:
        for st in sy["staves"]:
            st["part"] = None
    for c in layout["cells"]:
        c["bar"] = {"number": None, "index": None, "count": None}
    ev = assemble_page(layout, symbols)
    assert _rows(ev) == _rows(
        assemble_page(*map(formats.load, (PAGE + "layout.json", PAGE + "symbols.json")))
    )
    formats.dump(ev, tmp_path / "events.json")
    assert formats.validate_file(tmp_path / "events.json") == []
    taken = {m["id"] for m in symbols["marks"]} | {c["id"] for c in layout["cells"]}
    for sy in layout["systems"]:
        taken |= {sy["id"]} | {o["id"] for k in ("staves", "barlines", "groups") for o in sy[k]}
    taken |= {b["id"] for b in layout["text_blocks"]}
    ids = [e["id"] for c in ev["cells"] for e in c["events"]]
    ids += [n["id"] for c in ev["cells"] for e in c["events"] for n in e["notes"]]
    assert len(set(ids)) == len(ids) and not set(ids) & taken
    json.dumps(flags(layout, symbols, ev))


def test_event_marks_link_back():
    layout, symbols = formats.load(PAGE + "layout.json"), formats.load(PAGE + "symbols.json")
    ev = assemble_page(layout, symbols)
    ids = {m["id"] for m in symbols["marks"]}
    for c in ev["cells"]:
        for e in c["events"]:
            assert e["marks"] and set(e["marks"]) <= ids
            for n in e["notes"]:
                assert n["head"] in e["marks"] and n["step"] is None


# ---- one rule at a time ------------------------------------------------------------------------
def test_quarters_in_order():
    c = Cell()
    for k, p in enumerate((0, 2, -1, 4)):
        c.note(100 + 200 * k, p)
    assert _events(c) == [
        ("0", "1/4", 1, "note", False, [0], [False]),
        ("1/4", "1/4", 1, "note", False, [2], [False]),
        ("1/2", "1/4", 1, "note", False, [-1], [False]),
        ("3/4", "1/4", 1, "note", False, [4], [False]),
    ]


def test_chord_on_one_stem():
    c = Cell()
    c.note(100, [-2, 0, 3])
    c.note(300, 1, head="half")
    assert _events(c) == [
        ("0", "1/4", 1, "note", False, [-2, 0, 3], [False, False, False]),
        ("1/4", "1/2", 1, "note", False, [1], [False]),
    ]


def test_beams_flags_and_hooks():
    c = Cell()
    a = c.note(100, 0)
    b = c.note(200, 1)
    d = c.note(300, 2)
    c.beam(a, d, level=1)
    c.beam(b, d, level=2)  # 16ths on the second and third
    c.note(500, 0, flag="8th")
    e = c.note(700, 0)
    f = c.note(800, 0)
    c.beam(e, f, level=1)
    c.hook(e, level=2, right=True)
    assert [r[1] for r in _events(c)] == ["1/8", "1/16", "1/16", "1/8", "1/16", "1/8"]
    entry = _entry(c)
    assert entry["events"][0]["beams"] == [{"level": 1, "value": "begin"}]
    assert entry["events"][1]["beams"] == [
        {"level": 1, "value": "continue"},
        {"level": 2, "value": "begin"},
    ]
    assert entry["events"][3]["type"] == "eighth" and entry["events"][3]["beams"] == []
    assert entry["events"][4]["beams"] == [
        {"level": 1, "value": "begin"},
        {"level": 2, "value": "forward hook"},
    ]
    assert entry["events"][5]["beams"] == [{"level": 1, "value": "end"}]


def test_dots():
    c = Cell()
    c.note(100, 0, dots=1)
    c.note(300, 1)
    c.note(500, -1, head="half", dots=2)
    assert [r[1] for r in _events(c)] == ["3/8", "1/4", "7/8"]
    assert _entry(c)["events"][2]["dots"] == 2


def test_rests_and_whole_bar_rest():
    c = Cell()
    c.rest(100, "quarter")
    c.rest(300, "8th")
    c.rest(500, "half", dots=1)
    assert [(r[0], r[1], r[3]) for r in _events(c)] == [
        ("0", "1/4", "rest"),
        ("1/4", "1/8", "rest"),
        ("3/8", "3/4", "rest"),
    ]
    w = Cell()
    w.time(60, 3, 4)
    w.rest(500, "whole")
    (e,) = _entry(w)["events"]
    assert (e["duration"], e["whole_bars"], e["type"]) == ("3/4", 1, None)


def test_accidental_and_key_signature():
    c = Cell()
    c.clef(10, "g", -2)
    c.accidental(70, "sharp", 8)  # F5: the key signature
    c.accidental(170, "natural", 8)  # before the first note, at its position
    c.note(200, 8)
    c.accidental(370, "flat", -1)
    c.note(400, -1)
    entry = _entry(c)
    assert [(s["kind"], s["value"]) for s in entry["signs"]] == [
        ("clef", {"sign": "G", "line": 2, "octave": 0}),
        ("key", {"fifths": 1}),
    ]
    assert [n["accidental"] for e in entry["events"] for n in e["notes"]] == ["natural", "flat"]


def test_time_signature_and_clef_change():
    c = Cell()
    c.time(60, 6, 8)
    c.note(200, 0)
    c.clef(330, "f", 2, change=True)
    c.note(400, 0)
    entry = _entry(c)
    assert [(s["kind"], s["onset"], s["value"]) for s in entry["signs"]] == [
        ("time", "0", {"beats": 6, "beat_type": 8}),
        ("clef", "1/4", {"sign": "F", "line": 4, "octave": 0}),
    ]


def test_tie_and_slur():
    c = Cell()
    a = c.note(100, 0)
    b = c.note(300, 0)
    d = c.note(500, 2)
    c.tie(a, b)
    c.slur(b, d)
    assert [r[6] for r in _events(c)] == [[True], [False], [False]]
    kinds = [(sp["kind"], sp["open"]) for sp in _entry(c)["spans"]]
    assert sorted(kinds) == [("slur", []), ("tie", [])]


def test_open_tie_leaves_the_system():
    c = Cell()
    a = c.note(800, 1)
    c.tie(a, None)  # runs off the end of the system
    entry = _entry(c)
    (sp,) = entry["spans"]
    assert (sp["kind"], sp["end"], sp["open"]) == ("tie", None, ["right"])
    assert entry["events"][0]["notes"][0]["tie"] is True


def test_articulations_and_fermata():
    c = Cell()
    a = c.note(100, 0)
    c.glyph("artic.staccato", a, below=True)
    b = c.note(300, 0)
    c.glyph("artic.accent", b, below=True)
    r = c.rest(500, "quarter")
    c.glyph("fermata.above", r, below=False)
    entry = _entry(c)
    assert [e["articulations"] for e in entry["events"]] == [["staccato"], ["accent"], []]
    assert entry["events"][2]["notations"] == ["fermata"]


def test_grace_note_takes_the_onset_of_its_note():
    c = Cell()
    c.note(100, 0)
    c.note(270, 3, small=True, flag="8th")
    c.note(320, 2)
    assert _events(c) == [
        ("0", "1/4", 1, "note", False, [0], [False]),
        ("1/4", "1/8", 1, "note", True, [3], [False]),
        ("1/4", "1/4", 1, "note", False, [2], [False]),
    ]


def test_tuplet_number_over_a_beam():
    c = Cell()
    a = c.note(100, 0)
    c.note(200, 1)
    b = c.note(300, 2)
    c.beam(a, b, level=1)
    c.tuplet(200, 3, a)
    c.note(500, 0)
    rows = _events(c)
    assert [r[:2] for r in rows] == [
        ("0", "1/12"),
        ("1/12", "1/12"),
        ("1/6", "1/12"),
        ("1/4", "1/4"),
    ]
    assert _entry(c)["events"][0]["tuplet"] == {"actual": 3, "normal": 2}


def test_unmarked_triplets_repaired_by_the_time_signature():
    c = Cell()
    c.time(40, 2, 4)
    for start in (100, 400):
        a = c.note(start, 0)
        c.note(start + 80, 1)
        b = c.note(start + 160, 2)
        c.beam(a, b, level=1)
    rows = _events(c)
    assert [r[1] for r in rows] == ["1/12"] * 6 and rows[-1][0] == "5/12"
    kinds = [d[0] for d in read_page(c.layout(), c.symbols()).readings["c1"].doubts]
    assert "repaired" in kinds


def test_two_voices_on_one_staff():
    c = Cell()
    c.note(100, 3, head="half")  # voice 1: half, quarter, quarter
    c.note(500, 4)
    c.note(700, 3)
    c.note(100, -2, stem="down")  # voice 2: quarter, quarter, half
    c.note(300, -3, stem="down")
    c.note(500, -1, stem="down", head="half")
    got = sorted(_events(c), key=lambda r: (r[2], Fraction(r[0])))
    assert [(r[0], r[1], r[2], r[5]) for r in got] == [
        ("0", "1/2", 1, [3]),
        ("1/2", "1/4", 1, [4]),
        ("3/4", "1/4", 1, [3]),
        ("0", "1/4", 2, [-2]),
        ("1/4", "1/4", 2, [-3]),
        ("1/2", "1/2", 2, [-1]),
    ]


def test_detached_stroke_at_a_barline_is_reviewed_without_repeating_a_distant_note():
    c = Cell()
    c.time(30, 2, 4)
    a = c.note(480, 4)
    b = c.note(760, 3)
    c.beam(a, b, 1)
    stroke = c.add("tremolo.1", [963, 155, 994, 197])
    events = assemble_page(c.layout(), c.symbols())
    assert not any(e["tremolo"] for e in events["cells"][0]["events"])
    warnings = [f for f in _flags(c, events) if f["kind"] == "unused_note_mark"]
    assert any(stroke["id"] in f["marks"] and "tremolo" in f["text"] for f in warnings)


def test_tremolo_near_a_whole_note_needs_no_stem():
    c = Cell()
    whole = c.note(300, -1, head="whole", stem=None)
    c.glyph("tremolo.3", whole)
    assert _entry(c)["events"][0]["tremolo"] == {"type": "single", "strokes": 3}


def test_tremolos():
    c = Cell()
    a = c.note(100, 0, head="half")
    b = c.note(400, 2, head="half")
    c.tremolo_beam(a, b)
    s = c.note(600, 0)
    c.glyph("tremolo.3", s, on_stem=True)
    entry = _entry(c)
    assert [e["duration"] for e in entry["events"]] == ["1/4", "1/4", "1/4"]
    assert [e["tremolo"] for e in entry["events"]] == [
        {"type": "start", "strokes": 1},
        {"type": "stop", "strokes": 1},
        {"type": "single", "strokes": 3},
    ]


# ---- checks ------------------------------------------------------------------------------------
def _flags(cell: Cell, events=None):
    from scorista.checks import flags

    layout, symbols = cell.layout(), cell.symbols()
    return flags(layout, symbols, events or assemble_page(layout, symbols))


def _kinds(cell: Cell, events=None):
    return sorted({f["kind"] for f in _flags(cell, events)})


def test_clean_bar_has_no_flags():
    c = Cell()
    c.time(40, 2, 4)
    c.note(200, 0)
    c.note(400, 1)
    assert _flags(c) == []


def test_flag_bar_duration():
    c = Cell()
    c.time(40, 3, 4)
    c.note(200, 0)
    c.note(400, 1)
    fl = [f for f in _flags(c) if f["kind"] == "bar_duration"]
    assert [f["text"] for f in fl] == ["This bar lasts 2 beats. Expected 3 beats."]


def test_flag_bar_duration_on_edited_events():
    c = Cell()
    c.time(40, 2, 4)
    c.note(200, 0)
    c.note(400, 1)
    ev = assemble_page(c.layout(), c.symbols())
    ev["cells"][0]["events"][1]["duration"] = "1/2"  # a person changed it
    assert "bar_duration" in _kinds(c, ev)


def test_flag_notehead_without_stem():
    c = Cell()
    c.note(200, 0, stem=None)
    assert "no_stem" in _kinds(c)


def test_flag_marks_that_attach_to_nothing():
    for extra in ("dot", "flag", "accidental", "stem", "beam"):
        c = Cell()
        c.note(200, 0)
        c.stray(extra, 600)
        fl = _flags(c)
        kind = "unused_note_mark" if extra in ("accidental", "stem") else "unattached"
        assert any(f["kind"] == kind and f["marks"] for f in fl), extra


def test_flag_low_score_with_and_without_the_field():
    c = Cell()
    c.note(200, 0, score=0.2)
    c.note(400, 0, score=0.9)
    fl = _flags(c)
    assert len(fl) == 1
    assert (fl[0]["kind"], fl[0]["also"], fl[0]["score"]) == ("weak_notehead", ["low_score"], 0.2)
    assert fl[0]["text"] == "Check this notehead against the scan."
    plain = Cell()
    plain.note(200, 0)
    symbols = plain.symbols()
    for m in symbols["marks"]:
        del m["score"]  # a writer that leaves the field out
    from scorista.checks import flags

    assert flags(plain.layout(), symbols, assemble_page(plain.layout(), symbols)) == []


def test_flag_two_equal_readings():
    c = Cell()
    c.note(200, 0, head="diamond")  # a hollow diamond on a stem: half or quarter
    assert "ambiguous" in _kinds(c)


def test_flag_notehead_between_line_and_space_and_stem_without_head():
    c = Cell()
    c.note(200, 0, nudge=2)  # 0.1 space off: fine
    assert "position" not in _kinds(c)
    c = Cell()
    c.note(200, 0, nudge=6)  # 0.3 space off
    assert "position" in _kinds(c)
    c = Cell()
    c.note(200, 0, stem_gap=11)  # the stem starts 0.55 spaces from its notehead
    assert "no_head" in _kinds(c)


def test_flag_empty_cell_and_repaired_reading():
    assert _kinds(Cell()) == ["empty"]
    c = Cell()
    c.time(40, 2, 4)
    for start in (100, 400):
        a = c.note(start, 0)
        c.note(start + 80, 1)
        b = c.note(start + 160, 2)
        c.beam(a, b, level=1)
    assert "repaired" in _kinds(c)


@pytest.mark.parametrize("kind", ["delete", "shift", "relabel"])
def test_damage_is_flagged_or_harmless(kind):
    """Every damaged mark of the fixture either leaves the reading unchanged or is flagged,
    except the damage no consistency check can see: a lost articulation or curve, and a
    notehead moved to another staff position with the rhythm unchanged (a pitch error, found
    by the reader's two position readings, not by assembly)."""
    from scorista.assemble.measure import damage
    from scorista.checks import flags

    layout, symbols = formats.load(PAGE + "layout.json"), formats.load(PAGE + "symbols.json")
    base = _rows(assemble_page(layout, symbols))
    silent = 0
    for seed in range(8):
        bad, hit = damage(layout, symbols, kind, 0.1, seed)
        got = _rows(assemble_page(layout, bad))
        flagged = {f["cell"] for f in flags(layout, bad, assemble_page(layout, bad))}
        for cid in hit:
            invisible = all(
                w.split()[1].split(".")[0] in ("artic", "curve", "ledger", "hairpin")
                for w in hit[cid]
            )
            pitch_only = [r[:4] for r in got[cid]] == [r[:4] for r in base[cid]]
            if got[cid] != base[cid] and cid not in flagged and not invisible and not pitch_only:
                silent += 1
    assert silent <= 2


# ---- findings of the review: each fails without its fix -------------------------------------
def test_strokes_and_curves_without_geometry_are_flagged_not_fatal():
    c = Cell()
    a = c.note(100, 0)
    c.note(300, 1)
    c.add("stem", [500, 60, 502, 130])  # box only, as a box detector gives it
    c.add("beam", [500, 40, 560, 50])
    c.add("beam.tremolo", [600, 80, 640, 90])
    c.add("curve", [a["x1"], 150, 300, 160])
    ev = assemble_page(c.layout(), c.symbols())
    assert [e["duration"] for e in ev["cells"][0]["events"]] == ["1/4", "1/4"]
    from scorista.checks import flags

    lost = {
        f["marks"][0]
        for f in flags(c.layout(), c.symbols(), ev)
        if f["kind"] in {"unattached", "unused_note_mark"}
    }
    assert lost == {"m5", "m6", "m7", "m8"}


def test_staves_that_overfill_a_printed_meter_are_flagged():
    from scorista.checks import flags

    c = Cell(staves=2)
    for k in (0, 1):
        c.on(k).time(40, 4, 4)
        for j in range(5):
            c.note(150 + 160 * j, 0)
    layout, symbols = c.layout(), c.symbols()
    ev = assemble_page(layout, symbols)
    assert [e["length"] for e in ev["cells"]] == ["1", "1"]
    fl = flags(layout, symbols, ev)
    assert {f["cell"] for f in fl if f["kind"] == "bar_duration"} == {"c1", "c2"}


def test_pickup_bar_agreed_by_the_staves_is_not_flagged():
    from scorista.checks import flags

    c = Cell(staves=2)
    for k in (0, 1):
        c.on(k).time(40, 3, 4)
        c.note(300, 0)
    layout, symbols = c.layout(), c.symbols()
    ev = assemble_page(layout, symbols)
    assert [e["length"] for e in ev["cells"]] == ["1/4", "1/4"]
    assert not [f for f in flags(layout, symbols, ev) if f["kind"] == "bar_duration"]


def test_tuplet_number_follows_joined_beam_strokes():
    c = Cell()
    a = c.note(100, 0)
    b = c.note(200, 1)
    d = c.note(300, 2)
    c.beam(a, b, level=1)  # two strokes, as an engraver draws one beam in pieces
    c.beam(b, d, level=1)
    c.tuplet(170, 3, a)  # printed over the first stroke
    c.note(500, 0)
    assert [r[1] for r in _events(c)] == ["1/12", "1/12", "1/12", "1/4"]


def test_tuplet_number_over_too_few_notes_is_flagged():
    c = Cell()
    a = c.note(100, 0)
    b = c.note(200, 1)
    c.beam(a, b, level=1)
    c.tuplet(160, 3, a)
    assert "ambiguous" in _kinds(c)


def test_parenthesised_natural_belongs_to_its_note():
    c = Cell()
    c.clef(10, "g", -2)
    c.add("paren.left", [140, 120, 148, 160])
    c.accidental(150, "natural", 0)
    c.add("paren.right", [168, 120, 176, 160])
    c.note(200, 0)
    entry = _entry(c)
    assert [s["kind"] for s in entry["signs"]] == ["clef"]
    assert entry["events"][0]["notes"][0]["accidental"] == "natural"
    assert not [k for k in _kinds(c) if k == "unattached"]


def test_key_sharp_before_a_chord_with_its_own_natural():
    c = Cell()
    c.clef(10, "g", -2)
    c.accidental(70, "sharp", 8)
    c.accidental(175, "natural", 4)
    c.note(200, [4, 8])
    entry = _entry(c)
    assert [(s["kind"], s["value"]) for s in entry["signs"]][1] == ("key", {"fifths": 1})
    assert [n["accidental"] for n in entry["events"][0]["notes"]] == ["natural", None]


def test_key_accidental_right_before_a_note_at_its_position_is_flagged():
    c = Cell()
    c.clef(10, "g", -2)
    c.accidental(163.6, "sharp", 8)  # 1.02 spaces before the head: either reading fits
    c.note(200, 8)
    assert "ambiguous" in _kinds(c)


def test_signs_before_an_opening_repeat_belong_to_the_bar():
    c = Cell(lead=150)
    c.clef(10, "g", -2)
    c.accidental(60, "sharp", 8)
    c.time(90, 3, 4)
    c.note(300, 0, head="half", dots=1)
    entry = _entry(c)
    assert [s["kind"] for s in entry["signs"]] == ["clef", "key", "time"]
    assert _kinds(c) == []


def test_dotted_whole_rest_is_not_a_whole_bar_rest():
    c = Cell()
    c.time(40, 6, 4)
    c.rest(500, "whole", dots=1)  # fills the 6/4 bar as a dotted whole rest
    (e,) = _entry(c)["events"]
    assert (e["duration"], e["whole_bars"], e["dots"]) == ("3/2", None, 1)


def test_multi_bar_rest_lasts_its_bars():
    c = Cell(count=2)
    c.time(40, 3, 4)
    (e,) = _entry(c)["events"]
    assert (e["duration"], e["whole_bars"]) == ("3/2", 2)
    assert "bar_duration" not in _kinds(c)


def test_an_edited_voice_that_ends_early_is_flagged():
    c = Cell()
    c.time(40, 4, 4)
    c.note(100, 3, head="half")
    c.note(500, 4)
    c.note(700, 3)
    c.note(100, -2, stem="down")
    c.note(300, -3, stem="down")
    c.note(500, -1, stem="down", head="half")
    ev = assemble_page(c.layout(), c.symbols())
    assert "bar_duration" not in _kinds(c, ev)
    last = max(
        (e for e in ev["cells"][0]["events"] if e["voice"] == 2), key=lambda e: Fraction(e["onset"])
    )
    last["duration"] = "1/4"  # a person shortens voice 2 by a beat
    assert "bar_duration" in _kinds(c, ev)


def test_tuplet_repair_search_is_bounded(monkeypatch):
    from scorista.assemble import page

    calls = []
    real = page.schedule
    monkeypatch.setattr(page, "schedule", lambda *a: calls.append(1) or real(*a))
    c = Cell()
    c.time(40, 4, 4)
    for k in range(7):  # seven notes under their own bracketed 4
        x = 120 + 120 * k
        c.note(x, 0)
        c.add("tuplet.bracket", [x - 10, 20, x + 34, 30])
        c.tuplet(x + 12, 4, None)
    assert "unknown" in _kinds(c)
    assert len(calls) < 20


def test_event_marks_must_exist_and_a_missing_position_is_reported(tmp_path):
    layout, symbols = formats.load(PAGE + "layout.json"), formats.load(PAGE + "symbols.json")
    run = tmp_path / "0001"
    run.mkdir()
    for f in ("page.json", "page.png", "layout.json", "symbols.json"):
        shutil.copy(PAGE + f, run / f)
    ev = assemble_page(layout, symbols)
    ev["cells"][0]["events"][0]["notes"][0]["head"] = "m00000000"
    formats.dump(ev, run / "events.json")
    assert any("not marks of symbols.json" in p for p in formats.validate_page_set(run))
    del ev["cells"][0]["events"][0]["notes"][0]["position"]
    formats.dump(ev, run / "events.json")
    problems = formats.validate_file(run / "events.json")
    assert any("no pitch" in p for p in problems)
    assert not any("validator failed" in p for p in problems)


def test_a_stroke_or_head_found_twice_is_read_once():
    c = Cell()
    h = c.note(200, 0, score=0.9)
    c.stroke("stem", (h["xs"] + 1, TOP + 10), (h["xs"] + 1, h["bottom"]), (1, 0))  # again
    c.add("notehead.black", [201, 130, 225, 150], position=0, score=0.4)  # the head again
    c.note(400, 1)
    assert [r[1] for r in _events(c)] == ["1/4", "1/4"]
    assert _kinds(c) == []


def test_two_noteheads_over_each_other_at_two_positions_are_flagged():
    c = Cell()
    c.note(200, 0)
    c.add("notehead.black", [200, 126, 224, 146], position=1)
    assert "ambiguous" in _kinds(c)


# ---- scan readings (milestone M2, real validation pages) -----------------------------------
def test_a_stem_inside_a_wide_notehead_box_still_attaches():
    """On scans the reader's notehead boxes reach past the ink: a stem whose line lies 0.4
    spaces inside the box edge belongs to the head when no stem is nearer."""
    c = Cell()
    h = c.note(200, 0, stem=None)
    c.stroke("stem", (h["x1"] - 8, TOP), (h["x1"] - 8, y_of(0)), (1, 0))
    c.note(400, 1)
    assert [r[1] for r in _events(c)] == ["1/4", "1/4"]
    assert "no_stem" not in _kinds(c)


def test_a_flag_box_reaching_left_of_its_stem_attaches():
    c = Cell()
    h = c.note(200, 0)
    c.add("flag.8th.up", [h["xs"] - 10, TOP, h["xs"] + 14, TOP + 50])
    assert [r[1] for r in _events(c)] == ["1/8"]


def test_two_flags_on_one_stem_are_one_glyph_and_flagged():
    c = Cell()
    h = c.note(200, 0, flag="16th")
    c.add("flag.8th.up", [h["xs"] - 1, TOP + 2, h["xs"] + 15, TOP + 50])
    assert [r[1] for r in _events(c)] == ["1/16"]
    assert "ambiguous" in _kinds(c)


def test_beam_pieces_at_slightly_different_heights_are_one_level():
    c = Cell()
    a, b, d = c.note(100, 0), c.note(200, 1), c.note(300, 2)
    c.stroke("beam", (a["xs"], TOP), (b["xs"], TOP), (0, 5))
    c.stroke("beam", (b["xs"], TOP + 9), (d["xs"], TOP + 9), (0, 5))  # 0.45 spaces lower
    assert [r[1] for r in _events(c)] == ["1/8", "1/8", "1/8"]


def test_beam_levels_a_spacing_apart_are_two_levels():
    c = Cell()
    a, b = c.note(100, 0), c.note(200, 1)
    c.stroke("beam", (a["xs"], TOP), (b["xs"], TOP), (0, 5))
    c.stroke("beam", (a["xs"], TOP + 16), (b["xs"], TOP + 16), (0, 5))  # 0.8 spaces lower
    assert [r[1] for r in _events(c)] == ["1/16", "1/16"]


def test_grace_beams_lie_closer_and_still_count():
    c = Cell()
    a = c.note(100, 3, small=True)
    b = c.note(140, 4, small=True)
    for k in (0, 11):  # 0.55 spaces apart: grace notes at about 70% size
        c.stroke("beam", (a["xs"], TOP + 30 + k), (b["xs"], TOP + 30 + k), (0, 3))
    c.note(200, 2)
    assert [r[1] for r in _events(c)][:2] == ["1/16", "1/16"]


def test_one_accidental_read_twice_counts_once():
    """The reader gives a sharp and a natural for one glyph: the key signature before the
    first note is still read (the higher score wins) and the doubt is flagged."""
    c = Cell()
    c.clef(10, "g", -2)
    for k, x in enumerate((60, 78, 96)):
        c.accidental(x, "flat", (0, 3, -1)[k])
    a = c.accidental(170, "sharp", -2)
    a["score"], a["by"] = 0.8, "model"
    b = c.accidental(170.5, "natural", -2)
    b["score"], b["by"] = 0.4, "model"
    c.note(200, -2)
    entry = _entry(c)
    assert ("key", {"fifths": -3}) in [(s["kind"], s["value"]) for s in entry["signs"]]
    assert entry["events"][0]["notes"][0]["accidental"] == "sharp"
    assert "ambiguous" in _kinds(c) and "unattached" not in _kinds(c)


def test_a_dot_set_well_right_of_its_head_is_read():
    c = Cell()
    c.note(100, 1)  # in a space: the dot at the head's height, 1.4 spaces right of it
    c.add("dot", [100 + 24 + 28 - 4, y_of(1) - 4, 100 + 24 + 28 + 4, y_of(1) + 4])
    c.note(300, 0, flag="8th")
    assert [r[1] for r in _events(c)] == ["3/8", "1/8"]


def _scan_tie(c, a, b):
    """A tie as a box on a scan gives it: from above one head's middle to above the next."""
    ya, yb = min(a["ys"]) - 14, min(b["ys"]) - 14
    return c.curve(((a["x0"] + a["x1"]) / 2, ya), ((b["x0"] + b["x1"]) / 2, yb), -12)


def test_a_curve_hugging_two_adjacent_equal_notes_is_a_tie():
    c = Cell()
    a, b = c.note(100, 0, stem="down"), c.note(300, 0, stem="down")
    _scan_tie(c, a, b)
    assert [r[6] for r in _events(c)] == [[True], [False]]


def test_the_same_curve_over_portato_or_over_a_note_between_is_a_slur():
    c = Cell()
    a, b = c.note(100, 0, stem="down"), c.note(300, 0, stem="down")
    c.glyph("artic.staccato", a, below=True)
    _scan_tie(c, a, b)
    assert [r[6] for r in _events(c)] == [[False], [False]]
    c = Cell()
    a = c.note(100, 0, stem="down")
    c.note(200, 2, stem="down")
    b = c.note(300, 0, stem="down")
    _scan_tie(c, a, b)
    assert [r[6] for r in _events(c)] == [[False], [False], [False]]


def test_review_score_boundaries_and_discarded_duplicate():
    c = Cell()
    c.note(200, 0, score=0.91)
    duplicate = dict(c.marks[0], id="mCopy", score=0.2)
    c.marks.append(duplicate)
    c.note(400, 0, score=0.50)
    c.note(600, 0, score=0.5001)
    c.stray("beam", 700)
    c.marks[-1].update(score=0.35, by="model")
    c.stray("beam", 800)
    c.marks[-1].update(score=0.3501, by="model")
    fl = _flags(c)
    assert [f["marks"] for f in fl if f["kind"] == "weak_notehead"] == [
        [next(m["id"] for m in c.marks if m["score"] == 0.50)]
    ]
    assert [f["marks"] for f in fl if f["kind"] == "weak_beam"] == [[c.marks[-2]["id"]]]


def test_unused_note_mark_keeps_legacy_reason_and_links_only_stems_and_accidentals():
    c = Cell()
    c.note(200, 0)
    for k, x in (("accidental", 350), ("stem", 500), ("dot", 750)):
        c.stray(k, x)
    findings = _flags(c)
    review = {f["marks"][0] for f in findings if f["kind"] == "unused_note_mark"}
    old = {f["marks"][0] for f in findings if f["kind"] == "unattached"}
    assert review == {c.marks[-3]["id"], c.marks[-2]["id"]}
    assert old == {c.marks[-1]["id"]}
    assert all(f["also"] == ["unattached"] for f in findings if f["kind"] == "unused_note_mark")


def test_other_staves_read_the_same_printed_column_at_another_onset():
    c = Cell(staves=3)
    for k in range(3):
        c.on(k)
        c.note(200, 0)
        c.note(400, 0)
    layout, symbols = c.layout(), c.symbols()
    events = assemble_page(layout, symbols)
    edited = events["cells"][0]["events"][1]
    edited["onset"] = "1/8"
    reason = "staff_onset"
    fl = [f for f in _flags(c, events) if f["kind"] == reason]
    assert [(f["cell"], f["marks"]) for f in fl] == [("c1", [edited["notes"][0]["head"]])]
    # One agreeing peer suffices to make the attribution ambiguous.
    events["cells"][2]["events"][1]["onset"] = "1/8"
    assert [f["cell"] for f in _flags(c, events) if f["kind"] == reason] == ["c2"]
    edited["grace"] = True
    assert reason not in _kinds(c, events)


@pytest.mark.parametrize(
    ("meter", "expected"),
    [
        ((4, 4), "This note starts on beat 2½. Other staves place it on beat 2."),
        ((2, 2), "This note starts on beat 1¾. Other staves place it on beat 1½."),
        ((6, 8), "This note starts on beat 2. Other staves place it on beat 1⅔."),
        (
            None,
            "Counting in quarter notes, this note starts on beat 2½. "
            "Other staves place it on beat 2.",
        ),
    ],
)
def test_staff_onset_uses_the_printed_beat(meter, expected):
    c = Cell(staves=3)
    for k in range(3):
        c.on(k)
        if meter:
            c.time(40, *meter)
        c.note(200, 0)
        c.note(400, 0)
    events = assemble_page(c.layout(), c.symbols())
    events["cells"][0]["events"][1]["onset"] = "3/8"
    assert [f["text"] for f in _flags(c, events) if f["kind"] == "staff_onset"] == [expected]


def test_beat_unit_carries_by_part_and_changes_with_the_printed_meter():
    from scorista.checks.rhythm import beat_units
    from scorista.formats.geometry import LayoutIndex

    layout = formats.load(PAGE + "layout.json")
    idx = LayoutIndex(layout)

    def meter(n, d, onset="0"):
        return dict(kind="time", value={"beats": n, "beat_type": d}, onset=onset)

    first, following = [idx.staff_cells[sy["staves"][0]["id"]] for sy in layout["systems"]]
    cells = {
        first[0]: dict(signs=[meter(4, 4)]),
        first[-1]: dict(signs=[meter(6, 8, "1")], length="1"),
        following[1]: dict(signs=[meter(2, 2, "3/8")], length="3/4"),
    }
    units = beat_units(idx, cells)
    assert [units[c] for c in first] == [Fraction(1, 4)] * len(first)
    assert [units[c] for c in following] == [Fraction(3, 8), None, Fraction(1, 2)]
    assert units[idx.staff_cells[layout["systems"][0]["staves"][1]["id"]][0]] is None
