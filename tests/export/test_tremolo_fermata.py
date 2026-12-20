"""Tremolos and fermatas from the assembler's events through the score model (score.json) to
MusicXML, and into the editor's excerpts, which use the same writer.

A single tremolo is written as strokes on its note. The two notes of a fingered tremolo each
last half their printed value (the assembler's reading); MusicXML 4.0 writes them with the
printed type, the duration as played and a 2:1 time modification (times any tuplet's), and
no tuplet bracket. Every export is checked against the MusicXML 4.0 schema and Verovio's
note counts, and read back by the independent reader of `scorista.eval`, so that onsets,
durations, pitches and ties stay exactly those of the score model."""

import copy
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path

import pytest
from lxml import etree

from scorista import formats
from scorista.assemble import assemble_page
from scorista.eval.musicxml_events import compare, source_events, stage_events
from scorista.export import musicxml
from scorista.export.excerpt import excerpt
from scorista.export.musicxml import fingered
from scorista.formats.schema import SCORE_EVENT
from scorista.stitch import build_score
from tests.assemble.test_assemble import Cell

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests/stitch"), str(ROOT / "scripts/score")]
import checks  # noqa: E402
from mini import TREBLE, note, page, rest, span, time  # noqa: E402

START, STOP = {"type": "start", "strokes": 2}, {"type": "stop", "strokes": 2}


def assert_sound(score: dict, xml: str, split: bool = False) -> None:
    """Schema, Verovio's bars and notes, and the events read back equal to the score model's
    (onset, duration, pitch, tie, articulations). With `split`, a duration the writer splits
    into tied pieces is joined again when read back (Verovio counts every piece)."""
    assert checks.xsd_problems(xml) == []
    got = source_events(etree.fromstring(xml.encode()))
    if split:
        got = {key: _join_ties(events) for key, events in got.items()}
    else:
        assert checks.verovio_counts(xml) == checks.score_counts(score)
    counts, examples = Counter(), {}
    compare(stage_events(score), got, "export", counts, examples)
    assert set(counts) == {"events compared"}, examples


def _join_ties(events: list) -> list:
    """Read-back events with each note tied on to the same pitches right after it joined."""
    out = []
    for e in events:
        last = next((x for x in reversed(out) if x["voice"] == e["voice"]), None)
        if (
            last is not None
            and not (e["grace"] or last["grace"])
            and e["kind"] == last["kind"] == "note"
            and all(n[3] for n in last["notes"])
            and [n[:3] for n in last["notes"]] == [n[:3] for n in e["notes"]]
            and last["onset"] + last["duration"] == e["onset"]
        ):
            last["duration"] += e["duration"]
            last["notes"] = e["notes"]  # tied on as its last piece is
            continue
        out.append(e)
    return out


def rows(xml: str) -> list:
    """(type, dots, duration played, time modification, tremolos, fermatas) of every note."""
    root = etree.fromstring(xml.encode())
    divisions = int(root.findtext(".//divisions"))
    out = []
    for n in root.iter("note"):
        tm = n.find("time-modification")
        ticks = n.findtext("duration")
        out.append(
            (
                n.findtext("type"),
                len(n.findall("dot")),
                None if ticks is None else str(Fraction(int(ticks), 4 * divisions)),
                None if tm is None else (tm.findtext("actual-notes"), tm.findtext("normal-notes")),
                [(t.get("type"), t.text) for t in n.iterfind("notations/ornaments/tremolo")],
                len(n.findall("notations/fermata")),
            )
        )
    return out


def export_flags(score: dict) -> list:
    return [f["detail"] for f in score["flags"] if f["kind"] == "export"]


def signed(event: dict, tremolo=None, notations=()) -> dict:
    """An events.json event with the assembler's sign fields."""
    return event | {"tremolo": tremolo, "notations": list(notations)}


def bar(events: list, beats=4, beat_type=4, spans=()) -> dict:
    """The score of one treble-clef bar from events.json events (no symbols)."""
    cell = dict(signs=[TREBLE, time(beats, beat_type)], events=events, spans=list(spans))
    return build_score([page([[dict(cells=[cell])]])])


def score_events(score: dict) -> list:
    return [e for m in score["measures"] for e in m["events"]]


