"""Measured tremolos in the editor's playback, and tremolo and fermata marks in review digests."""

import copy
import hashlib
import json
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from scorista.export.excerpt import digest, play
from scorista.stitch import build_score

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests/stitch")]
from mini import TREBLE, note, page, time  # noqa: E402

B4, D5, G4 = 71, 74, 67  # staff positions 0, 2 and -2 in the treble clef


def synthetic(*cells):
    return build_score([page([[dict(cells=list(cells))]])])


def at(score, bar=0):
    """The events of one bar of the only part, by onset."""
    m = next(m for m in score["measures"] if m["bar"] == bar)
    return {Fraction(e["onset"]): e for e in m["events"]}


def heard(score, first=0, last=0, parts="all"):
    result = play(score, parts, first, last)
    notes = [
        (n["midi"], Fraction(n["start"]), Fraction(n["duration"]), n["key"])
        for n in result["notes"]
    ]
    return Fraction(result["length"]), notes


def pair_score():
    """Two written half notes of a two-note tremolo (each sounding a quarter) and a half."""
    events = [note("a", 0, "1/4", 0), note("b", "1/4", "1/4", 2), note("c", "1/2", "1/2", -2)]
    return synthetic(dict(signs=[TREBLE, time(4, 4)], events=events))


def mark(event, kind, strokes):
    event["tremolo"] = dict(type=kind, strokes=strokes)


def test_single_tremolo_repeats_the_chord_within_its_beat():
    score = synthetic(
        dict(
            signs=[TREBLE, time(4, 4)],
            events=[note("a", 0, "1/4", 0, 2), note("b", "1/4", "3/4", -2)],
        )
    )
    events = at(score)
    mark(events[0], "single", 2)
    chord = {n["step"]: n["id"] for n in events[0]["notes"]}
    sixteenth = Fraction(1, 16)
    expected = [
        (midi, k * sixteenth, sixteenth, chord[step])
        for k in range(4)
        for midi, step in ((B4, "B"), (D5, "D"))
    ]
    after = events[Fraction(1, 4)]["notes"][0]["id"]
    expected.append((G4, Fraction(1, 4), Fraction(3, 4), after))
    length, notes = heard(score)
    assert length == 1
    assert sorted(notes) == sorted(expected)
    assert [n[1] for n in notes] == sorted(n[1] for n in notes)
    # A part that is not played still sets the time, and sounds nothing.
    silent = play(score, [], 0, 0)
    assert (silent["length"], silent["notes"]) == ("1", [])


def test_two_half_notes_with_two_strokes_alternate_sixteenths_over_two_beats():
    score = pair_score()
    events = at(score)
    mark(events[0], "start", 2)
    mark(events[Fraction(1, 4)], "stop", 2)
    heads = [(B4, events[0]["notes"][0]["id"]), (D5, events[Fraction(1, 4)]["notes"][0]["id"])]
    sixteenth = Fraction(1, 16)
    tremolo = []
    for k in range(8):  # 8 attacks in 2 beats, the first note first
        midi, key = heads[k % 2]
        tremolo.append((midi, k * sixteenth, sixteenth, key))
    last = events[Fraction(1, 2)]["notes"][0]["id"]
    assert heard(score) == (1, [*tremolo, (G4, Fraction(1, 2), Fraction(1, 2), last)])


@pytest.mark.parametrize(
    "case",
    ["lone start", "lone stop", "reversed", "strokes differ", "unequal", "other voice"],
)
def test_an_incomplete_or_inconsistent_pair_plays_as_written(case):
    def build(marked):
        score = pair_score()
        events = at(score)
        a, b = events[0], events[Fraction(1, 4)]
        if case == "unequal":
            b["duration"] = "1/8"
        if case == "other voice":
            b["voice"] = 2
        if marked:
            kinds = {
                "lone start": ("start", None),
                "lone stop": (None, "stop"),
                "reversed": ("stop", "start"),
            }.get(case, ("start", "stop"))
            strokes = (2, 3) if case == "strokes differ" else (2, 2)
            for event, kind, count in zip((a, b), kinds, strokes, strict=True):
                if kind:
                    mark(event, kind, count)
        return score

    assert heard(build(True)) == heard(build(False))


