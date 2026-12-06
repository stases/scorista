"""One test per finding of the review of the stitcher and the writer: what used to come out
wrong without a flag now comes out right, or flagged where the right answer cannot be told.
Small hand-built documents (`mini`) give pages as the assembly task writes them; the curve
tests change the fixture's marks."""

import copy
import sys
from fractions import Fraction
from pathlib import Path

import pytest
from lxml import etree

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "score"))
import checks  # noqa: E402
from edits import FIXTURE, files, notes, truth_input  # noqa: E402
from mini import TREBLE, key, note, page, rest, span, time  # noqa: E402

from scorista import formats  # noqa: E402
from scorista.export import musicxml  # noqa: E402
from scorista.export.musicxml import pieces  # noqa: E402
from scorista.stitch import build_score  # noqa: E402
from scorista.stitch.build import _ending_numbers  # noqa: E402
from scorista.stitch.names import is_transposing  # noqa: E402

START = [TREBLE, key(0), time(4, 4)]


def one_staff(*cells, name=None, part=None):
    return {"part": part, "name": name, "cells": list(cells)}


def pitches(score, part="P1", bar=0):
    m = next(m for m in score["measures"] if (m["part"], m["bar"]) == (part, bar))
    return [(n["step"], n["alter"], n["octave"]) for e in m["events"] for n in e["notes"]]


def kinds(score):
    return [f["kind"] for f in score["flags"]]


# ---- signs keep their timing ----------------------------------------------------------------
def test_key_after_the_last_note_holds_from_the_next_bar():
    doc = page([[one_staff(
        {"events": [note("a", 0, 1, 0)], "signs": [*START, key(-1, onset="1")]},
        {"events": [note("b", 0, 1, 0)]},
    )]])  # fmt: skip
    score = build_score([doc])
    assert pitches(score, bar=1) == [("B", -1, 4)]
    second = next(m for m in score["measures"] if m["bar"] == 1)
    assert {"onset": "0", "kind": "key", "value": {"fifths": -1}} in second["changes"]


def test_clef_before_the_barline_is_a_change_of_the_next_bar():
    bass = {"kind": "clef", "onset": "1", "value": {"sign": "F", "line": 4, "octave": 0}}
    doc = page([[one_staff(
        {"events": [note("a", 0, 1, 0)], "signs": [*START, bass]},
        {"events": [note("b", 0, 1, 0)]},
    )]])  # fmt: skip
    score = build_score([doc])
    first, second = score["measures"]
    assert [c["kind"] for c in first["changes"]] == ["clef", "key", "time"]
    assert second["changes"][0] == {"onset": "0", "kind": "clef", "value": bass["value"]}
    assert pitches(score, bar=1) == [("D", 0, 3)]


def test_time_change_keeps_its_onset():
    doc = page([[one_staff(
        {"events": [note("a", 0, "1/2", 0)], "signs": [TREBLE, key(0), time(2, 4)]},
        {"events": [note("b", 0, "1/4", 0), note("c", "1/4", "1/8", 0)],
         "signs": [time(3, 8, onset="1/4")]},
    )]])  # fmt: skip
    second = build_score([doc])["measures"][1]
    assert second["changes"] == [
        {"onset": "1/4", "kind": "time", "value": {"beats": 3, "beat_type": 8}}
    ]


def test_grace_notes_read_in_written_order():
    """In G major a natural on the second of two F grace notes leaves the first F sharp."""
    doc = page([[one_staff({
        "events": [
            note("g1", 0, "1/16", 4, grace=True),
            note("g2", 0, "1/16", 4, grace=True, acc={4: "natural"}),
            note("m", 0, 1, 4),
        ],
        "signs": [TREBLE, key(1), time(4, 4)],
    })]])  # fmt: skip
    assert pitches(build_score([doc])) == [("F", 1, 5), ("F", 0, 5), ("F", 0, 5)]