# ---- from marks: the assembler, the stitcher and the writer ----------------------------------
def assembled_bar():
    """One 4/4 bar the assembler reads from marks: two half notes joined by two tremolo beams
    (a fingered tremolo, in the time of one half note), a quarter note with three strokes on
    its stem, and a quarter rest under a fermata."""
    c = Cell()
    c.clef(10, "g", -2)
    c.time(60, 4, 4)
    a = c.note(200, 0, head="half")
    b = c.note(420, 2, head="half")
    c.tremolo_beam(a, b)
    c.stroke("beam.tremolo", (a["x1"] + 10, 105), (b["x0"] - 10, 95), (0, 4))
    s = c.note(640, 0)
    c.glyph("tremolo.3", s, on_stem=True)
    r = c.rest(840, "quarter")
    c.glyph("fermata.above", r)
    layout, symbols = c.layout(), c.symbols()
    return layout, assemble_page(layout, symbols), symbols


def test_assembled_signs_reach_the_score_and_musicxml(tmp_path):
    layout, events, symbols = assembled_bar()
    (cell,) = events["cells"]
    read = [(e["onset"], e["duration"], e["tremolo"], e["notations"]) for e in cell["events"]]
    assert read == [
        ("0", "1/4", START, []),
        ("1/4", "1/4", STOP, []),
        ("1/2", "1/4", {"type": "single", "strokes": 3}, []),
        ("3/4", "1/4", None, ["fermata"]),
    ]
    score = build_score([(layout, events, None, symbols)])
    (m,) = score["measures"]
    got = [(e["onset"], e["duration"], e.get("tremolo"), e.get("notations")) for e in m["events"]]
    assert got == [
        ("0", "1/4", START, None),
        ("1/4", "1/4", STOP, None),
        ("1/2", "1/4", {"type": "single", "strokes": 3}, None),
        ("3/4", "1/4", None, ["fermata"]),
    ]
    times = [c["value"] for c in m["changes"] if c["kind"] == "time"]
    assert times == [{"beats": 4, "beat_type": 4}]
    assert not [f for f in score["flags"] if f["kind"] in ("tremolo", "bar length", "duration")]
    assert score["version"] == 2
    formats.dump(score, tmp_path / "score.json")
    assert formats.validate_file(tmp_path / "score.json") == []

    xml = musicxml(score)
    assert_sound(score, xml)
    assert rows(xml) == [
        ("half", 0, "1/4", ("2", "1"), [("start", "2")], 0),
        ("half", 0, "1/4", ("2", "1"), [("stop", "2")], 0),
        ("quarter", 0, "1/4", None, [("single", "3")], 0),
        ("quarter", 0, "1/4", None, [], 1),
    ]
    root = etree.fromstring(xml.encode())
    assert root.find(".//tuplet") is None  # the 2:1 of a fingered tremolo prints no bracket
    assert export_flags(score) == []


def test_verovio_engraves_the_tremolos_and_the_fermata():
    import verovio

    layout, events, symbols = assembled_bar()
    xml = musicxml(build_score([(layout, events, None, symbols)]))
    tk = verovio.toolkit()
    assert tk.loadData(xml)
    mei = etree.fromstring(tk.getMEI().encode())
    names = Counter(etree.QName(el).localname for el in mei.iter() if isinstance(el.tag, str))
    assert (names["fTrem"], names["bTrem"], names["fermata"]) == (1, 1, 1)


def test_excerpt_writes_the_same_notes_as_the_full_export():
    layout, events, symbols = assembled_bar()
    score = build_score([(layout, events, None, symbols)])
    full = etree.fromstring(musicxml(score).encode()).findall(".//note")
    xml, order = excerpt(score, "P1", 0, 0)
    assert checks.xsd_problems(xml) == []
    clip = etree.fromstring(xml.encode()).findall(".//note")
    assert len(clip) == len(order) == len(full) == 4
    for n, full_note in zip(clip, full, strict=True):
        del n.attrib["id"]
        n.tail = full_note.tail
        assert etree.tostring(n) == etree.tostring(full_note)


def test_assembled_events_without_signs_add_no_fields():
    layout, events, symbols = assembled_bar()
    plain = copy.deepcopy(events)
    for e in plain["cells"][0]["events"]:
        e["tremolo"], e["notations"] = None, []
    score = build_score([(layout, plain, None, symbols)])
    assert score["version"] == 1
    assert all("tremolo" not in e and "notations" not in e for e in score_events(score))


