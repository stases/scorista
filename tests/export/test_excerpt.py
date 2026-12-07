"""Engraved excerpts, audition and review share the exported notes."""

import copy
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from scorista.export import musicxml
from scorista.export.excerpt import digest, duration_words, excerpt, next_change, play
from scorista.stitch import build_score

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests/stitch"), str(ROOT / "scripts/score")]
import checks  # noqa: E402
from edits import build, files  # noqa: E402
from mini import TREBLE, key, note, page, time  # noqa: E402


def synthetic(*cells):
    return build_score([page([[dict(cells=list(cells))]])])


def test_trio_excerpt_uses_the_export_notes_and_carries_state():
    score = build(files())
    full = ET.fromstring(musicxml(score))
    xml, order = excerpt(score, "P1", 2, 3)
    clip = ET.fromstring(xml)
    assert len(clip.findall("part")) == len(clip.findall("part-list/score-part")) == 1
    assert checks.xsd_problems(xml) == []
    attrs = clip.find("part/measure/attributes")
    assert [attrs.findtext(p) for p in ("key/fifths", "clef/sign", "time/beats")] == ["1", "G", "3"]
    expected = [n for m in full.findall("part[@id='P1']/measure")[2:4] for n in m.findall("note")]
    got = clip.findall(".//note")
    assert len(got) == len(order) == len(expected)
    for n, source, full_note in zip(got, order, expected, strict=True):
        assert n.attrib.pop("id") == source
        n.tail = full_note.tail
        assert ET.tostring(n) == ET.tostring(full_note)
    assert all("id" not in n.attrib for n in full.iter("note"))


def test_excerpt_orders_chords_rests_and_split_durations():
    from mini import rest

    score = synthetic(
        dict(
            signs=[TREBLE],
            events=[
                note("a", 0, "5/8", 0, 2),
                rest("b", "5/8", "1/8"),
                note("c", 0, "1/8", -2, voice=2),
            ],
        )
    )
    xml, order = excerpt(score, "P1", 0, 0)
    rows = ET.fromstring(xml).findall(".//note")
    assert len(rows) == len({n.get("id") for n in rows}) == len(order)
    assert order == ["n1", "n2", "n1", "n2", "e3", "n3"]
    assert checks.xsd_problems(xml) == []


def test_play_tie_octave_clip_boundary_and_printed_tempo():
    score = synthetic(
        dict(signs=[TREBLE, key(0)], events=[note("a", 0, 1, 0)]), dict(events=[note("b", 0, 1, 0)])
    )
    first, second = score["measures"]
    first["events"][0]["notes"][0].update(tie=True, tie_to="n2")
    score["spans"].append(
        dict(
            id="s",
            part="P1",
            kind="8va",
            start=dict(bar=0, onset="0", note=None),
            end=dict(bar=1, onset="1", note=None),
        )
    )
    assert play(score, ["P1"], 0, 1) == dict(
        tempo=84,
        tempo_source="assumed",
        length="2",
        notes=[dict(part="P1", midi=83, start="0", duration="2", key="n1")],
    )
    first["directions"].append(dict(kind="tempo", onset="0", text="♩ = 108", placement="above"))
    clipped = play(score, "all", 1, 1)
    assert (clipped["tempo"], clipped["tempo_source"], clipped["length"]) == (108, "printed", "1")
    assert clipped["notes"] == [dict(part="P1", midi=83, start="0", duration="1", key="n2")]


def test_digest_changes_only_for_notes_layer():
    original = synthetic(dict(signs=[TREBLE], events=[note("a", 0, "1/4", 0)]))
    before = digest(original, "P1", 0, 1)
    assert len(before) == 64
    for target, key_, value in [
        ("note", "step", "C"),
        ("note", "tie", True),
        ("event", "duration", "1/2"),
        ("event", "onset", "1/8"),
        ("event", "grace", True),
        ("event", "articulations", ["accent"]),
    ]:
        score = copy.deepcopy(original)
        event = score["measures"][0]["events"][0]
        (event if target == "event" else event["notes"][0])[key_] = value
        assert (digest(score, "P1", 0, 1) == before) == (key_ == "articulations")


