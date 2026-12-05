"""The score walker (`source.walk`) on small MEI scores: tuplets without a ratio, Verovio's
empty gap spaces, chord notes low to high."""

from fractions import Fraction

import pytest

from scorista.generator import source

HEAD = """<?xml version="1.0" encoding="UTF-8"?>
<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1"><music><body><mdiv><score>
<scoreDef meter.count="2" meter.unit="4"><staffGrp>
<staffDef xml:id="P1" n="1" lines="5" clef.shape="G" clef.line="2"/>
</staffGrp></scoreDef><section><measure xml:id="m1" n="1"><staff xml:id="s1" n="1">
<layer xml:id="l1" n="1">"""
FOOT = "</layer></staff></measure></section></score></mdiv></body></music></mei>"


def walk(layer: str, musicxml: str | None = None):
    score = source.walk(HEAD + layer + FOOT, musicxml and musicxml.encode())
    return score.bars[0].staves["1"].events


def test_tuplet_without_ratio_is_timed_by_the_musicxml():
    # Verovio drops num and numbase of a tuplet whose number MusicXML does not print
    layer = (
        '<tuplet xml:id="t1">'
        + "".join(f'<note xml:id="xn{k}" pname="c" oct="5" dur="8"/>' for k in (1, 2, 3))
        + '</tuplet><note xml:id="xn4" pname="d" oct="5" dur="4"/>'
    )
    notes = "".join(
        f'<note id="xn{k}"><pitch><step>C</step><octave>5</octave></pitch><type>eighth</type>'
        "<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes>"
        "</time-modification></note>"
        for k in (1, 2, 3)
    )
    xml = (
        f"<score-partwise><part>{notes}"
        '<note id="xn4"><pitch><step>D</step><octave>5</octave></pitch><type>quarter</type>'
        "</note></part></score-partwise>"
    )
    events = walk(layer, xml)
    assert [e.onset for e in events] == [0, Fraction(1, 12), Fraction(1, 6), Fraction(1, 4)]
    assert all(e.duration == Fraction(1, 12) for e in events[:3])


def _eighths(tuplet: str, note_xml: str):
    """Three eighths in a tuplet element `tuplet`, then a quarter; the MusicXML notes of the
    three from `note_xml` at 6 divisions per quarter."""
    layer = (
        tuplet
        + "".join(f'<note xml:id="xn{k}" pname="c" oct="5" dur="8"/>' for k in (1, 2, 3))
        + '</tuplet><note xml:id="xn4" pname="d" oct="5" dur="4"/>'
    )
    notes = "".join(
        f'<note id="xn{k}"><pitch><step>C</step><octave>5</octave></pitch>{note_xml}'
        "<type>eighth</type></note>"
        for k in (1, 2, 3)
    )
    xml = (
        "<score-partwise><part><measure><attributes><divisions>6</divisions></attributes>"
        f"{notes}"
        '<note id="xn4"><pitch><step>D</step><octave>5</octave></pitch><duration>6</duration>'
        "<type>quarter</type></note></measure></part></score-partwise>"
    )
    return walk(layer, xml)


@pytest.mark.parametrize("tuplet", ['<tuplet xml:id="t1">', '<tuplet xml:id="t1" num="3">'])
def test_tuplet_with_incomplete_ratio_is_timed_by_musicxml_duration(tuplet):
    # no time-modification: only <duration> 2 at 6 divisions per quarter says 1/12
    events = _eighths(tuplet, "<duration>2</duration>")
    assert [e.onset for e in events] == [0, Fraction(1, 12), Fraction(1, 6), Fraction(1, 4)]
    assert all(e.duration == Fraction(1, 12) for e in events[:3])


def test_tuplet_timing_that_cannot_be_established_fails_loudly():
    with pytest.raises(source.ScoreError, match="no MusicXML duration or time-modification"):
        _eighths('<tuplet xml:id="t1">', "")
    disagree = (
        "<duration>3</duration><time-modification><actual-notes>3</actual-notes>"
        "<normal-notes>2</normal-notes></time-modification>"
    )
    with pytest.raises(source.ScoreError, match="MusicXML duration 1/8, time-modification 1/12"):
        _eighths('<tuplet xml:id="t1" numbase="2">', disagree)


def test_tuplet_without_ratio_and_without_musicxml_fails_loudly():
    layer = '<tuplet xml:id="t1"><note xml:id="a" pname="c" oct="5" dur="8"/></tuplet>'
    with pytest.raises(source.ScoreError, match="tuplet without num and numbase"):
        walk(layer)


def test_empty_gap_space_takes_no_time():
    layer = (
        '<space xml:id="g0" dur.ppq="0"/><note xml:id="a" pname="c" oct="5" dur="4"/>'
        '<note xml:id="b" pname="d" oct="5" dur="4"/>'
    )
    assert [e.onset for e in walk(layer)] == [0, Fraction(1, 4)]
    with pytest.raises(source.ScoreError, match="has no duration"):
        walk('<space xml:id="g1" dur.ppq="3"/><note xml:id="a" pname="c" oct="5" dur="2"/>')


def test_chord_notes_low_to_high():
    layer = (
        '<chord xml:id="c1" dur="2"><note xml:id="hi" pname="b" oct="3"/>'
        '<note xml:id="lo" pname="f" oct="3" accid="s"/></chord>'
    )
    (event,) = walk(layer)
    assert [(n.step, n.octave, n.alter) for n in event.notes] == [("F", 3, 1), ("B", 3, 0)]
    assert [n.sources for n in event.notes] == [["lo"], ["hi"]]