# ---- the score model's events to MusicXML ---------------------------------------------------
def test_notes_without_signs_are_written_as_before():
    events = [
        note("a", 0, "1/4", 0),
        signed(note("b", "1/4", "1/4", 0), START),
        signed(note("c", "1/2", "1/4", 2), STOP),
        note("d", "3/4", "1/4", 0),
    ]
    plain = [{k: v for k, v in e.items() if k not in ("tremolo", "notations")} for e in events]
    with_signs, without = bar(events), bar(plain)
    assert [e.get("tremolo") for e in score_events(with_signs)] == [None, START, STOP, None]
    assert all("tremolo" not in e and "notations" not in e for e in score_events(without))
    xa, xb = musicxml(with_signs), musicxml(without)
    assert_sound(with_signs, xa)
    ta, tb = etree.fromstring(xa.encode()), etree.fromstring(xb.encode())
    same = [
        etree.tostring(x) == etree.tostring(y)
        for x, y in zip(ta.iter("note"), tb.iter("note"), strict=True)
    ]
    assert same == [True, False, False, True]
    assert rows(xb)[1:3] == [("quarter", 0, "1/4", None, [], 0)] * 2  # as without the sign
    assert rows(xa)[1:3] == [
        ("half", 0, "1/4", ("2", "1"), [("start", "2")], 0),
        ("half", 0, "1/4", ("2", "1"), [("stop", "2")], 0),
    ]
    for t in (ta, tb):  # everything else, divisions included, is the same
        for m in t.iter("measure"):
            for n in m.findall("note"):
                m.remove(n)
    assert etree.tostring(ta) == etree.tostring(tb)


@pytest.mark.parametrize(
    ("meter", "events", "want"),
    [
        (  # two dotted halves in the time of one: a dotted half each, 2 in the time of 1
            (3, 4),
            [
                signed(note("a", 0, "3/8", 0), START),
                signed(note("b", "3/8", "3/8", 2), STOP),
            ],
            [
                ("half", 1, "3/8", ("2", "1"), [("start", "2")], 0),
                ("half", 1, "3/8", ("2", "1"), [("stop", "2")], 0),
            ],
        ),
        (  # two triplet quarters in the time of one: 3:2 times 2:1
            (2, 4),
            [
                signed(note("a", 0, "1/12", 0), START),
                signed(note("b", "1/12", "1/12", 2), STOP),
                note("c", "1/6", "1/6", 0),
                note("d", "1/3", "1/6", 2),
            ],
            [
                ("quarter", 0, "1/12", ("6", "2"), [("start", "2")], 0),
                ("quarter", 0, "1/12", ("6", "2"), [("stop", "2")], 0),
                ("quarter", 0, "1/6", ("3", "2"), [], 0),
                ("quarter", 0, "1/6", ("3", "2"), [], 0),
            ],
        ),
        (  # two eighths in the time of one, then rests
            (2, 4),
            [
                signed(note("a", 0, "1/16", 0), {"type": "start", "strokes": 3}),
                signed(note("b", "1/16", "1/16", 2), {"type": "stop", "strokes": 3}),
                rest("r", "1/8", "1/8"),
                rest("s", "1/4", "1/4"),
            ],
            [
                ("eighth", 0, "1/16", ("2", "1"), [("start", "3")], 0),
                ("eighth", 0, "1/16", ("2", "1"), [("stop", "3")], 0),
                ("eighth", 0, "1/8", None, [], 0),
                ("quarter", 0, "1/4", None, [], 0),
            ],
        ),
    ],
)
def test_fingered_tremolo_values(meter, events, want):
    score = bar(events, *meter)
    xml = musicxml(score)
    assert_sound(score, xml)
    assert rows(xml) == want
    assert etree.fromstring(xml.encode()).find(".//tuplet") is None
    assert export_flags(score) == []


def test_fingered_value_and_time_modification():
    assert fingered(Fraction(1, 4)) == ("half", 0, (2, 1))
    assert fingered(Fraction(3, 8)) == ("half", 1, (2, 1))
    assert fingered(Fraction(1, 12)) == ("quarter", 0, (6, 2))
    assert fingered(Fraction(1, 2)) == ("whole", 0, (2, 1))
    assert fingered(Fraction(5, 16)) is None  # twice it, 5/8, is no single note value
    assert fingered(Fraction(0)) is None


