"""compare_musicxml: what it normalises, what it reports, and that each injected error is
reported as exactly its kind and count (docs/eval.md)."""

import copy
import random
from fractions import Fraction
from pathlib import Path

import pytest
from lxml import etree

from scorista.eval import compare_musicxml, inject
from scorista.eval.musicxml import parse

DATA = Path(__file__).parents[1] / "data"
CASES = DATA / "eval_cases.musicxml"


def root():
    return etree.parse(str(CASES)).getroot()


def bar(score, part, index):
    return score["parts"][part]["bars"][index]


def test_parse_normalises_times_rests_and_changes():
    score = parse(CASES)
    first = bar(score, 0, 0)["events"]
    assert sorted((e["onset"], e["voice"], e["kind"]) for e in first) == [
        (0, "1", "note"),
        (0, "2", "note"),
        (Fraction(1, 4), "1", "note"),
        (Fraction(1, 2), "1", "note"),
        (Fraction(1, 2), "2", "rest"),  # a visible rest in a voice that has a note: kept
        (Fraction(3, 4), "1", "note"),
    ]
    assert [n["tie"] for e in first for n in e["notes"] if n["step"] == "B"] == [True, False]
    second = bar(score, 0, 1)["events"]
    grace = next(e for e in second if e["grace"])
    assert (grace["onset"], grace["duration"]) == (Fraction(3, 4), Fraction(1, 8))
    assert [len(e["notes"]) for e in second if not e["grace"]] == [2, 1, 1]
    third = bar(score, 0, 2)["events"]
    assert [e["duration"] for e in third] == [Fraction(1, 4)] + [Fraction(1, 12)] * 3 + [
        Fraction(1, 2)
    ]
    assert all(e["kind"] == "note" for e in third)  # the hidden rest of voice 2 is dropped
    assert [n["accidental"] for e in third for n in e["notes"]] == [None, None, None, "sharp", None]
    assert bar(score, 0, 0)["changes"] == [
        (0, "key", 0, 1),
        (0, "time", 0, (((4,), 4),)),
        (0, "clef", 1, ("G", 2, 0)),
    ]
    assert bar(score, 1, 2)["changes"] == [(Fraction(1, 2), "clef", 1, ("C", 4, 0))]
    assert bar(score, 1, 3)["events"][0]["articulations"] == ("staccato",)


def test_a_file_against_itself_is_perfect():
    rep = compare_musicxml(CASES, CASES)
    assert rep["differences"] == {} and rep["mismatches"] == []
    assert rep["notes"]["f1"] == 1.0 and rep["notes"]["expected"] == 25
    assert rep["bars"] == {
        "expected": 8,
        "got": 8,
        "exact": 8,
        "exact_share": 1.0,
        "exact_notes": 8,
        "exact_notes_share": 1.0,
        "single_voice": 7,  # all but the violin's first bar (its third has a hidden voice)
        "single_voice_exact": 7,
        "same_index_exact": 8,
        "moved": 0,
    }
    assert rep["problems"] == {"expected": [], "got": []}
    assert rep["ignored"]


def test_the_older_events_cases_file_against_itself():
    path = DATA / "events_cases.musicxml"
    rep = compare_musicxml(path, path.read_text())
    assert rep["differences"] == {} and rep["notes"]["f1"] == 1.0


@pytest.mark.parametrize("kind", list(inject.ERRORS))
@pytest.mark.parametrize("seed", range(4))
def test_each_injected_error_is_reported_as_its_kind(kind, seed):
    changed, want, where = inject.ERRORS[kind](root(), random.Random(seed))
    rep = compare_musicxml(CASES, changed)
    assert rep["differences"] == want, rep["mismatches"]
    assert want == {"tie" if kind == "tie stop" else kind: 1} | (
        {"bar length": 1} if kind == "sounding duration" else {}
    )
    if where["part"] is not None:
        assert {(m["part"], m["bar"]) for m in rep["mismatches"]} == {(where["part"], where["bar"])}


