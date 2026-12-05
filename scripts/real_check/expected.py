"""What a page's MusicXML says should be read, per bar (system, part, bar).

The LEGATO MusicXML is a MuseScore 3.6 export with the page's own system breaks: a system
starts at the first measure and at every `new-system` or `new-page` print, and every system has
all parts as staff rows.

- notehead: every <note> with <pitch>, not grace, not cue, not print-object="no".
- `seq`: the bar's notehead positions in reading order: chords by onset, each chord from its
  lowest note. Position 0 is the middle line, +1 per line or space upwards:
  diatonic(note) - diatonic(clef pitch) + 2 * (clef line - 3), clef pitch G4, F3 or C4 shifted
  by <clef-octave-change>, with the clef in force at that note.
- rest: every visible <rest>. accidental: every <accidental> of a counted note, plus the key
  signature: |fifths| at every system start, and at a key change inside a system the new
  |fifths| plus the cancelling naturals. clef: one per staff at a system start, plus every later
  <clef>. flag: one per chord of an eighth or shorter without <beam>. beam: every 'begin' or
  hook at any level. dot: every <dot/> of a counted note. curve: ties and slurs: every start,
  plus a stop whose start lies in another system (the half curve at a system start). ledger:
  per chord, the lines its outermost notes need beyond +-6. staccato: staccato and
  staccatissimo.
- `unreliable`: why a bar's sequence cannot be trusted: more than one voice, <backup> or
  <forward>, grace, cue or hidden notes, a clef change after the first note, tremolo or arpeggio
  marks, or a position that disagrees with MuseScore's own <default-y> (pos = 4 + y / 5, up to
  a constant per staff row).
"""

from __future__ import annotations

import statistics
import xml.etree.ElementTree as ET
from collections import Counter

STEPS = "CDEFGAB"
CLEF_PITCH = {"G": ("G", 4), "F": ("F", 3), "C": ("C", 4)}
SHORT = {"eighth", "16th", "32nd", "64th", "128th"}
GROUPS = (
    "notehead",
    "rest",
    "accidental",
    "clef",
    "flag",
    "beam",
    "dot",
    "curve",
    "ledger",
    "staccato",
)


def diatonic(step: str, octave: int) -> int:
    return octave * 7 + STEPS.index(step)


def position(step: str, octave: int, clef: tuple[str, int, int]) -> int:
    """Staff position of a pitch under clef (sign, line, octave change)."""
    sign, line, octave_change = clef
    clef_step, clef_octave = CLEF_PITCH[sign]
    return (
        diatonic(step, octave) - diatonic(clef_step, clef_octave + octave_change) + 2 * (line - 3)
    )