@pytest.mark.parametrize(
    "events",
    [
        pytest.param(
            [
                signed(note("a", 0, "1/4", 0), START),
                signed(note("b", "1/4", "1/8", 2), STOP),
                rest("c", "3/8", "1/2"),
                rest("d", "7/8", "1/8"),
            ],
            id="durations differ",
        ),
        pytest.param(  # the second note was edited away
            [signed(note("a", 0, "1/4", 0), START), note("b", "1/4", "3/4", 2)],
            id="start alone",
        ),
        pytest.param(
            [note("a", 0, "1/4", 0), signed(note("b", "1/4", "3/4", 2), STOP)],
            id="stop alone",
        ),
        pytest.param(
            [
                signed(note("a", 0, "1/4", 0), START),
                signed(note("b", "1/4", "1/4", 2), {"type": "stop", "strokes": 3}),
                rest("r", "1/2", "1/2"),
            ],
            id="strokes differ",
        ),
        pytest.param(
            [
                signed(note("a", 0, "1/4", 0), START),
                rest("r", "1/4", "1/4"),
                signed(note("b", "1/2", "1/4", 2), STOP),
                rest("s", "3/4", "1/4"),
            ],
            id="a rest between",
        ),
        pytest.param(
            [
                signed(note("a", 0, "5/16", 0), START),
                signed(note("b", "5/16", "5/16", 2), STOP),
                rest("r", "5/8", "3/8"),
            ],
            id="half of no note value",
        ),
        pytest.param(
            [
                signed(note("g", 0, "1/8", 4, grace=True), START),
                signed(note("a", 0, "1/4", 0), STOP),
                rest("r", "1/4", "3/4"),
            ],
            id="grace note",
        ),
    ],
)
def test_tremolos_that_do_not_pair_are_left_out(events):
    score = bar(events)
    given = [e.get("tremolo") for e in score_events(score)]
    assert given == [e.get("tremolo") for e in events]  # the score keeps what was read
    xml = musicxml(score)
    assert_sound(score, xml, split=True)  # durations and onsets as the score model holds them
    assert all(not r[4] for r in rows(xml))
    root = etree.fromstring(xml.encode())
    assert root.find(".//time-modification") is None
    assert any("tremolo" in d for d in export_flags(score))


@pytest.mark.parametrize(
    ("tremolo", "kind"),
    [
        ({"type": "single", "strokes": 0}, "note"),
        ({"type": "single", "strokes": 9}, "note"),
        ({"type": "single", "strokes": True}, "note"),
        ({"type": "unmeasured", "strokes": 2}, "note"),
        ({"type": "single"}, "note"),
        ("single", "note"),
        ({"type": "single", "strokes": 2}, "rest"),
    ],
)
def test_malformed_tremolo_is_left_out_by_the_stitcher(tmp_path, tremolo, kind):
    first = note("a", 0, "1/4", 0) if kind == "note" else rest("a", 0, "1/4")
    score = bar([signed(first, tremolo), rest("r", "1/4", "3/4")])
    assert all("tremolo" not in e for e in score_events(score))
    assert [f["kind"] for f in score["flags"]].count("tremolo") == 1
    formats.dump(score, tmp_path / "score.json")
    assert formats.validate_file(tmp_path / "score.json") == []
    xml = musicxml(score)
    assert_sound(score, xml)
    assert all(not r[4] for r in rows(xml))


def test_chord_carries_one_tremolo_and_one_fermata():
    single = {"type": "single", "strokes": 2}
    chord = signed(note("a", 0, "1/2", -2, 0, 2), single, ["fermata", "fermata"])
    score = bar([chord, rest("r", "1/2", "1/2")])
    (e, _) = score_events(score)
    assert (e["tremolo"], e["notations"]) == ({"type": "single", "strokes": 2}, ["fermata"])
    xml = musicxml(score)
    assert_sound(score, xml)
    notes = list(etree.fromstring(xml.encode()).iter("note"))[:3]
    assert [n.find("chord") is not None for n in notes] == [False, True, True]
    assert [len(n.findall("notations/ornaments/tremolo")) for n in notes] == [1, 0, 0]
    assert [len(n.findall("notations/fermata")) for n in notes] == [1, 0, 0]


def test_split_note_keeps_its_strokes_on_each_tied_piece_and_one_fermata():
    long = signed(note("a", 0, "5/8", 0), {"type": "single", "strokes": 3}, ["fermata"])
    score = bar([long, rest("r", "5/8", "3/8")])
    xml = musicxml(score)
    assert_sound(score, xml, split=True)
    assert rows(xml)[:2] == [
        ("half", 0, "1/2", None, [("single", "3")], 1),
        ("eighth", 0, "1/8", None, [("single", "3")], 0),
    ]
    first, second = list(etree.fromstring(xml.encode()).iter("note"))[:2]
    assert [t.get("type") for t in first.iter("tie")] == ["start"]
    assert [t.get("type") for t in second.iter("tie")] == ["stop"]


