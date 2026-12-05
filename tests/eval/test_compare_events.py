"""compare_events on the fixture page: perfect against itself, each injected error reported
as exactly its kind and count, and what it ignores."""

import copy
import random
from pathlib import Path

import pytest

from scorista import formats
from scorista.eval import compare_events, inject
from scorista.eval.compare import with_marks

PAGE = Path(__file__).parents[1] / "data" / "fixtures" / "trio" / "pages" / "0001"


@pytest.fixture
def events():
    return formats.load(PAGE / "events.json")


def test_a_page_against_itself_is_perfect(events):
    rep = compare_events(events, copy.deepcopy(events))
    assert rep["differences"] == {} and rep["mismatches"] == []
    assert rep["cells"]["exact"] == rep["cells"]["expected"] == 18
    assert rep["notes"]["expected"] == 46 and rep["notes"]["f1"] == 1.0
    assert rep["rests"]["found"] == 1
    assert all(c["exact"] for c in rep["per_cell"].values())
    assert rep["fields_not_compared"] == []


@pytest.mark.parametrize("kind", list(inject.EVENT_ERRORS))
@pytest.mark.parametrize("seed", range(4))
def test_each_injected_error_is_reported_as_its_kind(events, kind, seed):
    changed, want, where = inject.EVENT_ERRORS[kind](events, random.Random(seed))
    rep = compare_events(events, changed)
    assert want == {kind: 1}
    assert rep["differences"] == want, rep["mismatches"]
    assert [m["cell"] for m in rep["mismatches"]] == [where["cell"]]
    assert [c for c, v in rep["per_cell"].items() if not v["exact"]] == [where["cell"]]


def test_ids_order_and_voice_numbers_are_ignored(events):
    changed = copy.deepcopy(events)
    for cell in changed["cells"]:
        cell["events"].reverse()
        for e in cell["events"]:
            e["id"] = "x" + e["id"]
            e["voice"] = {1: 2, 2: 1}[e["voice"]]
            e["notes"].reverse()
    assert compare_events(events, changed)["differences"] == {}


def test_hidden_events_are_dropped(events):
    changed = copy.deepcopy(events)
    extra = copy.deepcopy(changed["cells"][0]["events"][0])
    extra.update(id="hidden1", visible=False)
    extra["notes"] = [{**extra["notes"][0], "id": "hn1", "step": "B"}]
    changed["cells"][0]["events"].append(extra)
    assert compare_events(events, changed)["differences"] == {}


def test_missing_and_extra_cells(events):
    changed = copy.deepcopy(events)
    lost = changed["cells"].pop(3)
    changed["cells"].append({"cell": "c99", "events": lost["events"]})
    rep = compare_events(events, changed)
    assert rep["differences"]["missing cell"] == 1 and rep["differences"]["extra cell"] == 1
    n = sum(len(e["notes"]) for e in lost["events"])
    assert rep["notes"]["found"] == 46 - n
    assert rep["cells"]["exact"] == 17 and rep["cells"]["got"] == 18


def test_articulation_tie_and_alteration(events):
    changed = copy.deepcopy(events)
    with_art = next(
        e for c in changed["cells"] for e in c["events"] if e["articulations"]
    )  # the staccato
    with_art["articulations"] = []
    tied = next(n for c in changed["cells"] for e in c["events"] for n in e["notes"] if n["tie"])
    tied["tie"] = False
    sharp = next(n for c in changed["cells"] for e in c["events"] for n in e["notes"] if n["alter"])
    sharp["alter"] = 0
    rep = compare_events(events, changed)
    assert rep["differences"] == {"articulation": 1, "tie": 1, "alter": 1}


def test_fields_it_does_not_know_are_named(events):
    changed = copy.deepcopy(events)
    changed["cells"][0]["events"][0]["marks"] = ["m1"]
    changed["cells"][0]["events"][0]["notes"][0]["head"] = "m2"
    changed["cells"][0]["signs"] = []
    rep = compare_events(events, changed)
    assert rep["fields_not_compared"] == ["cell.signs", "event.marks", "note.head"]
    assert rep["differences"] == {}


@pytest.fixture
def marked(events):
    """The fixture's events with positions and printed accidentals, and a copy as an
    assembler would write it: positions, no pitches."""
    expected, dropped = with_marks(
        events, formats.load(PAGE / "symbols.json"), formats.load(PAGE / "truth.json")
    )
    assert dropped == 0  # the fixture's one staccato is drawn
    read = copy.deepcopy(expected)
    for c in read["cells"]:
        for e in c["events"]:
            for n in e["notes"]:
                n.update(step=None, alter=None, octave=None)
    return expected, read


def test_with_marks_gives_every_note_its_position_and_accidental(marked):
    expected, _ = marked
    notes = [n for c in expected["cells"] for e in c["events"] for n in e["notes"]]
    assert all(isinstance(n["position"], int) for n in notes)
    assert [n["accidental"] for n in notes if n["accidental"]] == ["natural"]
    c6 = next(n for n in notes if (n["step"], n["octave"]) == ("C", 6))
    assert c6["position"] == 8  # treble clef: middle line B4, C6 eight steps up


def test_events_without_pitch_are_matched_on_position(marked):
    expected, read = marked
    rep = compare_events(expected, read)
    assert rep["matched_on"] == "position"
    assert rep["differences"] == {} and rep["notes"]["f1"] == 1.0


def test_position_errors(marked):
    expected, read = marked
    notes = [n for c in read["cells"] for e in c["events"] for n in e["notes"]]
    notes[3]["position"] += 1
    notes[10]["position"] -= 7
    next(n for n in notes if n["accidental"])["accidental"] = None
    rep = compare_events(expected, read)
    assert rep["differences"] == {"pitch": 1, "octave": 1, "accidental display": 1}


def test_positions_needed_on_the_expected_side(events, marked):
    _, read = marked
    with pytest.raises(ValueError, match="with_marks"):
        compare_events(events, read)


def test_notes_without_a_position(marked):
    expected, read = marked
    notes = [n for c in read["cells"] for e in c["events"] for n in e["notes"]]
    notes[5]["position"] = None  # a mark the assembler could not place
    assert compare_events(expected, read)["differences"] == {"pitch": 1}


def test_articulations_without_a_glyph_are_not_expected(events):
    changed = copy.deepcopy(events)
    e = changed["cells"][0]["events"][0]
    e["articulations"] = ["other-articulation", "accent"]  # neither drawn on the page
    expected, dropped = with_marks(
        changed, formats.load(PAGE / "symbols.json"), formats.load(PAGE / "truth.json")
    )
    assert dropped == 2 and expected["cells"][0]["events"][0]["articulations"] == []
    staccato = next(e for c in expected["cells"] for e in c["events"] if e["articulations"])
    assert staccato["articulations"] == ["staccato"]  # drawn, so kept


def test_position_matching_can_be_asked_for(marked):
    expected, _ = marked
    rep = compare_events(expected, copy.deepcopy(expected), by_position=True)
    assert rep["matched_on"] == "position" and rep["differences"] == {}
    pitched = copy.deepcopy(expected)
    next(n for c in pitched["cells"] for e in c["events"] for n in e["notes"])["step"] = "A"
    assert compare_events(expected, pitched, by_position=True)["differences"] == {}