@pytest.mark.parametrize(
    ("value", "words"),
    [
        ("1", "Fits the bar · 4 of 4 beats"),
        ("7/8", "3½ of 4 beats · This bar is an eighth note short."),
        ("5/4", "5 of 4 beats · This bar is a quarter note too long."),
    ],
)
def test_duration_words(value, words):
    score = synthetic(dict(signs=[TREBLE, time(4, 4)], events=[note("a", 0, value, 0)]))
    assert duration_words(score, "P1", 0, 1) == dict(
        total=value, expected="1", meter=dict(beats=4, beat_type=4), source="printed", words=words
    )


def test_unknown_meter_is_distinct_from_export_fallback():
    score = synthetic(dict(signs=[TREBLE], events=[note("a", 0, "1", 0)]))
    assert duration_words(score, "P1", 0, 1) == dict(
        total="1",
        expected=None,
        meter=None,
        source="unknown",
        words="4 quarter beats. The app found no time signature.",
    )


def test_review_manifest_is_optional_and_valid_musicxml():
    score = build(files())
    manifest = dict(
        version=1,
        revision=3,
        goal="notes",
        parts={"P1": dict(checked=[[1, 2]], unchecked=[[3, 6]], doubtful=[], edited=[[2, 2]])},
        questions_open=[],
    )
    path = "./identification/miscellaneous/miscellaneous-field[@name='scorista-review']"
    assert ET.fromstring(musicxml(score)).find(path) is None
    reviewed = musicxml(score, review=manifest)
    assert json.loads(ET.fromstring(reviewed).findtext(path)) == manifest
    assert checks.xsd_problems(reviewed) == []


def test_octave_line_continues_at_excerpt_start():
    score = synthetic(*[dict(signs=[TREBLE], events=[note(name, 0, 1, 0)]) for name in "abc"])
    score["spans"].append(
        dict(
            id="s",
            part="P1",
            kind="8va",
            start=dict(bar=0, onset="0", note=None),
            end=dict(bar=2, onset="1", note=None),
        )
    )
    xml, _ = excerpt(score, "P1", 1, 1)
    m = ET.fromstring(xml).find("part/measure")
    assert [line.get("type") for line in m.iter("octave-shift")] == ["down", "stop"]
    assert m.findtext("note/pitch/octave") == "5"


def test_next_change_follows_the_ink_on_each_piano_staff_across_pages():
    from test_parts import ALTO, BASS

    def row(prefix, signs):
        return {
            "cells": [
                dict(events=[note(prefix + str(i), 0, 1, 0)], signs=value)
                for i, value in enumerate(signs)
            ]
        }

    def piano(k, upper, lower):
        return page([[row("u", upper), row("l", lower)]], k=k, groups={0: [("brace", [0, 1])]})

    pages = [
        piano(0, [[TREBLE], [], [key(-1)]], [[BASS], [ALTO], []]),
        piano(1, [[TREBLE], [time(3, 4)], []], [[BASS], [], [key(0)]]),
    ]
    # An edit introduces an earlier time and hides the later printed time in the export.
    edit = dict(
        page=0, cell="p0c0.0.1", kind="time", value=dict(beats=2, beat_type=4), through="end"
    )
    for score in [build_score(pages), build_score(pages, overrides={"changes": [edit]})]:
        assert len(score["parts"]) == 1
        assert next_change(score, "P1", 0, 1) == dict(clef=3, key=2, time=4)
        assert next_change(score, "P1", 0, 2) == dict(clef=1, key=5, time=None)
        assert next_change(score, "P1", 2, 1) == dict(clef=3, key=None, time=4)
        assert next_change(score, "P1", 5, 2) == dict(clef=None, key=None, time=None)
