"""The MusicXML writer: every export validates against the MusicXML 4.0 schema (local XSD
copies, tests/data/musicxml-4.0), Verovio loads it with the bars and notes per bar the score
model has, and the independent MusicXML reader of `scorista.eval` reads back the events the
score model holds (written pitch, onset, duration, voice, tie)."""

import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(ROOT / "scripts" / "score"))
import checks  # noqa: E402
from edits import (  # noqa: E402
    FIXTURE,
    add_mark,
    add_text,
    build,
    drop_staff,
    files,
    multirest,
    staff_of,
)
from lxml import etree  # noqa: E402

from scorista import formats  # noqa: E402
from scorista.eval.musicxml_events import compare, source_events, stage_events  # noqa: E402
from scorista.export import musicxml  # noqa: E402
from scorista.export.musicxml import notated  # noqa: E402


def read_back(xml: str) -> dict:
    return source_events(etree.fromstring(xml.encode()))


def assert_sound(score: dict, xml: str) -> None:
    """Schema, Verovio counts, and the events read back equal to the score model's."""
    assert checks.xsd_problems(xml) == []
    assert checks.verovio_counts(xml) == checks.score_counts(score)
    counts, examples = Counter(), {}
    compare(stage_events(score), read_back(xml), "export", counts, examples)
    assert set(counts) == {"events compared"}, examples


def test_fixture_export():
    score = build(files())
    xml = musicxml(score)
    assert_sound(score, xml)
    root = etree.fromstring(xml.encode())
    assert root.find("part-list/score-part/part-name").text == "Violin"
    assert [d.tag for d in root.iter("dynamics")] == ["dynamics"] * 3
    assert {w.text for w in root.iter("words")} == {"Allegro"}
    assert len(root.findall(".//wedge")) == 2
    assert len(root.findall(".//slur")) == 2
    assert Counter(t.get("type") for t in root.iter("tie")) == {"start": 3, "stop": 3}
    assert [b.text for b in root.iter("beam")] == [
        "begin",
        "continue",
        "begin",
        "end",
        "end",
        "begin",
        "end",
    ]
    assert root.find(".//barline/bar-style").text == "light-heavy"
    assert len(root.findall(".//print[@new-system='yes']")) == 3  # bar 4, in every part


def test_score_without_m2_fields_exports():
    """A score.json written before M2 (the fixture's ground truth): ties are joined to the
    next note of the same pitch in the voice."""
    score = formats.load(FIXTURE / "score.json")
    xml = musicxml(score)
    assert_sound(score, xml)


def test_schema_check_rejects_a_broken_file():
    xml = musicxml(build(files()))
    assert checks.xsd_problems(xml.replace("<voice>1</voice>", "<voice>1</voice><nonsense/>", 1))


def test_multibar_rest_export():
    f = files()
    multirest(f)
    score = build(f)
    xml = musicxml(score)
    assert_sound(score, xml)
    assert etree.fromstring(xml.encode()).find(".//multiple-rest").text == "2"
    assert checks.verovio_counts(xml)[0] == 6  # only the cello rests: Verovio keeps 6 bars


def test_repeat_and_endings_export():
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
    xml = musicxml(score)
    assert_sound(score, xml)
    part = etree.fromstring(xml.encode()).find("part")
    endings = [
        (m.get("number"), e.get("number"), e.get("type")) for m in part for e in m.iter("ending")
    ]
    assert endings == [
        ("5", "1", "start"),
        ("5", "1", "stop"),
        ("6", "2", "start"),
        ("6", "2", "stop"),
    ]
    repeats = [(m.get("number"), r.get("direction")) for m in part for r in m.iter("repeat")]
    assert repeats == [("2", "forward"), ("5", "backward")]


def test_octave_line_writes_sounding_pitch():
    """Under an 8va line MusicXML holds the sound, an octave above the written note, and an
    octave-shift that prints it back; the independent reader recovers the written pitch."""
    f = files()
    violin = staff_of(f, 0, 0)
    idx = formats.LayoutIndex(f["layout"])
    x1 = idx.cell_x_range("c1")[1]
    first = min(
        m["box"][0]
        for m in f["symbols"]["marks"]
        if m["cls"] == "notehead.black" and m["staff"] == violin["id"]
    )
    y = violin["lines"][0][0][1] - 4 * violin["staff_space"]
    add_mark(f, "octave.8", violin["id"], [first - 5, y, first + 15, y + 25])
    add_mark(f, "octave.line", violin["id"], [first + 18, y, x1 - 10, y + 30])
    score = build(f)
    xml = musicxml(score)
    assert_sound(score, xml)
    first_measure = etree.fromstring(xml.encode()).find("part/measure")
    assert first_measure.find("note/pitch/octave").text == "6"  # D5 written, D6 sounding
    shifts = [o.get("type") for o in first_measure.iter("octave-shift")]
    assert shifts == ["down", "stop"]


def test_hidden_staff_export():
    f = files()
    drop_staff(f, staff_of(f, 1, 2)["id"])
    score = build(f, blind_layout=True)
    assert_sound(score, musicxml(score))


def test_transposing_part_is_written_as_printed_with_a_flag():
    """A part named as a transposing instrument: its notes are exported at written pitch,
    as printed, without a transposition, and the score says so."""
    f = files()
    block = next(t for t in f["layout"]["text_blocks"] if t["role"] == "instrument_name")
    next(b for b in f["text"]["blocks"] if b["block"] == block["id"])["string"] = "Horn in F"
    plain = build(files())
    score = build(f)
    xml = musicxml(score)
    assert etree.fromstring(xml.encode()).find(".//transpose") is None
    assert xml.replace("Horn in F", "x") == musicxml(plain).replace(plain["parts"][0]["name"], "x")
    assert any(
        x["kind"] == "transposition" and "written pitch" in x["detail"] for x in score["flags"]
    )


def test_unknown_articulation_is_left_out_and_flagged():
    score = build(files())
    score["measures"][0]["events"][0]["articulations"] = ["wobble"]
    xml = musicxml(score)
    assert "wobble" not in xml and checks.xsd_problems(xml) == []
    assert any(f["kind"] == "export" and "wobble" in f["detail"] for f in score["flags"])


@pytest.mark.parametrize(
    "duration, form",
    [
        ("1/4", ("quarter", 0, None)),
        ("3/8", ("quarter", 1, None)),
        ("7/16", ("quarter", 2, None)),
        ("1/12", ("eighth", 0, (3, 2))),
        ("1/20", ("16th", 0, (5, 4))),
        ("1/6", ("quarter", 0, (3, 2))),
        ("2", ("breve", 0, None)),
        ("5/8", None),
    ],
)
def test_notated_forms(duration, form):
    assert notated(Fraction(duration)) == form
