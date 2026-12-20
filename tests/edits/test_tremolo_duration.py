"""A new value for one note of a two-note tremolo keeps the pair whole, each note at half."""

import sys
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

import pytest

from scorista.edits.replay import Reading

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests/stitch")]
from mini import TREBLE, note, page  # noqa: E402


def event(eid, onset, duration, written, tremolo=None, voice=1):
    """A read note with one head, `h<eid>`, in the fields assembly writes."""
    e = note(eid, onset, duration, 0, voice=voice)
    e["notes"][0]["head"] = "h" + eid
    e.update(
        type=written,
        dots=0,
        tuplet=None,
        whole_bars=None,
        stem="up",
        beams=[],
        tremolo=None if tremolo is None else dict(type=tremolo, strokes=2),
        notations=[],
        marks=["h" + eid],
    )
    return e


def pair(second="half", second_length="1/4", first_tremolo="start"):
    """Two written half notes of a two-note tremolo (a quarter each), then a half note, and a
    whole note in a second voice."""
    end = Fraction(1, 4) + Fraction(second_length)
    return [
        event("a", 0, "1/4", "half", first_tremolo),
        event("b", "1/4", second_length, second, "stop"),
        event("c", end, "1/2", "half"),
        event("d", 0, "1", "whole", voice=2),
    ]


def replay(events, *changes, monkeypatch, legacy=False):
    # The page checks need a real page; this test is about the events alone.
    monkeypatch.setattr(Reading, "_checks", lambda self: None)
    layout, read, _ = page([[dict(cells=[dict(events=events, signs=[TREBLE])])]])
    base = dict(layout=layout, symbols={"marks": []}, events={**read, "edited_by": []})
    ops = [
        ("t1", i, dict(op="event.duration", page="0001", target=target, value=value))
        for i, (target, value) in enumerate(changes)
    ]
    if not legacy:
        for _, _, op in ops:
            if op["target"] in ("h:ha", "h:hb"):
                partner = "h:hb" if op["target"] == "h:ha" else "h:ha"
                op["value"] = dict(op["value"], partner=partner if events[0]["tremolo"] else None)
    reading = Reading(deepcopy(base), ops, None, lambda: None)
    rows = reading.files["events"]["cells"][0]["events"]
    timing = {e["id"]: (e["type"], Fraction(e["onset"]), Fraction(e["duration"])) for e in rows}
    return reading, timing


QUARTER = dict(type="quarter", dots=0)
HALF = dict(type="half", dots=0)
WHOLE = dict(type="whole", dots=0)


@pytest.mark.parametrize("target", ["h:ha", "h:hb"])
def test_either_note_changes_the_pair_without_doubling(target, monkeypatch):
    reading, timing = replay(pair(), (target, QUARTER), monkeypatch=monkeypatch)
    eighth = Fraction(1, 8)
    assert timing == {
        "a": ("quarter", 0, eighth),
        "b": ("quarter", eighth, eighth),
        "c": ("half", 2 * eighth, Fraction(1, 2)),
        "d": ("whole", 0, 1),
    }
    assert reading.fields["a"] == reading.fields["b"] == {"duration"}
    assert "c" not in reading.fields


def test_a_longer_value_keeps_the_pair_at_half_each(monkeypatch):
    _, timing = replay(pair(), ("h:hb", WHOLE), monkeypatch=monkeypatch)
    half = Fraction(1, 2)
    assert timing["a"] == ("whole", 0, half)
    assert timing["b"] == ("whole", half, half)
    assert timing["c"] == ("half", 1, half)


def test_the_value_a_pair_already_has_changes_nothing(monkeypatch):
    events = pair()
    reading, _ = replay(events, ("h:ha", HALF), monkeypatch=monkeypatch)
    assert not reading.edited and not reading.fields
    assert reading.files["events"]["cells"][0]["events"] == events


def test_the_value_of_one_note_completes_a_pair_of_unequal_values(monkeypatch):
    events = pair(second="quarter", second_length="1/8")
    reading, timing = replay(events, ("h:ha", HALF), monkeypatch=monkeypatch)
    quarter = Fraction(1, 4)
    assert timing["a"] == ("half", 0, quarter)
    assert timing["b"] == ("half", quarter, quarter)
    assert timing["c"] == ("half", 2 * quarter, Fraction(1, 2))
    # The chosen note and the note that changed with it are both shown as edited.
    assert set(reading.fields) == {"a", "b"}


def test_a_note_whose_partner_is_gone_sounds_half_its_new_value(monkeypatch):
    # The first note has lost its tremolo; the second keeps its end and is changed alone.
    reading, timing = replay(pair(first_tremolo=None), ("h:hb", QUARTER), monkeypatch=monkeypatch)
    eighth = Fraction(1, 8)
    assert timing["a"] == ("half", 0, 2 * eighth)
    assert timing["b"] == ("quarter", 2 * eighth, eighth)
    assert timing["c"] == ("half", 3 * eighth, Fraction(1, 2))
    assert set(reading.fields) == {"b"}


def test_a_note_without_tremolo_takes_its_full_value(monkeypatch):
    _, timing = replay(pair(), ("h:hc", QUARTER), monkeypatch=monkeypatch)
    assert timing["c"] == ("quarter", Fraction(1, 2), Fraction(1, 4))
    assert timing["a"] == ("half", 0, Fraction(1, 4))
    assert timing["b"] == ("half", Fraction(1, 4), Fraction(1, 4))


def test_old_beta_journal_keeps_a_legacy_duration_change_local(monkeypatch):
    _, timing = replay(pair(), ("h:ha", HALF), monkeypatch=monkeypatch, legacy=True)
    assert timing["a"] == ("half", 0, Fraction(1, 2))
    assert timing["b"] == ("half", Fraction(1, 2), Fraction(1, 4))


def test_a_duration_never_edits_a_different_partner_after_reassembly(monkeypatch):
    events = pair()
    events[1]["notes"][0]["head"] = "replacement"
    reading, timing = replay(events, ("h:ha", QUARTER), monkeypatch=monkeypatch)
    assert timing["a"] == ("half", 0, Fraction(1, 4))
    assert len(reading.unresolved) == 1 and not reading.edited