def test_polymetric_bar_keeps_each_parts_time():
    a = one_staff(
        {"events": [note("a", 0, "1/2", 0)], "signs": [TREBLE, key(0), time(2, 4)]},
        {"events": [note("b", 0, "1/2", 0)], "signs": [time(4, 8)]},
    )
    b = one_staff(
        {"events": [note("c", 0, "1/2", 0)], "signs": [TREBLE, key(0), time(2, 4)]},
        {"events": [note("d", 0, "3/4", 0)], "signs": [time(12, 16)]},
    )
    score = build_score([page([[a, b]])])
    times = {
        m["part"]: c["value"] for m in score["measures"] if m["bar"] == 1 for c in m["changes"]
    }
    assert times == {"P1": {"beats": 4, "beat_type": 8}, "P2": {"beats": 12, "beat_type": 16}}


# ---- ties ---------------------------------------------------------------------------------
def test_tie_flag_reaches_into_the_next_bar():
    first = note("a", 0, 1, 0)
    first["notes"][0]["tie"] = True
    doc = page(
        [[one_staff({"events": [first], "signs": START}, {"events": [note("b", 0, 1, 0)]})]],
        spans=False,
    )
    tie = build_score([doc])["measures"][0]["events"][0]["notes"][0]
    assert tie["tie_to"] not in (None, "unresolved")


def test_ties_across_a_system_break_follow_their_voices():
    """Two ties leave a system on B4 in voice 1 (natural) and B flat 4 in voice 2; the
    continuations come in the other order. Each voice keeps its pitch."""
    up = note("u", 0, 1, 0, voice=1, acc={0: "natural"})
    down = note("d", 0, 1, 0, voice=2, acc={0: "flat"})
    out = {
        "events": [up, down],
        "signs": START,
        "spans": [span("t1", "tie", start="un0", open_=["right"]),
                  span("t2", "tie", start="dn0", open_=["right"])],
    }  # fmt: skip
    up2, down2 = note("u2", 0, 1, 0, voice=1), note("d2", 0, 1, 0, voice=2)
    back = {
        "events": [up2, down2],
        "signs": [TREBLE],
        "spans": [span("t4", "tie", end="d2n0", open_=["left"]),
                  span("t3", "tie", end="u2n0", open_=["left"])],
    }  # fmt: skip
    score = build_score([page([[one_staff(out)], [one_staff(back)]])])
    voices = {
        e["voice"]: n["alter"]
        for m in score["measures"]
        if m["bar"] == 1
        for e in m["events"]
        for n in e["notes"]
    }
    assert voices == {1: 0, 2: -1}


def test_tie_against_a_printed_accidental_is_a_slur():
    f = files()
    page_in = truth_input.prepare(*(f[k] for k in truth_input.FILES))
    second_e2 = next(
        n
        for c in page_in[1]["cells"]
        for e in c["events"]
        for n in e["notes"]
        if n["position"] == -6 and e["onset"] == "0" and e["duration"] == "3/4"
        and c["cell"] == "c18"
    )  # fmt: skip
    second_e2["accidental"] = "sharp"
    score = build_score([page_in])
    assert notes(score, "P3", 4)[0][4] is False  # no tie into E sharp
    assert notes(score, "P3", 5)[0][1:3] == ("E", 1)
    assert "tie" in kinds(score)


def _cello_tie(f):
    """The fixture's E2 tie in the cello, bar 5 to bar 6, and its two noteheads."""
    curve = next(m for m in f["symbols"]["marks"] if m["cls"] == "curve" and m["cell"] == "c17")
    heads = [m for m in f["symbols"]["marks"] if m["cls"].startswith("notehead")
             and m["cell"] in ("c17", "c18") and m["position"] == -6]  # fmt: skip
    return curve, sorted(heads, key=lambda m: m["box"][0])


def _place(curve, p0, p3):
    curve["geometry"]["points"] = [p0, [p0[0] + 10, p0[1]], [p3[0] - 10, p3[1]], p3]
    pts = curve["geometry"]["points"]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    curve["box"] = [min(xs), min(ys), max(xs), max(ys)]


