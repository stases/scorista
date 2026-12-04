"""A reference reconstruction of the fixture's events from layout.json and symbols.json alone.

The page image and truth.json are withheld: the test copies only the two public files into
a fresh folder and reads them through `load_stage_inputs(folder, "assembler")`. A simple
rule-based reader then rebuilds, per cell, every event's onset, duration, pitch (step,
alteration, octave), chord notes, ties and articulations, and compares them with the
ground-truth events.json. If the public files lose information an assembler needs, or a
leak lets the round trip pass without it, this test is the one that fails.

What the reference does not attempt: cells where one staff holds two voices (two stems on
one column of noteheads; in the fixture, the viola's bar 2), tuplets, grace notes, whole-bar
rests, cross-staff notes and octave lines; none of these except the two voices occurs in
the fixture. Voices are not compared (every attempted cell has one voice).
"""

import shutil
from fractions import Fraction
from pathlib import Path

from scorista import formats
from scorista.formats import geometry as geo
from scorista.formats.schema import LAYOUT, SYMBOLS, family

FIXTURE = Path(__file__).parents[1] / "data" / "fixtures" / "trio"
PAGE = FIXTURE / "pages" / "0001"
STEPS = "CDEFGAB"
CLEF_REF = {"g": ("G", 4), "f": ("F", 3), "c": ("C", 4)}  # pitch on the clef's reference line
ALTER = {"sharp": 1, "flat": -1, "natural": 0, "doublesharp": 2, "doubleflat": -2}
BASE = {"black": Fraction(1, 4), "half": Fraction(1, 2), "whole": Fraction(1)}
REST = {"whole": 1, "half": 2, "quarter": 4, "8th": 8, "16th": 16, "32nd": 32}
SHARPS, FLATS = "FCGDAEB", "BEADGCF"


def _centre(m):
    b = m["box"]
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _pitch(clef, position):
    """(step, octave) of a staff position under a clef mark (class and position)."""
    parts = clef["cls"].split(".")
    step, octave = CLEF_REF[parts[1]]
    d = octave * 7 + STEPS.index(step) + position - clef["position"]
    d += {"8vb": -7, "8va": 7}.get(parts[2] if len(parts) > 2 else "", 0)
    return STEPS[d % 7], d // 7


