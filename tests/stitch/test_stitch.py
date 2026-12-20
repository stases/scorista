"""The stitcher on the fixture and on copies of it changed one rule at a time: accidentals
that hold to the end of the bar, ties across a barline and a system break, a clef change
inside a bar, a key change, a repeat with first and second endings, a multi-bar rest, an
octave line, a system that hides a staff, and an instrument that transposes.

The input is what a perfect assembler would hand over: the fixture's events with their links
to marks and without written pitch or ties (scripts/score/truth_input.py)."""

import copy
import sys
from fractions import Fraction
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from edits import (  # noqa: E402
    FIXTURE,
    add_mark,
    add_text,
    build,
    drop_staff,
    files,
    mark,
    multirest,
    note_by_id,
    notes,
    staff_of,
    strip,
    truth_input,
)

from scorista import formats  # noqa: E402
from scorista.stitch import StitchError, build_score  # noqa: E402
from scorista.stitch.pitch import Bar, clef_of_mark, diatonic, step_octave  # noqa: E402


# ---- the fixture as it is -------------------------------------------------------------------
@pytest.mark.parametrize("blind", [False, True])
def test_fixture_events_and_state(blind):
    """Every event, pitch and tie of the fixture, and every clef, key and time change, from
    staff positions and marks alone; with `blind` also without the parts and bar numbers of
    the layout."""
    got = build(files(), blind_layout=blind)
    want = formats.load(FIXTURE / "score.json")
    assert [p["id"] for p in got["parts"]] == ["P1", "P2", "P3"]
    assert [p["name"] for p in got["parts"]] == ["Violin", "Viola", "Violoncello"]
    assert [b["number"] for b in got["bars"]] == [b["number"] for b in want["bars"]]
    gm = {(m["part"], m["bar"]): m for m in got["measures"]}
    for m in want["measures"]:
        g = gm[(m["part"], m["bar"])]
        assert strip(g) == strip(m), (m["part"], m["bar"])
        assert g["changes"] == m["changes"], (m["part"], m["bar"])
    assert got["flags"] == []


def test_built_score_validates(tmp_path):
    score = build(files())
    formats.dump(score, tmp_path / "score.json")
    assert formats.validate_file(tmp_path / "score.json") == []
    assert formats.validate_file(FIXTURE / "score.json") == []  # without the M2 fields
    score["measures"][0]["events"][0]["notes"][0]["tie_to"] = "n999"
    score["measures"][0]["events"][0]["notes"][0]["tie"] = True
    formats.dump(score, tmp_path / "bad.json")
    assert any("tie_to" in p for p in formats.validate_file(tmp_path / "bad.json"))


def test_same_result_after_relabelling_marks():
    f = files()
    base = build(f)
    f["symbols"], f["truth"] = formats.relabel_marks(f["symbols"], f["truth"], seed=5)
    again = build(f)
    assert [strip(m) for m in again["measures"]] == [strip(m) for m in base["measures"]]
    assert again["spans"] == base["spans"]


def test_accidental_holds_to_the_end_of_the_bar():
    """The viola's printed natural in bar 5 holds for the next F of the bar; the barline
    cancels it and the key's F sharp is back in bar 6."""
    score = build(files())
    assert [n[1:3] for n in notes(score, "P2", 4)] == [("D", 0), ("F", 0), ("F", 0)]
    assert notes(score, "P2", 4)[1][0] == "1/4"
    assert notes(score, "P2", 5)[0][1:3] == ("F", 1)
    accidentals = [
        n["accidental"]
        for m in score["measures"]
        if (m["part"], m["bar"]) == ("P2", 4)
        for e in m["events"]
        for n in e["notes"]
    ]
    assert accidentals == [None, "natural", None]


def test_ties_across_a_barline_and_a_system_break():
    """The cello's E2 across a barline, its D4 across the system break, and the violin's B4
    across the break next to a slur that leaves the staff with it."""
    score = build(files())
    ties = {
        note_by_id(score, n["id"])[:2] + note_by_id(score, n["id"])[3:]: note_by_id(
            score, n["tie_to"]
        )
        for m in score["measures"]
        for e in m["events"]
        for n in e["notes"]
        if n["tie"]
    }
    assert ties == {
        ("P1", 2, "B", 4): ("P1", 3, "0", "B", 4),
        ("P3", 2, "D", 4): ("P3", 3, "0", "D", 4),
        ("P3", 4, "E", 2): ("P3", 5, "0", "E", 2),
    }
    slurs = [s for s in score["spans"] if s["kind"] == "slur"]
    assert len(slurs) == 1
    assert note_by_id(score, slurs[0]["start"]["note"])[:4] == ("P1", 2, "1/2", "G")
    assert note_by_id(score, slurs[0]["end"]["note"])[:2] == ("P1", 3)