@pytest.mark.parametrize(
    ("duration", "strokes", "attacks"),
    [
        ("1/4", 1, 2),  # eighths
        ("1/4", 2, 4),  # sixteenths
        ("1/8", 1, 2),  # a stroke adds to the eighth's flag: sixteenths
        ("3/8", 2, 6),  # dotted quarter
        ("1/6", 1, 2),  # triplet quarter: triplet eighths
        ("1/2", 3, 16),  # the usual unmeasured sign: thirty-seconds
        ("1/4", 5, 8),  # faster strokes sound as thirty-seconds
        ("1", 4, 32),
        ("1/4", 8, 8),
        ("1/4", 100, 1),  # invalid sign, omitted both in MusicXML and here
        ("1/64", 1, 1),  # nothing to repeat
        ("7/16", 1, 1),  # double-dotted quarter: eighths do not divide it, plays as written
    ],
)
def test_strokes_set_the_rate_and_fill_the_note_exactly(duration, strokes, attacks):
    score = synthetic(dict(signs=[TREBLE], events=[note("a", 0, "1/4", 0)]))
    event = at(score)[0]
    event["duration"] = duration
    mark(event, "single", strokes)
    length, notes = heard(score)
    value = Fraction(duration)
    step = value / attacks
    nid = event["notes"][0]["id"]
    assert length == value
    assert notes == [(B4, k * step, step, nid) for k in range(attacks)]


def test_ties_join_the_attacks_at_their_ends():
    score = synthetic(
        dict(signs=[TREBLE], events=[note("a", 0, 1, 0)]),
        dict(events=[note("b", 0, "1/2", 0), note("c", "1/2", "1/2", 0)]),
    )
    a = at(score, 0)[0]["notes"][0]
    b, c = (at(score, 1)[onset]["notes"][0] for onset in (0, Fraction(1, 2)))
    a.update(tie=True, tie_to=b["id"])
    b.update(tie=True, tie_to=c["id"])
    mark(at(score, 1)[0], "single", 1)
    eighth = Fraction(1, 8)
    assert heard(score, 0, 1) == (
        2,
        [
            (B4, 0, 1 + eighth, a["id"]),  # held into the tremolo's first stroke
            (B4, 1 + eighth, eighth, b["id"]),
            (B4, 1 + 2 * eighth, eighth, b["id"]),
            (B4, 1 + 3 * eighth, eighth + Fraction(1, 2), b["id"]),  # held through c
        ],
    )


def test_a_fermata_adds_no_time():
    score = pair_score()
    plain = heard(score)
    at(score)[Fraction(1, 2)]["notations"] = ["fermata"]
    assert heard(score) == plain


def _beta_digest(score, bar, staff):
    """The digest as version 0.2.0-beta.1 computed it, stored with reviewed bars."""
    incoming = {n.get("tie_to") for m in score["measures"] for e in m["events"] for n in e["notes"]}
    m = next(m for m in score["measures"] if m["bar"] == bar)
    rows = []
    for e in m["events"]:
        if e.get("staff", 1) != staff:
            continue
        pitches = sorted(
            (
                n["step"],
                n["alter"],
                n["octave"],
                n["tie"],
                n["id"] in incoming,
                n.get("tie_to") == "unresolved",
            )
            for n in e["notes"]
        )
        onset, duration = str(Fraction(e["onset"])), str(Fraction(e["duration"]))
        rows.append((e["voice"], onset, duration, e["grace"], pitches))
    data = json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize(
    "fields",
    [{}, dict(tremolo=None, notations=[]), dict(notations=["trill-mark"])],
)
def test_unmarked_bars_keep_their_reviewed_digest(fields):
    score = pair_score()
    for event in at(score).values():
        event.update(fields)
    assert digest(score, "P1", 0, 1) == _beta_digest(score, 0, 1)


def test_tremolo_and_fermata_changes_expire_a_review():
    original = pair_score()
    before = digest(original, "P1", 0, 1)
    seen = {before}
    for change in [
        dict(tremolo=dict(type="single", strokes=1)),
        dict(tremolo=dict(type="single", strokes=2)),
        dict(tremolo=dict(type="start", strokes=2)),
        dict(notations=["fermata"]),
        dict(notations=["fermata"], tremolo=dict(type="single", strokes=2)),
    ]:
        score = copy.deepcopy(original)
        at(score)[0].update(change)
        changed = digest(score, "P1", 0, 1)
        assert changed not in seen
        seen.add(changed)
        # Taking the mark away again restores the reviewed fingerprint.
        at(score)[0].update(tremolo=None, notations=[])
        assert digest(score, "P1", 0, 1) == before