def test_slur_above_two_equal_notes_is_not_a_tie():
    f = files()
    curve, (a, b) = _cello_tie(f)
    p0, p3 = curve["geometry"]["points"][0], curve["geometry"]["points"][3]
    _place(curve, [p0[0], p0[1] - 2 * 21.26 - 10], [p3[0], p3[1] - 2 * 21.26 - 10])
    score = build_score([truth_input.prepare(*(f[k] for k in truth_input.FILES))])
    assert notes(score, "P3", 4)[0][4] is False
    assert any(s["kind"] == "slur" and s["part"] == "P3" for s in score["spans"])


@pytest.mark.parametrize("height, tie", [(0.89, True), (0.91, False)])
def test_close_tie_or_slur_is_flagged(height, tie):
    f = files()
    curve, (a, b) = _cello_tie(f)
    ss = 21.26
    ya = (a["box"][1] + a["box"][3]) / 2 - height * ss
    _place(curve, [(a["box"][0] + a["box"][2]) / 2, ya], [(b["box"][0] + b["box"][2]) / 2, ya])
    score = build_score([truth_input.prepare(*(f[k] for k in truth_input.FILES))])
    assert notes(score, "P3", 4)[0][4] is tie
    assert any("between tie and slur" in x["detail"] for x in score["flags"])


def test_tie_between_two_chord_notes_is_flagged():
    """Both cello bars hold E2 and B2; a curve between the two heads could tie either."""
    f = files()
    curve, (a, b) = _cello_tie(f)
    ss = 21.26
    page_in = list(truth_input.prepare(*(f[k] for k in truth_input.FILES)))
    for head in (a, b):
        extra = copy.deepcopy(head)
        extra["id"] = head["id"] + "x"
        extra["position"] = -4
        extra["box"] = [extra["box"][0], head["box"][1] - ss, extra["box"][2], head["box"][3] - ss]
        f["symbols"]["marks"].append(extra)
        ev = next(e for c in page_in[1]["cells"] for e in c["events"] for n in e["notes"]
                  if n["head"] == head["id"])  # fmt: skip
        ev["notes"].append({**ev["notes"][0], "id": extra["id"] + "n", "head": extra["id"],
                            "position": -4})  # fmt: skip
        ev["marks"].append(extra["id"])
    mid = (a["box"][1] + a["box"][3]) / 2 - ss / 2
    _place(curve, [a["box"][2] + 5, mid], [b["box"][0] - 5, mid])
    score = build_score([tuple(page_in)])
    assert any("of the chord" in x["detail"] for x in score["flags"])


def test_given_pitch_wins_over_a_missing_clef():
    """Truth events keep their pitches (the official round trip's input): when a clef mark
    is missing, the pitches stay and a flag says the staff positions disagree."""
    f = files()
    change = next(m for m in f["symbols"]["marks"] if m["cls"] == "clef.c.change")
    f["symbols"]["marks"].remove(change)
    del f["truth"]["marks"][change["id"]]
    layout, events, text, symbols = truth_input.prepare(*(f[k] for k in truth_input.FILES))
    given = formats.load(FIXTURE / "pages" / "0001" / "events.json")
    pitch = {n["id"]: n for c in given["cells"] for e in c["events"] for n in e["notes"]}
    for c in events["cells"]:
        for e in c["events"]:
            for n in e["notes"]:
                for k in ("step", "alter", "octave"):
                    n[k] = pitch[n["id"]][k]
    score = build_score([(layout, events, text, symbols)])
    assert [p[1:4] for p in notes(score, "P3", 1)] == [("G", 0, 2), ("D", 0, 4), ("E", 0, 4)]
    assert "pitch" in kinds(score)


# ---- multi-bar rests, parts, bar numbers, endings -------------------------------------------
def test_multibar_rest_bars_last_the_metre():
    """A two-bar rest whose event says one bar of 3/4 is written as two bars of 3/4."""
    doc = page([[one_staff(
        {"events": [note("a", 0, "3/4", 0)], "signs": [TREBLE, key(0), time(3, 4)]},
        {"events": [rest("r", 0, "3/4", whole_bars=2)], "count": 2},
    )]])  # fmt: skip
    score = build_score([doc])
    rests = [e["duration"] for m in score["measures"] if m["bar"] > 0 for e in m["events"]]
    assert rests == ["3/4", "3/4"]
    assert "multi-bar rest" in kinds(score)