@pytest.mark.parametrize("with_symbols", [True, False])
def test_ambiguous_continuation_points_to_the_bar_starting_the_tie(with_symbols):
    f = files()
    layout, events, text, symbols = truth_input.prepare(*(f[k] for k in truth_input.FILES))
    # Two indistinguishable left ends for the cello's D4 on the second system.
    if with_symbols:
        left = next(
            m
            for m in symbols["marks"]
            if m["cls"] == "curve" and m["staff"] == "st6" and "left" in m["open"]
        )
        symbols["marks"].append({**left, "id": "mAgain"})
    else:
        spans = next(c["spans"] for c in events["cells"] if c["cell"] == "c16")
        left = next(s for s in spans if "left" in s["open"])
        spans.append({**left, "mark": "mAgain"})
        symbols = None
    score = build_score([(layout, events, text, symbols)])
    ambiguous = [f for f in score["flags"] if "several plausible" in f["detail"]]
    assert [(f["part"], f["bar"]) for f in ambiguous] == [("P3", 2)]


def test_tie_carries_its_alteration_across_the_barline():
    bar = Bar(0)
    assert bar.alter(31, 1, None) == 1  # F sharp printed
    assert bar.alter(31, None, None) == 1  # held to the end of the bar
    assert bar.alter(38, None, None) == 0  # another octave is not altered
    nxt = Bar(0)
    assert nxt.alter(31, None, 1) == 1  # tied over the barline: keeps the sharp
    assert nxt.alter(31, None, None) == 0  # but does not set it for the bar


def test_clef_change_inside_a_bar():
    """The cello's bar 2 changes to the tenor clef on its second beat (drawn with the smaller
    change glyph); the notes after it are read in that clef."""
    score = build(files())
    m = next(m for m in score["measures"] if (m["part"], m["bar"]) == ("P3", 1))
    assert m["changes"] == [
        {"onset": "1/4", "kind": "clef", "value": {"sign": "C", "line": 4, "octave": 0}}
    ]
    assert [n[1:4] for n in notes(score, "P3", 1)] == [("G", 0, 2), ("D", 0, 4), ("E", 0, 4)]


def test_octave_clefs():
    treble_8vb = clef_of_mark("clef.g.8vb", -2)
    assert treble_8vb == {"sign": "G", "line": 2, "octave": -1}
    assert step_octave(diatonic(treble_8vb, -2)) == ("G", 3)
    assert step_octave(diatonic(clef_of_mark("clef.c.change", 2), 2)) == ("C", 4)
    with pytest.raises(StitchError):
        clef_of_mark("clef.percussion", 0)


def test_key_change_at_a_system_start():
    """Without the key signature at the start of system 2 the key is C from bar 4: every part
    states the change, and the F sharps of system 2 become F naturals."""
    f = files()
    for st in f["layout"]["systems"][1]["staves"]:
        sharp = mark(f, "accidental.sharp", st["id"])
        f["symbols"]["marks"].remove(sharp)
        del f["truth"]["marks"][sharp["id"]]
    score = build(f)
    for part in ("P1", "P2", "P3"):
        m = next(m for m in score["measures"] if (m["part"], m["bar"]) == (part, 3))
        assert {"onset": "0", "kind": "key", "value": {"fifths": 0}} in m["changes"]
    assert ("3/8", "F", 0, 5, False) in notes(score, "P1", 3)
    assert notes(score, "P2", 5)[0][1:3] == ("F", 0)
    assert notes(score, "P1", 2)[1][1:3] == ("F", 1)  # system 1 keeps its key