def ledger_count(positions) -> int:
    hi, lo = max(positions), min(positions)
    return ((hi - 6) // 2 + 1 if hi >= 6 else 0) + ((-lo - 6) // 2 + 1 if lo <= -6 else 0)


def systems_of(measures) -> list[tuple[int, int]]:
    """(system, bar in system) of every measure."""
    out = []
    for i, m in enumerate(measures):
        breaks = any("yes" in (p.get("new-system"), p.get("new-page")) for p in m.findall("print"))
        if i == 0 or breaks:
            out.append((out[-1][0] + 1 if out else 0, 0))
        else:
            out.append((out[-1][0], out[-1][1] + 1))
    return out


def read_clef(el) -> tuple[str, int, int]:
    sign = el.findtext("sign")
    line = int(el.findtext("line", "3" if sign == "C" else "2"))
    return sign, line, int(el.findtext("clef-octave-change", "0"))


class Part:
    """What carries over from bar to bar within one part."""

    def __init__(self):
        self.clef = ("G", 2, 0)
        self.fifths = 0
        self.open_ties: dict = {}  # (step, octave) -> system of the start
        self.open_slurs: dict = {}  # number -> system of the start


def read_bar(m, part: Part, system: int, sys_start: bool) -> dict:
    c, flags = Counter(), Counter()
    chords = []  # (onset, positions)
    chord: list[int] = []
    chord_onset = 0
    onset = 0
    voices = set()
    seen_note = False
    offsets = []  # default-y position minus derived position, per note

    def close_chord():
        if chord:
            c["ledger"] += ledger_count(chord)
            chords.append((chord_onset, sorted(chord)))

    if sys_start:
        c["clef"] += 1
    for el in m:
        if el.tag == "attributes":
            k = el.find("key/fifths")
            if k is not None:
                new = int(k.text)
                if (not sys_start or seen_note) and new != part.fifths:
                    if (new > 0) != (part.fifths > 0) and part.fifths != 0:
                        c["accidental"] += abs(part.fifths)  # cancelling naturals
                    elif abs(new) < abs(part.fifths):
                        c["accidental"] += abs(part.fifths) - abs(new)
                    c["accidental"] += abs(new)
                part.fifths = new
            cl = el.find("clef")
            if cl is not None:
                if not (sys_start and not seen_note):  # else it replaces the system-start clef
                    c["clef"] += 1
                    if seen_note:
                        flags["clef_change_mid"] += 1
                part.clef = read_clef(cl)
        elif el.tag in ("backup", "forward"):
            flags[el.tag] += 1
            onset += (-1 if el.tag == "backup" else 1) * int(el.findtext("duration", "0"))
        elif el.tag == "note":
            grace = el.find("grace") is not None
            is_chord = el.find("chord") is not None
            rest = el.find("rest") is not None
            if not is_chord and not grace:
                close_chord()
                chord, chord_onset = [], onset
            if grace:
                flags["grace"] += 1
                continue
            if el.find("cue") is not None:
                flags["cue"] += 1
                continue
            duration = int(el.findtext("duration", "0"))
            if el.get("print-object") == "no":
                flags["hidden"] += 1
                if not is_chord:
                    onset += duration
                continue
            voices.add(el.findtext("voice", "1"))
            seen_note = True
            if rest:
                c["rest"] += 1
                onset += duration
                continue
            step, octave = el.findtext("pitch/step"), int(el.findtext("pitch/octave"))
            pos = position(step, octave, part.clef)
            if el.get("default-y") is not None:
                offsets.append(4 + float(el.get("default-y")) / 5 - pos)
            c["notehead"] += 1
            chord.append(pos)
            c["accidental"] += el.find("accidental") is not None
            c["dot"] += len(el.findall("dot"))
            if not is_chord:
                beams = el.findall("beam")
                c["flag"] += el.findtext("type", "") in SHORT and not beams
                c["beam"] += sum(
                    b.text in ("begin", "forward hook", "backward hook") for b in beams
                )
            for t in el.iterfind("notations/tied"):
                if t.get("type") == "start":
                    c["curve"] += 1
                    part.open_ties[(step, octave)] = system
                elif t.get("type") == "stop" and part.open_ties.pop((step, octave), None) != system:
                    c["curve"] += 1
            for s in el.iterfind("notations/slur"):
                number = s.get("number", "1")
                if s.get("type") == "start":
                    c["curve"] += 1
                    part.open_slurs[number] = system
                elif s.get("type") == "stop" and part.open_slurs.pop(number, None) != system:
                    c["curve"] += 1
            for a in el.iterfind("notations/articulations/*"):
                c["staccato"] += a.tag in ("staccato", "staccatissimo")
            if el.find("notations/ornaments/tremolo") is not None:
                flags["tremolo"] += 1
            if el.find("notations/arpeggiate") is not None:
                flags["arpeggiate"] += 1
            if not is_chord:
                onset += duration
    close_chord()
    if len(voices) > 1:
        flags["voices"] += 1
    return {
        "counts": {g: c[g] for g in GROUPS if c[g]},
        "unreliable": sorted(flags),
        "seq": [p for _, ps in sorted(chords, key=lambda t: t[0]) for p in ps],
        "measure": m.get("number"),
        "_offsets": offsets,
    }


def page_expect(xml: bytes | str) -> dict:
    """{"n_systems", "n_parts", "bars_per_system", "bars": [{system, part, bar, measure, counts,
    unreliable, seq}]} of one page's MusicXML text."""
    root = ET.fromstring(xml)
    parts = root.findall("part")
    where = systems_of(parts[0].findall("measure"))
    bars = []
    for pi, part_el in enumerate(parts):
        part = Part()
        for (si, bi), m in zip(where, part_el.findall("measure"), strict=True):
            key = m.find("attributes/key/fifths")
            start_fifths = int(key.text) if key is not None else part.fifths
            bar = read_bar(m, part, si, bi == 0)
            if bi == 0 and start_fifths:  # the key signature printed at every system start
                bar["counts"]["accidental"] = bar["counts"].get("accidental", 0) + abs(start_fifths)
            bars.append({"system": si, "part": pi, "bar": bi, **bar})
    # MuseScore's default-y is measured from the system's first staff: constant offset per row
    rows: dict = {}
    for b in bars:
        rows.setdefault((b["system"], b["part"]), []).extend(b["_offsets"])
    for b in bars:
        offsets = rows[(b["system"], b["part"])]
        median = statistics.median(offsets) if offsets else 0.0
        if any(abs(d - median) > 0.25 for d in b.pop("_offsets")):
            b["unreliable"].append("pos_mismatch")
    n_systems = where[-1][0] + 1
    return {
        "n_systems": n_systems,
        "n_parts": len(parts),
        "bars_per_system": [sum(s == k for s, _ in where) for k in range(n_systems)],
        "bars": bars,
    }