def test_tie_from_the_second_note_of_a_fingered_tremolo():
    events = [
        signed(note("a", 0, "1/4", 0), START),
        signed(note("b", "1/4", "1/4", 2), STOP),
        note("c", "1/2", "1/4", 2),
        rest("r", "3/4", "1/4"),
    ]
    score = bar(events, spans=[span("t1", "tie", "bn0", "cn0")])
    b, c = score_events(score)[1:3]
    assert b["notes"][0]["tie_to"] == c["notes"][0]["id"]
    xml = musicxml(score)
    assert_sound(score, xml)
    nb, nc = list(etree.fromstring(xml.encode()).iter("note"))[1:3]
    assert [t.get("type") for t in nb.iter("tie")] == ["start"]
    assert [t.get("type") for t in nb.iterfind("notations/ornaments/tremolo")] == ["stop"]
    assert [t.get("type") for t in nc.iter("tie")] == ["stop"]


def test_fermata_on_rests_and_only_supported_notations():
    events = [
        signed(note("a", 0, "1/4", 0), notations=["trill-mark"]),
        signed(note("b", "1/4", "1/4", 0), notations=["turn", "fermata"]),
        signed(rest("r", "1/2", "1/2"), notations=["fermata"]),
    ]
    score = bar(events)
    assert [e.get("notations") for e in score_events(score)] == [None, ["fermata"], ["fermata"]]
    xml = musicxml(score)
    assert_sound(score, xml)
    assert [r[5] for r in rows(xml)] == [0, 1, 1]
    root = etree.fromstring(xml.encode())
    assert root.find(".//trill-mark") is None and root.find(".//turn") is None


def test_fermata_over_a_multibar_rest_stays_on_its_first_bar():
    whole = signed(rest("r", 0, 2, whole_bars=2), notations=["fermata"])
    cell = dict(signs=[TREBLE, time(4, 4)], events=[whole], count=2)
    score = build_score([page([[dict(cells=[cell])]])])
    assert [e.get("notations") for e in score_events(score)] == [["fermata"], None]
    xml = musicxml(score)
    assert_sound(score, xml)
    assert len(etree.fromstring(xml.encode()).findall(".//fermata")) == 1


def test_score_schema_holds_the_signs_only_when_present():
    e = {
        "id": "e1",
        "kind": "note",
        "onset": "0",
        "duration": "1/4",
        "voice": 1,
        "grace": False,
        "visible": True,
        "notes": [{"id": "n1", "step": "B", "alter": 0, "octave": 4, "tie": False}],
        "articulations": [],
        "beams": [],
        "staff": 1,
    }

    def problems(event):
        out = []
        SCORE_EVENT(event, "event", out)
        return out

    assert problems(e) == []
    assert problems(e | {"tremolo": START, "notations": ["fermata"]}) == []
    older = {k: v for k, v in e.items() if k not in ("beams", "staff")}
    assert problems(older | {"tremolo": STOP}) == []  # each optional key may be absent
    assert problems(older | {"notations": ["fermata"]}) == []
    assert problems(e | {"notations": []})  # no empty field
    assert problems(e | {"notations": ["fermata", "fermata"]})
    assert problems(e | {"notations": ["trill-mark"]})
    assert problems(e | {"tremolo": {"type": "single", "strokes": 9}})
    assert problems(e | {"tremolo": {"type": "unmeasured", "strokes": 1}})
    assert problems({"tremolo": START} | e)  # the order of the keys is fixed


def test_score_signs_require_version_two_without_changing_the_page_versions(tmp_path):
    from scorista.formats.schema import SCORE
    from scorista.service.project import structure

    plain = bar([note("a", 0, "1", 0)])
    held = bar([signed(note("a", 0, "1", 0), notations=["fermata"])])
    assert formats.VERSION == plain["version"] == 1
    assert held["version"] == 2
    for score, ok in (
        (plain, True),
        (held, True),
        (held | {"version": 1}, False),
        (held | {"version": 3}, False),
        (held | {"version": True}, False),
    ):
        formats.dump(score, tmp_path / "score.json")
        assert (formats.validate_file(tmp_path / "score.json") == []) == ok
        assert (structure(score, SCORE, "score.json") == []) == ok