def test_repeat_with_first_and_second_endings():
    """A repeat sign opens bar 2, bar 5 is the first ending and ends with a backward repeat,
    bar 6 is the second ending."""
    f = files()
    idx = formats.LayoutIndex(f["layout"])
    idx.barlines["b2"]["kind"] = "repeat_start"
    idx.barlines["b7"]["kind"] = "repeat_end"
    top = staff_of(f, 1, 0)
    y = top["lines"][0][0][1] - 3 * top["staff_space"]
    for label, (b0, b1) in (("1.", ("b6", "b7")), ("2.", ("b7", "b8"))):
        x0, x1 = idx.crossing_x(b0, top["id"]), idx.crossing_x(b1, top["id"])
        m = add_mark(f, "ending.bracket", top["id"], [x0 + 2, y, x1 - 2, y + 40])
        add_text(f, "other", label, [x0 + 10, y + 8, x0 + 40, y + 38], m["cell"])
    score = build(f)
    assert score["endings"] == [
        {"numbers": [1], "text": "1.", "first": 4, "last": 4},
        {"numbers": [2], "text": "2.", "first": 5, "last": 5},
    ]
    assert [b["repeat_start"] for b in score["bars"]] == [False, True, False, False, False, False]
    assert [b["right"] for b in score["bars"]] == ["single"] * 4 + ["repeat_end", "final"]


@pytest.mark.parametrize("blind", [False, True])
def test_multibar_rest(blind):
    """Expanded into two whole-bar rests; the count comes from the layout, or from the
    printed number when the layout does not know it."""
    f = files()
    multirest(f)
    score = build(f, blind_layout=blind)
    ms = {(m["part"], m["bar"]): m for m in score["measures"]}
    for bar, count in ((0, 2), (1, None)):
        m = ms[("P3", bar)]
        assert m["multirest"] == count
        assert [(e["kind"], e["onset"], e["duration"]) for e in m["events"]] == [
            ("rest", "0", "3/4")
        ]
    # the tenor clef of bar 2 went with its notes: bar 3 is read in the bass clef
    first = ms[("P3", 2)]["events"][0]["notes"][0]
    assert (first["step"], first["octave"]) == ("A", 3)
    assert [b["number"] for b in score["bars"]] == ["1", "2", "3", "4", "5", "6"]


def test_number_above_notes_never_inserts_an_extra_rest():
    f = files()
    before = build(f, blind_layout=True)
    v = staff_of(f, 0, 0)
    top = v["lines"][0][0][1]
    h = mark(f, "notehead.black", v["id"])
    x = h["box"][0]
    digit = add_mark(f, "timesig.2", v["id"], [x, top - 60, x + 20, top - 20])
    assert digit["cell"] == h["cell"]
    score = build(f, blind_layout=True)
    assert score["bars"] == before["bars"]
    assert score["measures"] == before["measures"]
    assert not any(f["kind"] == "multi-bar rest" for f in score["flags"])


def test_octave_line():
    """An 8va line over the violin's first bar: the written pitches stay, the line becomes
    a span over the bar."""
    f = files()
    violin = staff_of(f, 0, 0)
    idx = formats.LayoutIndex(f["layout"])
    x0, x1 = idx.cell_x_range("c1")
    first = min(
        m["box"][0]
        for m in f["symbols"]["marks"]
        if m["cls"] == "notehead.black" and m["staff"] == violin["id"]
    )
    y = violin["lines"][0][0][1] - 4 * violin["staff_space"]
    add_mark(f, "octave.8", violin["id"], [first - 5, y, first + 15, y + 25])
    add_mark(f, "octave.line", violin["id"], [first + 18, y, x1 - 10, y + 30])
    score = build(f)
    assert notes(score, "P1", 0)[0][1:4] == ("D", 0, 5)
    span = next(s for s in score["spans"] if s["kind"] == "8va")
    assert (span["start"], span["end"]) == (
        {"bar": 0, "onset": "0", "note": None},
        {"bar": 0, "onset": "3/4", "note": None},
    )


@pytest.mark.parametrize("blind", [False, True])
def test_system_that_hides_a_staff(blind):
    """System 2 leaves out the cello. Without part ids in the layout, the two staves left
    are matched to parts by their clefs (treble, alto) against each part's clef; the cello's
    bars there are whole-bar rests, and its tie into system 2 is left unresolved."""
    f = files()
    drop_staff(f, staff_of(f, 1, 2)["id"])
    score = build(f, blind_layout=blind)
    want = formats.load(FIXTURE / "score.json")
    wm = {(m["part"], m["bar"]): m for m in want["measures"]}
    for m in score["measures"]:
        if m["part"] == "P3" and m["bar"] >= 3:
            assert [(e["kind"], e["duration"], e["visible"]) for e in m["events"]] == [
                ("rest", "3/4", True)
            ]
        elif (m["part"], m["bar"]) != ("P3", 2):
            assert strip(m) == strip(wm[(m["part"], m["bar"])]), (m["part"], m["bar"])
    assert not any(f["kind"] == "parts" for f in score["flags"])
    assert any(f["kind"] == "curve" and f["part"] == "P3" for f in score["flags"])