def test_family_name_alone_is_ambiguous():
    """Parts "Violin" and "Violin II"; a later system shows one staff named "Violin": the
    name does not say which violin, so the choice is flagged."""
    first = [
        one_staff({"events": [note("a", 0, 1, 0)], "signs": START}, name="Violin"),
        one_staff({"events": [note("b", 0, 1, 0)], "signs": START}, name="Violin II"),
    ]
    second = [one_staff({"events": [note("c", 0, 1, 0)], "signs": [TREBLE]}, name="Violin")]
    score = build_score([page([first, second])])
    assert "parts" in kinds(score)


def test_printed_bar_number_belongs_to_its_column():
    """System 2's number 5 stands over its second bar."""
    cells = [{"events": [note(f"n{i}", 0, 1, 0)], "signs": START if i == 0 else []}
             for i in range(3)]  # fmt: skip
    second = [{"events": [note(f"m{i}", 0, 1, 0)], "signs": [TREBLE] if i == 0 else []}
              for i in range(3)]  # fmt: skip
    doc = page([[one_staff(*cells)], [one_staff(*second)]], bar_numbers={1: ("5", 1)})
    score = build_score([doc])
    assert [b["number"] for b in score["bars"]] == ["1", "2", "3", "4", "5", "6"]


def test_misread_bar_number_between_two_others_is_left_out():
    systems = []
    for s in range(4):
        cells = [{"events": [note(f"n{s}{i}", 0, 1, 0)],
                  "signs": (START if s == 0 else [TREBLE]) if i == 0 else []}
                 for i in range(3)]  # fmt: skip
        systems.append([one_staff(*cells)])
    # bars of other widths on each system, as a solo part has them
    widths = {s: 200 - 10 * s for s in range(4)}
    doc = page(systems, bar_numbers={1: ("4", 0), 2: ("70", 0), 3: ("10", 0)}, widths=widths)
    score = build_score([doc])
    assert [b["number"] for b in score["bars"]] == [str(i) for i in range(1, 13)]
    assert "bar numbers" in kinds(score)


def test_misread_single_bar_number_at_the_start_of_a_piece_is_flagged():
    cells = [{"events": [note(f"n{i}", 0, 1, 0)], "signs": START if i == 0 else []}
             for i in range(3)]  # fmt: skip
    second = [{"events": [note(f"m{i}", 0, 1, 0)], "signs": [TREBLE] if i == 0 else []}
              for i in range(3)]  # fmt: skip
    doc = page([[one_staff(*cells)], [one_staff(*second)]], bar_numbers={1: ("40", 0)})
    score = build_score([doc])
    assert any("first bar" in x["detail"] for x in score["flags"])


def test_unnumbered_pickup_is_bar_zero():
    doc = page([[one_staff(
        {"events": [note("a", 0, "1/4", 0)], "signs": [TREBLE, key(0), time(3, 4)]},
        {"events": [note("b", 0, "3/4", 0)]},
    )]])  # fmt: skip
    assert [b["number"] for b in build_score([doc])["bars"]] == ["0", "1"]


def test_ending_ranges():
    assert _ending_numbers("1-3") == [1, 2, 3]
    assert _ending_numbers("1.–3.") == [1, 2, 3]
    assert _ending_numbers("1, 2.") == [1, 2]


# ---- transposition --------------------------------------------------------------------------
def test_transposing_names():
    for name in ("Cl. in B♭", "Clarinet in B flat", "Horn in F", "Contrabass", "Tpt."):
        assert is_transposing(name), name
    for name in ("Bassoon", "Violin II", "Viola", "Violoncello", "Basso continuo"):
        assert not is_transposing(name), name