def reconstruct(layout, symbols):
    """Events per cell id, as (onset, duration, kind, notes, articulations) tuples, and the
    cells not attempted with the reason."""
    idx = formats.LayoutIndex(layout)
    marks = symbols["marks"]
    on = {}
    for m in marks:
        on.setdefault(m["staff"], []).append(m)
    events, skipped, heads_pitch = {}, {}, {}
    for system in layout["systems"]:
        for staff in system["staves"]:
            row = sorted(on.get(staff["id"], []), key=lambda m: geo.anchor(m)[0])
            ss = staff["staff_space"]
            clefs = [m for m in row if family(m["cls"]) == "clef" and m["cell"] is not None]
            firsts = [m for m in row if family(m["cls"]) in ("notehead", "rest", "timesig")]
            start_x = min(geo.anchor(m)[0] for m in firsts)
            key = [
                m for m in row if family(m["cls"]) == "accidental" and geo.anchor(m)[0] < start_x
            ]
            key_alter = {}
            for a in key:
                clef = max(
                    (c for c in clefs if c["box"][0] < a["box"][0]), key=lambda c: c["box"][0]
                )
                key_alter[_pitch(clef, a["position"])[0]] = ALTER[a["cls"].split(".")[1]]
            for cid in idx.staff_cells[staff["id"]]:
                cell = [m for m in row if m["cell"] == cid]
                heads = [m for m in cell if family(m["cls"]) == "notehead"]
                stems = [m for m in cell if m["cls"] == "stem"]
                groups = {}
                for h in heads:
                    x0, y0, x1, y1 = h["box"]
                    near = [
                        s
                        for s in stems
                        if x0 - 1.5 <= s["geometry"]["segments"][0][0][0] <= x1 + 1.5
                        and s["box"][1] - ss <= (y0 + y1) / 2 <= s["box"][3] + ss
                    ]
                    stem = min(near, key=lambda s: abs(_centre(s)[1] - (y0 + y1) / 2), default=None)
                    groups.setdefault(stem["id"] if stem else h["id"], []).append(h)
                # two stems on one column of heads: two voices on this staff
                cols = sorted(
                    (min(h["box"][0] for h in g), max(h["box"][2] for h in g))
                    for g in groups.values()
                )
                if any(b[0] < a[1] for a, b in zip(cols, cols[1:], strict=False)):
                    skipped[cid] = "two voices on one staff"
                    continue
                accid = [m for m in cell if family(m["cls"]) == "accidental" and m not in key]
                memory = {}
                items = [("rest", [m]) for m in cell if family(m["cls"]) == "rest"]
                items += [("note", g) for g in groups.values()]
                items.sort(key=lambda it: min(m["box"][0] for m in it[1]))
                onset, out = Fraction(0), []
                for kind, group in items:
                    if kind == "rest":
                        dur = Fraction(1, REST[group[0]["cls"].split(".")[1]])
                        out.append((onset, dur, "rest", (), ()))
                        onset += dur
                        continue
                    stem = next(
                        (s for s in stems if s["id"] in groups and groups[s["id"]] is group), None
                    )
                    dur = BASE[group[0]["cls"].split(".")[1]]
                    if stem is not None:
                        sx = stem["geometry"]["segments"][0][0][0]
                        beams = [
                            b
                            for b in marks
                            if b["cls"] == "beam"
                            and b["box"][0] - 1.5 <= sx <= b["box"][2] + 1.5
                            and stem["box"][1] - ss / 2 <= b["box"][1] <= stem["box"][3] + ss / 2
                        ]
                        flags = [
                            f
                            for f in cell
                            if family(f["cls"]) == "flag" and abs(f["box"][0] - sx) < 3
                        ]
                        dur /= 2 ** (
                            len(beams) + sum(int(f["cls"].split(".")[1][:-2]) // 8 for f in flags)
                        )
                    dots = [
                        d
                        for d in cell
                        if d["cls"] == "dot"
                        and any(
                            h["box"][2] < _centre(d)[0] < h["box"][2] + 2 * ss
                            and abs(_centre(d)[1] - _centre(h)[1]) < 0.75 * ss
                            for h in group
                        )
                    ]
                    if dots:
                        dur *= Fraction(3, 2)
                    notes = []
                    for h in group:
                        clef = max(
                            (c for c in clefs if c["box"][0] < h["box"][0]),
                            key=lambda c: c["box"][0],
                        )
                        step, octave = _pitch(clef, h["position"])
                        a = next(
                            (
                                a
                                for a in accid
                                if a["position"] == h["position"]
                                and 0 <= h["box"][0] - a["box"][2] < 1.5 * ss
                            ),
                            None,
                        )
                        if a is not None:
                            memory[(step, octave)] = ALTER[a["cls"].split(".")[1]]
                        alter = memory.get((step, octave), key_alter.get(step, 0))
                        heads_pitch[h["id"]] = (step, alter, octave)
                        notes.append(h)
                    arts = sorted(
                        {
                            m["cls"].split(".")[1]
                            for m in cell
                            if family(m["cls"]) == "artic"
                            and any(
                                h["box"][0] - ss <= _centre(m)[0] <= h["box"][2] + ss
                                and abs(_centre(m)[1] - _centre(h)[1]) < 2.5 * ss
                                for h in group
                            )
                        }
                    )
                    out.append((onset, dur, "note", notes, tuple(arts)))
                    onset += dur
                events[cid] = out
    ties = _ties(layout, idx, marks, heads_pitch)
    result = {}
    for cid, out in events.items():
        rows = []
        for onset, dur, kind, notes, arts in out:
            ns = tuple(
                sorted((*heads_pitch[h["id"]], h["id"] in ties) for h in notes) if notes else ()
            )
            ns = tuple(sorted(ns, key=lambda n: (n[2] * 7 + STEPS.index(n[0]), n[1])))
            rows.append((str(onset), str(dur), kind, ns, arts))
        result[cid] = rows
    return result, skipped


def _ties(layout, idx, marks, pitch):
    """Heads that start a tie: a curve between two heads of the same pitch, or an open curve
    whose continuation on the next system ends at a head of the same pitch."""
    heads = [m for m in marks if family(m["cls"]) == "notehead" and m["id"] in pitch]

    def head_at(staff, x, y, side):
        near = [
            h
            for h in heads
            if h["staff"] == staff
            and abs(_centre(h)[1] - y) < 2 * idx.staves[staff]["staff_space"]
            and (h["box"][0] <= x + 4 if side == "left" else h["box"][2] >= x - 4)
        ]
        return min(
            near, key=lambda h: abs(_centre(h)[0] - x) + abs(_centre(h)[1] - y), default=None
        )

    systems = [s["id"] for s in layout["systems"]]
    starts = set()
    curves = [m for m in marks if m["cls"] == "curve"]
    for c in curves:
        p0, p3 = c["geometry"]["points"][0], c["geometry"]["points"][3]
        a = head_at(c["staff"], p0[0], p0[1], "left") if "left" not in c["open"] else None
        if a is None:
            continue
        if "right" not in c["open"]:
            b = head_at(c["staff"], p3[0], p3[1], "right")
            if b is not None and pitch[b["id"]] == pitch[a["id"]]:
                starts.add(a["id"])
            continue
        # continued on the next system: the left-open curves on the same part's staff there
        s = systems.index(idx.staff_system[c["staff"]])
        part = idx.staves[c["staff"]]["part"]
        if s + 1 == len(systems):
            continue  # continues on the next page: unresolved here
        nxt = next(
            (st["id"] for st in layout["systems"][s + 1]["staves"] if st["part"] == part), None
        )
        for d in curves:
            if d["staff"] == nxt and "left" in d["open"]:
                q = d["geometry"]["points"][3]
                b = head_at(nxt, q[0], q[1], "right")
                if b is not None and pitch[b["id"]] == pitch[a["id"]]:
                    starts.add(a["id"])
    return starts


def _expected(events):
    out = {}
    for c in events["cells"]:
        out[c["cell"]] = [
            (
                e["onset"],
                e["duration"],
                e["kind"],
                tuple((n["step"], n["alter"], n["octave"], n["tie"]) for n in e["notes"]),
                tuple(e["articulations"]),
            )
            for e in c["events"]
        ]
    return out


def _public_copy(tmp_path, symbols=None) -> dict:
    """Only layout.json and symbols.json, read as the assembler may read them."""
    out = tmp_path / "public"
    out.mkdir(parents=True)
    shutil.copy(PAGE / "layout.json", out / "layout.json")
    if symbols is None:
        shutil.copy(PAGE / "symbols.json", out / "symbols.json")
    else:
        formats.dump(symbols, out / "symbols.json")
    files = formats.load_stage_inputs(out, "assembler")
    assert set(files) == {LAYOUT, SYMBOLS}
    return files


def _two_voice_cells(layout):
    idx = formats.LayoutIndex(layout)
    return {
        c["id"]
        for c in layout["cells"]
        if idx.staves[c["staff"]]["part"] == "P2" and c["bar"]["index"] == 1
    }


def test_events_rebuilt_from_public_files(tmp_path):
    files = _public_copy(tmp_path)
    got, skipped = reconstruct(files[LAYOUT], files[SYMBOLS])
    want = _expected(formats.load(PAGE / "events.json"))
    assert set(skipped) == _two_voice_cells(files[LAYOUT]), skipped
    assert set(got) | set(skipped) == set(want)
    for cid, rows in got.items():
        assert rows == want[cid], cid
    # it covers the hard cases: partial beams, the chord, ties across the break and a barline
    flat = [r for rows in got.values() for r in rows]
    assert [r[1] for r in flat].count("1/16") == 2 and "1/8" in [r[1] for r in flat]
    assert sum(1 for r in flat for n in r[3] if n[3]) == 3  # B4 and D4 over the break, E2
    assert any(len(r[3]) == 3 for r in flat)  # the chord
    assert any(r[4] == ("staccato",) for r in flat)


def test_rebuild_ignores_ids_and_order(tmp_path):
    files = _public_copy(tmp_path)
    base, _ = reconstruct(files[LAYOUT], files[SYMBOLS])
    shuffled = formats.relabel_marks(files[SYMBOLS], seed=11)
    again, _ = reconstruct(files[LAYOUT], _public_copy(tmp_path / "b", shuffled)[SYMBOLS])
    assert again == base


def test_stage_inputs_never_open_truth(tmp_path):
    out = tmp_path / "all"
    shutil.copytree(PAGE, out)
    for stage in (
        "layout",
        "cutter",
        "reader",
        "text",
        "assembler",
        "stitcher",
        "checks",
        "exporter",
        "viewer",
    ):
        assert "scorista-truth" not in formats.load_stage_inputs(out, stage)
    for stage in ("evaluator", "viewer_ground_truth"):
        assert "scorista-truth" in formats.load_stage_inputs(out, stage)