def test_uncertain_rows_are_flagged():
    """With the cello hidden and no clef or name to tell the two staves left apart, the
    mapping is a guess and says so."""
    f = files()
    drop_staff(f, staff_of(f, 1, 2)["id"])
    for st in f["layout"]["systems"][1]["staves"]:
        clef = mark(f, f"clef.{'g' if st is staff_of(f, 1, 0) else 'c'}", st["id"])
        clef["cls"] = "clef.c"
        clef["position"] = 0
    score = build(f, blind_layout=True)
    assert any(x["kind"] == "parts" for x in score["flags"])


def test_transposing_instrument_is_flagged():
    f = files()
    block = next(t for t in f["layout"]["text_blocks"] if t["role"] == "instrument_name")
    entry = next(b for b in f["text"]["blocks"] if b["block"] == block["id"])
    entry["string"] = "Clarinet in B flat"
    score = build(f, blind_layout=True)
    assert [x["part"] for x in score["flags"] if x["kind"] == "transposition"] == ["P1"]


def test_note_without_notehead_or_pitch_is_left_out_and_flagged():
    f = files()
    pages = [truth_input.prepare(*(f[k] for k in truth_input.FILES))]
    event = pages[0][1]["cells"][0]["events"][0]
    event["notes"][0]["head"] = event["notes"][0]["position"] = None
    score = build_score(copy.deepcopy(pages), "trio")
    first = score["measures"][0]["events"][0]
    assert (first["kind"], first["notes"]) == ("rest", [])
    assert any(x["kind"] == "note" for x in score["flags"])


def test_fractions_stay_exact():
    score = build(files())
    onsets = [Fraction(e["onset"]) for m in score["measures"] for e in m["events"]]
    assert Fraction(7, 16) in onsets


def test_predicted_layout_without_text():
    """A predicted page: no parts, bar numbers or indices in the layout, and no text. Rows
    become parts in order, bars are counted from 1 with a flag, and system 2 starts with a
    system break."""
    f = files()
    page = truth_input.prepare(*(f[k] for k in truth_input.FILES), blind_layout=True)
    score = build_score([(page[0], page[1], None, page[3])], "trio")
    assert score["parts"] == [{"id": f"P{k}", "name": None, "staves": 1} for k in (1, 2, 3)]
    assert [b["number"] for b in score["bars"]] == ["1", "2", "3", "4", "5", "6"]
    assert [b["break"] for b in score["bars"]] == [None, None, None, "system", None, None]
    assert [x["kind"] for x in score["flags"]] == ["bar numbers"]
    assert all(m["directions"] == [] for m in score["measures"])


def test_page_from_the_middle_of_a_score():
    """Without a time signature on the pages (a bundle that starts mid-piece) the clefs and
    keys printed at each system start still give the pitches; the time is assumed and
    flagged."""
    f = files()
    for m in [m for m in f["symbols"]["marks"] if m["cls"].startswith("timesig")]:
        f["symbols"]["marks"].remove(m)
        del f["truth"]["marks"][m["id"]]
    score = build(f)
    assert [x["kind"] for x in score["flags"]] == ["time"]
    assert notes(score, "P1", 0)[0][1:4] == ("D", 0, 5)


@pytest.mark.parametrize("blind", [False, True])
def test_from_events_alone(blind):
    """Pages given as (layout, events, text): signs, staff positions, printed accidentals
    and curve spans as the assembler writes them. Pitches, ties and every clef, key and time
    change come out as from the marks; hairpins are not read, which a flag says."""
    pages = truth_input.score_input(FIXTURE, symbols=False, blind_layout=blind)
    assert all(len(p) == 3 for p in pages)
    got = build_score(pages, "trio")
    want = formats.load(FIXTURE / "score.json")
    gm = {(m["part"], m["bar"]): m for m in got["measures"]}
    for m in want["measures"]:
        assert strip(gm[(m["part"], m["bar"])]) == strip(m), (m["part"], m["bar"])
        assert gm[(m["part"], m["bar"])]["changes"] == m["changes"]
    assert [s["kind"] for s in got["spans"]] == ["slur"]
    assert [x["kind"] for x in got["flags"]] == ["no symbols"]