def test_writer_writes_a_transposing_name_at_written_pitch():
    doc = page([[one_staff({"events": [note("a", 0, 1, 0)], "signs": START})]])
    score = build_score([doc])
    score["parts"][0]["name"] = "Cl. in B♭"
    root = etree.fromstring(musicxml(score).encode())
    assert root.find(".//transpose") is None
    assert [root.findtext(".//pitch/step"), root.findtext(".//pitch/octave")] == ["B", "4"]


def test_unnamed_parts_of_a_large_ensemble_are_flagged_as_written_pitch():
    """Five parts or more and no name read: a transposing instrument may be among them."""
    for n, flagged in ((4, False), (5, True)):
        doc = page([[one_staff({"events": [note(f"a{k}", 0, 1, 0)], "signs": START})
                     for k in range(n)]])  # fmt: skip
        score = build_score([doc])
        assert ("transposition" in kinds(score)) is flagged, n
        names = etree.fromstring(musicxml(score).encode()).iter("part-name")
        assert [x.text for x in names] == [f"Part {k + 1}" for k in range(n)]


# ---- the writer and the score checks --------------------------------------------------------
def _small_score():
    doc = page([[one_staff({"events": [note("a", 0, 1, 0)], "signs": START}),
                 one_staff({"events": [note("b", 0, 1, 0)], "signs": START})]])  # fmt: skip
    return build_score([doc])


def test_part_ids_give_unique_xml_ids():
    score = _small_score()
    for p, new in zip(score["parts"], ("1", "P1"), strict=True):
        for m in score["measures"]:
            if m["part"] == p["id"]:
                m["part"] = new
        p["id"] = new
    xml = musicxml(score)
    ids = [e.get("id") for e in etree.fromstring(xml.encode()).iter("score-part")]
    assert len(set(ids)) == 2
    assert checks.xsd_problems(xml) == []


def test_empty_bar_is_invalid_but_written_as_a_rest(tmp_path):
    score = _small_score()
    score["measures"][0]["events"] = []
    formats.dump(score, tmp_path / "score.json")
    assert any("no events" in p for p in formats.validate_file(tmp_path / "score.json"))
    xml = musicxml(score)
    assert checks.xsd_problems(xml) == []
    assert etree.fromstring(xml.encode()).find("part/measure/note/rest") is not None
    assert any(f["kind"] == "export" and "no events" in f["detail"] for f in score["flags"])


def test_tie_into_another_part_is_invalid(tmp_path):
    score = _small_score()
    a = score["measures"][0]["events"][0]["notes"][0]
    b = score["measures"][1]["events"][0]["notes"][0]
    a["tie"], a["tie_to"] = True, b["id"]
    formats.dump(score, tmp_path / "score.json")
    assert any("tie_to" in p for p in formats.validate_file(tmp_path / "score.json"))


def test_unwritable_duration_becomes_tied_notes():
    doc = page([[one_staff({"events": [note("a", 0, "9/16", 0), rest("r", "9/16", "7/16")],
                            "signs": START})]])  # fmt: skip
    xml = musicxml(build_score([doc]))
    root = etree.fromstring(xml.encode())
    assert checks.xsd_problems(xml) == []
    assert all(n.find("type") is not None for n in root.iter("note"))
    pitched = [n for n in root.iter("note") if n.find("pitch") is not None]
    assert [n.findtext("type") for n in pitched] == ["half", "16th"]
    assert [t.get("type") for n in pitched for t in n.iter("tie")] == ["start", "stop"]
    assert sum(Fraction(x) for x in pieces(Fraction(9, 16))) == Fraction(9, 16)