def test_a_lost_bar_moves_no_other_bar():
    changed, _, where = inject.missing_bar(root(), random.Random(0))
    rep = compare_musicxml(CASES, changed)
    assert [m["bar"] for m in rep["mismatches"]] == [where["bar"]]
    assert rep["bars"]["exact"] == 8 - 2  # both parts of the lost bar
    assert rep["notes"]["recall"] < 1 and rep["notes"]["precision"] == 1


@pytest.mark.parametrize("name", list(inject.REWRITES))
def test_rewrites_the_comparison_ignores(name):
    rep = compare_musicxml(CASES, inject.REWRITES[name](root()))
    assert rep["differences"] == {} and rep["notes"]["f1"] == 1.0


def test_all_rewrites_together():
    changed = inject.all_rewrites(root())
    assert etree.tostring(changed) != etree.tostring(root())
    rep = compare_musicxml(CASES, changed)
    assert rep["differences"] == {} and rep["bars"]["exact_share"] == 1.0


def _edit(fn):
    r = root()
    fn(r)
    return compare_musicxml(CASES, r)


def test_spelling_is_a_separate_difference():
    def respell(r):  # F sharp 5 as G flat 5: the same sound
        note = next(n for n in r.iter("note") if n.findtext("pitch/step") == "F")
        note.find("pitch/step").text = "G"
        note.find("pitch/alter").text = "-1"

    rep = _edit(respell)
    assert rep["differences"] == {"spelling": 1}
    assert rep["notes"]["f1"] == 1.0  # found on sound
    assert rep["bars"]["exact"] == 7 and rep["bars"]["exact_notes"] == 8


def test_printed_accidental_and_articulation():
    def drop(r):
        for el in list(r.iter("accidental", "articulations")):
            el.getparent().remove(el)

    rep = _edit(drop)
    assert rep["differences"] == {"accidental display": 1, "articulation": 1}
    assert rep["notes"]["f1"] == 1.0


def test_clef_change_at_another_onset_is_one_difference():
    def move(r):
        m = list(r.iter("part"))[1].findall("measure")[2]
        attrs = m.find("attributes")
        m.remove(attrs)
        m.insert(0, attrs)

    rep = _edit(move)
    assert rep["differences"] == {"clef": 1}
    assert rep["mismatches"][0]["expected"].startswith("clef ('C', 4, 0) @1/2")


def test_a_change_at_the_end_of_a_bar_counts_at_the_next():
    a, b = root(), root()
    for r, where in ((a, "end"), (b, "start")):
        part = list(r.iter("part"))[1]
        m2, m3 = part.findall("measure")[1], part.findall("measure")[2]
        attrs = m3.find("attributes")
        m3.remove(attrs)
        if where == "end":
            m2.append(attrs)
        else:
            m3.insert(0, attrs)
    assert compare_musicxml(a, b)["differences"] == {}


def test_time_signature_difference():
    def time(r):
        next(r.iter("beats")).text = "3"

    assert _edit(time)["differences"] == {"time": 1}


def test_missing_part():
    def drop(r):
        part = list(r.iter("part"))[1]
        part.getparent().remove(part)
        sp = list(r.iter("score-part"))[1]
        sp.getparent().remove(sp)

    rep = _edit(drop)
    assert rep["differences"] == {"missing part": 1}
    assert rep["notes"]["precision"] == 1.0 and rep["notes"]["recall"] == 17 / 25
    assert rep["bars"]["exact"] == 4


def test_unreadable_output_scores_as_empty():
    rep = compare_musicxml(CASES, "this is not MusicXML")
    assert rep["notes"]["recall"] == 0.0 and rep["notes"]["f1"] == 0.0
    assert rep["bars"]["exact"] == 0
    assert rep["problems"]["got"] and "cannot read" in rep["problems"]["got"][0]


def test_unpitched_notes_are_reported_not_dropped_silently():
    r = root()
    note = next(r.iter("note"))
    pitch = note.find("pitch")
    unpitched = etree.Element("unpitched")
    note.replace(pitch, unpitched)
    rep = compare_musicxml(CASES, r)
    assert rep["differences"] == {"missing note": 1}
    assert any("unpitched" in p for p in rep["problems"]["got"])