# ---- local problems flag and go on ----------------------------------------------------------
def test_unreadable_marks_are_flagged_and_the_score_still_comes_out():
    """A key signature of a sharp and a flat, a percussion clef and a time signature of one
    digit on system 2 of the violin: each is flagged, the key and clef before hold, and every
    bar is still written."""
    f = files()
    sharp = next(m for m in f["symbols"]["marks"]
                 if m["cls"] == "accidental.sharp" and m["cell"] == "c10")  # fmt: skip
    flat = {**sharp, "id": "mflat", "cls": "accidental.flat"}
    clef = next(m for m in f["symbols"]["marks"] if m["cls"] == "clef.g" and m["cell"] == "c10")
    clef["cls"] = "clef.percussion"
    digit = {**sharp, "id": "mdigit", "cls": "timesig.7", "position": None,
             "box": [600.0, 820.0, 620.0, 850.0], "cell": "c10"}  # fmt: skip
    f["symbols"]["marks"] += [flat, digit]
    layout, events, text, symbols = truth_input.prepare(*(f[k] for k in truth_input.FILES))
    for c in events["cells"]:
        del c["signs"]  # the signs read from the marks, as for truth events
    score = build_score([(layout, events, text, symbols)])
    unread = [x["detail"] for x in score["flags"] if x["kind"] == "unread mark"]
    assert len(unread) == 3, unread
    assert len(score["measures"]) == 18
    assert notes(score, "P1", 3)[3][1:4] == ("F", 1, 5)  # one sharp and the treble clef hold


# ---- messy predicted input: flagged, written as near as possible, never an exception -------
def test_very_short_and_unwritable_durations():
    """A 256th, a duration below a 1024th and one no note values write (1/37): each is
    written (the last two as the nearest multiple of a 1024th, flagged), the bar is not
    lost."""
    doc = page([[one_staff({"events": [
        note("a", 0, "1/256", 0), note("b", "1/256", "1/4096", 2), note("c", "1/2", "1/37", 4)],
        "signs": START})]])  # fmt: skip
    score = build_score([doc])
    xml = musicxml(score)
    root = etree.fromstring(xml.encode())
    assert checks.xsd_problems(xml) == []
    pitched = [n for n in root.iter("note") if n.find("pitch") is not None]
    assert pitched[0].findtext("type") == "256th"
    assert all(n.find("type") is not None for n in pitched)
    export = [f["detail"] for f in score["flags"] if f["kind"] == "export"]
    assert len(export) == 2, export


def test_zero_and_negative_durations_are_left_out():
    doc = page([[one_staff({"events": [
        note("a", 0, "1/2", 0), note("b", "1/2", "0", 2), note("c", "1/2", "-1/4", 4),
        note("d", "1/2", "1/2", 1)], "signs": START})]])  # fmt: skip
    score = build_score([doc])
    assert [len(e["notes"]) for e in score["measures"][0]["events"]] == [1, 1]
    assert [f["kind"] for f in score["flags"]].count("duration") == 2
    assert checks.xsd_problems(musicxml(score)) == []


def test_overlapping_voice_and_overfull_bar_are_flagged_and_written():
    doc = page([[one_staff({"events": [
        note("a", 0, "3/4", 0), note("b", "1/2", "3/4", 2)], "signs": START})]])  # fmt: skip
    score = build_score([doc])
    kinds_ = [f["kind"] for f in score["flags"]]
    assert "voice" in kinds_ and "bar length" in kinds_
    assert checks.xsd_problems(musicxml(score)) == []


def test_writer_survives_a_score_model_with_raw_problems():
    """Zero durations, a grace note of an odd value and a measure without events written
    straight into a score model: flags, a valid file."""
    score = _small_score()
    events = score["measures"][0]["events"]
    events.append({**events[0], "id": "ez", "onset": "1/2", "duration": "0", "notes": []})
    events.append({**events[0], "id": "eg", "grace": True, "duration": "1/7",
                   "notes": [{**events[0]["notes"][0], "id": "ng", "tie": False,
                              "tie_to": None}]})  # fmt: skip
    score["measures"][1]["events"] = []
    xml = musicxml(score)
    assert checks.xsd_problems(xml) == []
    assert len([f for f in score["flags"] if f["kind"] == "export"]) == 2


def test_writer_survives_an_empty_part():
    score = _small_score()
    score["measures"] = [m for m in score["measures"] if m["part"] == score["parts"][0]["id"]]
    xml = musicxml(score)
    assert checks.xsd_problems(xml) == []
    assert len(etree.fromstring(xml.encode()).findall("part")) == 2