def test_two_mistakes_in_one_note_are_a_miss_and_an_extra():
    r = root()
    note = next(n for n in r.iter("note") if n.findtext("pitch/step") == "A")
    note.find("pitch/step").text = "C"
    note.find("type").text = "eighth"
    note.find("duration").text = "3"
    note.addnext(copy.deepcopy(etree.fromstring("<forward><duration>3</duration></forward>")))
    rep = compare_musicxml(CASES, r)
    assert rep["differences"] == {"missing note": 1, "extra note": 1}


RUN = """<score-partwise version="4.0">
  <part-list><score-part id="P1"><part-name>V</part-name></score-part></part-list>
  <part id="P1"><measure number="1">
    <attributes><divisions>480</divisions><time><beats>2</beats><beat-type>4</beat-type></time>
      <clef><sign>G</sign><line>2</line></clef></attributes>
    {notes}
    <note><pitch><step>C</step><octave>5</octave></pitch><duration>480</duration>
      <voice>1</voice><type>quarter</type></note>
  </measure></part>
</score-partwise>"""
NOTE = """<note><pitch><step>{s}</step><octave>4</octave></pitch><duration>27</duration>
  <voice>1</voice><type>32nd</type><time-modification><actual-notes>18</actual-notes>
  <normal-notes>8</normal-notes></time-modification></note>"""


def test_rounded_tuplets_keep_their_exact_onsets_at_any_divisions():
    # a run of 18 thirty-seconds in the time of 8, each 26 2/3 divisions, written as 27 (as in
    # a real score of the set); a writer at three or seven times the divisions writes 80 or
    # rounds 186 2/3 to 187; written as 81, the run is heard longer than notated
    text = RUN.format(notes="".join(NOTE.format(s="CDEFGAB"[k % 7]) for k in range(18)))
    onsets = [e["onset"] for e in parse(text)["parts"][0]["bars"][0]["events"]]
    assert onsets == [Fraction(k, 72) for k in range(18)] + [Fraction(1, 4)]
    for factor in (3, 7):
        scaled = inject.scale_divisions(etree.fromstring(text.encode()), factor=factor)
        assert compare_musicxml(text, scaled)["differences"] == {}
    heard_longer = (
        text.replace("<divisions>480", "<divisions>1440")
        .replace("<duration>27<", "<duration>81<")
        .replace("<duration>480<", "<duration>1440<")
    )
    assert compare_musicxml(text, heard_longer)["differences"] == {"sounding duration": 18}


def test_a_doubled_final_note_is_caught_written_or_heard():
    last = lambda r: list(r.iter("part"))[0].findall("measure")[3].findall("note")[-1]  # noqa: E731
    heard = root()
    last(heard).find("duration").text = "24"  # a half note that lasts a whole
    rep = compare_musicxml(CASES, heard)
    assert rep["differences"] == {"sounding duration": 1, "bar length": 1}
    assert rep["notes"]["f1"] == 1.0 and rep["bars"]["exact"] == 7
    both = root()
    last(both).find("duration").text = "24"
    last(both).find("type").text = "whole"
    assert compare_musicxml(CASES, both)["differences"] == {"duration": 1, "bar length": 1}


def test_deleted_tie_stops_are_caught():
    r = root()
    for el in list(r.iter("tie", "tied")):
        if el.get("type") == "stop":
            el.getparent().remove(el)
    rep = compare_musicxml(CASES, r)
    assert rep["differences"] == {"tie": 2}
    assert all("tie stop" in m["expected"] for m in rep["mismatches"])


def test_a_note_without_type_is_read_from_its_duration():
    r = root()
    note = list(r.iter("part"))[1].findall("measure")[0].find("note")  # the whole-note G2
    note.remove(note.find("type"))
    rep = compare_musicxml(CASES, r)
    assert rep["differences"] == {} and rep["problems"]["got"] == []


def test_the_older_reader_reads_a_note_without_type():
    from scorista.eval.musicxml_events import source_events

    r = root()
    note = list(r.iter("part"))[1].findall("measure")[0].find("note")
    note.remove(note.find("type"))
    assert source_events(r)[(1, 0)][0]["duration"] == 1
