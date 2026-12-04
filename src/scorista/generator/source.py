"""The score as the generator reads it: one MEI file in which every element has an `xml:id`,
and its parts, bars, events and state changes in the terms of the stage files
(docs/formats.md, sections 10 and 11).

`prepare` turns any score file Verovio reads into that MEI. The ids are fixed once, in the
file, before any rendering; page.json identifies the file by its SHA-256 and every `source`
of truth.json is an id of it. Verovio keeps the ids of an MEI it loads, so the SVG ids of every
page are ids of this file. The MEI header records the file it was made from and its SHA-256.

`walk` reads the MEI into a `Score`. What the first version of events cannot hold is counted
in `Score.gaps` by the name of the gap in docs/formats.md, section 12; what the walk had to
change to write a valid file is counted in `Score.exceptions`. Anything the walk does not
know raises `ScoreError`, naming the element and its bar.
"""

from __future__ import annotations

import hashlib
import itertools
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from lxml import etree

from . import pagesettings, render, staffpos

MEI = staffpos.MEI
XMLID = staffpos.XMLID
STEPS = "CDEFGAB"
SHARPS, FLATS = "FCGDAEB", "BEADGCF"
# MEI accidental -> chromatic alteration (written and gestural)
ALTERS = {"s": 1, "f": -1, "n": 0, "ss": 2, "x": 2, "ff": -2, "xs": 3, "ts": 3, "tf": -3}
ALTERS |= {"ns": 1, "nf": -1}
# MEI @artic -> MusicXML articulation (or technical) name
ARTICULATIONS = {
    "acc": "accent",
    "acc-soft": "soft-accent",
    "stacc": "staccato",
    "stacciss": "staccatissimo",
    "ten": "tenuto",
    "marc": "strong-accent",
    "spicc": "spiccato",
    "upbow": "up-bow",
    "dnbow": "down-bow",
    "harm": "harmonic",
    "snap": "snap-pizzicato",
    "open": "open-string",
    "stop": "stopped",
}
DURATIONS = {"long": Fraction(4), "breve": Fraction(2)}
EVENT_TAGS = ("note", "chord", "rest", "mRest", "multiRest")
# score elements whose meaning events.json and score.json version 1 cannot hold, by the gap
# of docs/formats.md section 12 they fall under
GAPS = {
    "slur": "slurs",
    "hairpin": "hairpins",
    "dynam": "directions",
    "dir": "directions",
    "tempo": "directions",
    "reh": "directions",
    "fermata": "directions",
    "breath": "directions",
    "caesura": "directions",
    "trill": "directions",
    "mordent": "directions",
    "turn": "directions",
    "arpeg": "directions",
    "gliss": "directions",
    "pedal": "directions",
    "fing": "directions",
    "repeatMark": "directions",
    "bracketSpan": "directions",
    "ending": "barlines and repeats",
    "tuplet": "written rhythm",
    "beam": "beam grouping",
    "beamSpan": "beam grouping",
    "bTrem": "written rhythm",
    "fTrem": "written rhythm",
    "octave": "octave lines",
    "syl": "lyrics",
}


class ScoreError(ValueError):
    """The score holds something the walk does not handle."""


def _local(el) -> str:
    return etree.QName(el).localname


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def has_all_ids(root) -> bool:
    """Every element inside the score's <score> (below the wrappers music, body, mdiv) has an
    xml:id."""
    scores = list(root.iter(f"{MEI}score"))
    return bool(scores) and all(
        el.get(XMLID)
        for sc in scores
        for el in sc.iter()
        if isinstance(el.tag, str) and el is not sc
    )


def prepare(src: Path, dest: Path) -> Path:
    """Write the MEI of `src` with an `xml:id` on every element of its music to `dest`, unless
    `src` already is such an MEI file, which is used as it is. Returns the file to render."""
    src = Path(src)
    if src.suffix == ".mei" and has_all_ids(etree.parse(str(src)).getroot()):
        return src
    tk = render.load(render.make_toolkit(pagesettings.DEFAULT["font"], {"xmlIdSeed": 1}), src)
    mei = tk.getMEI()
    mei = pagesettings.edit_score(mei, pagesettings.DEFAULT, pagesettings.credit_types(src)) or mei
    root = etree.fromstring(mei.encode())
    taken = {el.get(XMLID) for el in root.iter() if el.get(XMLID)}
    counter = itertools.count(1)
    for el in root.find(f"{MEI}music").iter():
        if isinstance(el.tag, str) and not el.get(XMLID):
            while (new := f"id{next(counter)}") in taken:
                pass
            el.set(XMLID, new)
    head = root.find(f"{MEI}meiHead")
    desc = head.find(f"{MEI}fileDesc")
    sdesc = desc.find(f"{MEI}sourceDesc")
    if sdesc is None:
        sdesc = etree.SubElement(desc, f"{MEI}sourceDesc")
    source = etree.SubElement(sdesc, f"{MEI}source", {"target": src.name})
    ident = etree.SubElement(source, f"{MEI}identifier", {"type": "sha256"})
    ident.text = sha256(src)
    dest = Path(dest)
    tmp = dest.with_name(f".{dest.name}.tmp")
    tmp.write_bytes(etree.tostring(root, xml_declaration=True, encoding="UTF-8"))
    tmp.replace(dest)
    return dest


# ---- the walk ---------------------------------------------------------------------------------
@dataclass
class Note:
    sources: list  # MEI note ids (more than one: a unison merged into one pitch)
    step: str
    alter: int
    octave: int
    tie: bool


@dataclass
class Event:
    source: str
    kind: str  # note or rest
    onset: Fraction
    duration: Fraction
    voice: int
    grace: bool
    visible: bool
    notes: list
    articulations: list


@dataclass
class StaffBar:
    """One staff in one bar."""

    clefs: list  # the clef at the start, then every change inside, as "G2", "F4", "G2-8"
    key: int
    changes: list  # score.json changes, ordered by onset
    events: list  # Event, in events.json order


@dataclass
class Bar:
    """One MEI measure: one bar, or several under a multi-bar rest (`count`)."""

    id: str  # MEI measure id
    index: int  # running index of its (first) bar
    number: str | None
    count: int
    staves: dict  # staff @n -> StaffBar

    def numbers(self) -> list:
        """Number of each bar it stands for: the encoded one, then counted on from it."""
        n = self.number
        return [
            n if k == 0 or n is None or not n.isdigit() else str(int(n) + k)
            for k in range(self.count)
        ]


@dataclass
class Score:
    parts: list  # (part id, name, staff @n), in score order
    bars: list
    counted: Counter  # score elements of each kind in the music: events, notes
    gaps: Counter = field(default_factory=Counter)
    exceptions: Counter = field(default_factory=Counter)

    def bar_of(self, measure_id: str) -> Bar:
        return self._by_id[measure_id]

    def __post_init__(self):
        self._by_id = {b.id: b for b in self.bars}


def _check_clef(c: dict | None, el) -> dict:
    if c is None or c["shape"] not in ("G", "F", "C", "perc"):
        raise ScoreError(f"clef {c} at {el.get(XMLID)}")
    return c


def _clef_of(el) -> dict:
    return _check_clef(staffpos._clef_from(el), el)


def clef_name(c: dict) -> str:
    shift = {"8": 8, "15": 15}.get(c.get("dis"), 0)
    sign = "" if not shift else ("+" if c.get("place") == "above" else "-")
    return f"{c['shape']}{c['line']}{sign}{shift or ''}"


def clef_value(c: dict) -> dict:
    octave = {"8": 1, "15": 2}.get(c.get("dis"), 0) * (1 if c.get("place") == "above" else -1)
    sign = "percussion" if c["shape"] == "perc" else c["shape"]
    return {"sign": sign, "line": int(c["line"]), "octave": octave}


def _fifths(sig: str | None) -> int | None:
    if sig is None:
        return None
    if sig in ("0", "none"):
        return 0
    if sig[:-1].isdigit() and sig[-1] in "sf":
        return int(sig[:-1]) * (1 if sig[-1] == "s" else -1)
    raise ScoreError(f"key signature {sig!r}")


def _key_of(el) -> int | None:
    """Key of a scoreDef or staffDef: its @keysig or its own keySig child."""
    ks = el.find(f"{MEI}keySig")
    return _fifths(el.get("keysig") if ks is None else ks.get("sig", "0"))


def _meter_of(el) -> tuple | None:
    ms = el.find(f"{MEI}meterSig")
    get = (lambda k: el.get(f"meter.{k}")) if ms is None else ms.get
    count, unit, sym = get("count"), get("unit"), get("sym")
    if count is None and sym is None:
        return None
    if count is None:
        return {"common": (4, 4), "cut": (2, 2)}[sym]
    if not all(p.isdigit() for p in count.split("+")) or not (unit or "").isdigit():
        raise ScoreError(f"time signature {count}/{unit} at {el.get(XMLID)}")
    return sum(int(p) for p in count.split("+")), int(unit)


def notated(el, ratio: Fraction) -> Fraction:
    """Duration of a note, chord, rest or space from @dur and @dots, scaled by the tuplets
    around it."""
    d = el.get("dur")
    base = DURATIONS.get(d) or (Fraction(1, int(d)) if d and d.isdigit() else None)
    if base is None:
        raise ScoreError(f"<{_local(el)}> {el.get(XMLID)} has no duration ({d!r})")
    return base * (2 - Fraction(1, 2 ** int(el.get("dots", "0")))) * ratio


def _accid(note, name: str) -> str | None:
    v = note.get(name)
    if v is None:
        v = next((a.get(name) for a in note.iter(f"{MEI}accid") if a.get(name)), None)
    return v


def _artics(el) -> list:
    out = []
    for v in [el.get("artic")] + [a.get("artic") for a in el.iter(f"{MEI}artic")]:
        for a in (v or "").split():
            if a not in ARTICULATIONS:
                raise ScoreError(f"articulation {a!r} at {el.get(XMLID)}")
            if ARTICULATIONS[a] not in out:
                out.append(ARTICULATIONS[a])
    return out


class _Layer:
    """Walks one layer of one staff in one bar."""

    def __init__(self, walk, staff_n, voice, bar_len, visible):
        self.walk, self.n, self.voice, self.bar_len = walk, staff_n, voice, bar_len
        self.visible = visible  # False in a staff the score hides in this bar
        self.events, self.clefs = [], []  # clefs: (onset, document order, clef)

    def run(self, node, t: Fraction, ratio: Fraction, tremolo: int = 1) -> Fraction:
        for ch in node:
            if not isinstance(ch.tag, str):
                continue
            tag = _local(ch)
            if tag in EVENT_TAGS:
                t = self.event(ch, tag, t, ratio, tremolo)
            elif tag in ("space", "mSpace"):
                t += self.bar_len if tag == "mSpace" else notated(ch, ratio)
            elif tag == "clef":
                if ch.get("sameas") is None:  # a sameas clef repeats one of another layer
                    self.clefs.append((t, len(self.clefs), _clef_of(ch)))
            elif tag == "tuplet":
                t = self.run(ch, t, ratio * Fraction(int(ch.get("numbase")), int(ch.get("num"))))
            elif tag == "fTrem":
                t = self.run(ch, t, ratio, tremolo=2)
            elif tag in ("beam", "graceGrp", "bTrem"):
                t = self.run(ch, t, ratio)
            elif tag == "barLine":
                pass  # a barline inside a bar: drawn, no event
            else:
                raise ScoreError(f"<{tag}> {ch.get(XMLID)} in a layer is not handled")
            if tag in GAPS:
                self.walk.gaps[GAPS[tag]] += 1
        return t

    def event(self, el, tag, t, ratio, tremolo) -> Fraction:
        grace = el.get("grace") is not None
        if tag in ("mRest", "multiRest"):  # a whole-bar rest lasts the bar, or the bars
            dur = self.bar_len * int(el.get("num", "1"))
        else:
            # a grace note has its notated value; the two notes of a fingered tremolo share it
            dur = notated(el, Fraction(1) if grace else ratio) / tremolo
        notes = [el] if tag == "note" else list(el.iter(f"{MEI}note"))
        hidden = [el.get("visible"), *(n.get("visible") for n in notes)]
        visible = self.visible and "false" not in hidden
        self.events.append(
            Event(
                el.get(XMLID),
                "note" if notes else "rest",
                t,
                dur,
                self.voice,
                grace,
                visible,
                [self.walk.pitch(n, self.n) for n in notes],
                _artics(el),
            )
        )
        if el.get("grace") == "unacc":  # an acciaccatura, drawn with a slash
            self.walk.gaps["grace slashes"] += 1
        return t if grace else t + dur


class _Walk:
    def __init__(self, root):
        self.root = root
        self.gaps, self.exceptions = Counter(), Counter()
        self.tie_starts = set()
        for t in root.iter(f"{MEI}tie"):
            if t.get("startid"):
                self.tie_starts.add(t.get("startid").lstrip("#"))
        self.key: dict = {}  # staff n -> fifths
        self.memory: dict = {}  # (staff n, step, octave) -> alteration, within the bar

    def pitch(self, note, n) -> Note:
        if note.get("pname") is None or note.get("oct") is None:
            raise ScoreError(f"note {note.get(XMLID)} has no written pitch")
        step, octave = note.get("pname").upper(), int(note.get("oct"))
        written, sounding = _accid(note, "accid"), _accid(note, "accid.ges")
        for v in (written, sounding):
            if v is not None and v not in ALTERS:
                raise ScoreError(f"accidental {v!r} on note {note.get(XMLID)}")
        if written is not None:
            self.memory[(n, step, octave)] = ALTERS[written]
        if sounding is not None:
            alter = ALTERS[sounding]
        elif written is not None:
            alter = ALTERS[written]
        else:
            key = self.key.get(n, 0)
            altered = SHARPS[:key] if key > 0 else FLATS[:-key]
            alter = self.memory.get((n, step, octave), (1 if key > 0 else -1) * (step in altered))
        tie = note.get(XMLID) in self.tie_starts or note.get("tie") in ("i", "m")
        return Note([note.get(XMLID)], step, alter, octave, tie)


def walk(mei: str | bytes) -> Score:
    """Parts, bars, events and changes of an MEI score (`prepare`'s output)."""
    root = etree.fromstring(mei.encode() if isinstance(mei, str) else mei)
    w = _Walk(root)
    clef: dict = {}  # staff n -> clef dict
    meter: dict = {}  # staff n -> (beats, beat type)
    pending: dict = {}  # staff n -> changes at onset 0 of the next bar
    parts, bars = [], []
    counted = Counter()
    first = True

    def note_change(n, kind, value):
        pending.setdefault(n, {})[kind] = value

    for el in root.iter(f"{MEI}scoreDef", f"{MEI}staffDef", f"{MEI}measure"):
        tag = _local(el)
        if tag == "scoreDef":
            k, m = _key_of(el), _meter_of(el)
            for n in {*clef, *(d.get("n") for d in el.iter(f"{MEI}staffDef"))} - {None}:
                if k is not None and k != w.key.get(n):
                    w.key[n] = k
                    note_change(n, "key", k)
                if m is not None and m != meter.get(n):
                    meter[n] = m
                    note_change(n, "time", m)
        elif tag == "staffDef":
            n = el.get("n")
            if first and el.getparent().tag == f"{MEI}staffGrp" and n not in {p[2] for p in parts}:
                label = el.find(f"{MEI}label")
                name = " ".join("".join(label.itertext()).split()) if label is not None else None
                parts.append((el.get(XMLID), name or None, n))
            c = staffpos._staffdef_clef(el)
            if c is not None and c != clef.get(n):
                _check_clef(c, el)
                clef[n] = c
                note_change(n, "clef", c)
            k, m = _key_of(el), _meter_of(el)
            if k is not None and k != w.key.get(n):
                w.key[n] = k
                note_change(n, "key", k)
            if m is not None and m != meter.get(n):
                meter[n] = m
                note_change(n, "time", m)
        else:
            index = sum(b.count for b in bars)
            bars.append(_bar(w, el, index, clef, meter, pending, first, counted))
            pending, first = {}, False
    for tag in GAPS:
        if tag not in ("tuplet", "beam", "bTrem", "fTrem"):  # those are counted per layer
            w.gaps[GAPS[tag]] += sum(1 for _ in root.iter(f"{MEI}{tag}"))
    score = Score(_part_ids(parts), bars, counted, w.gaps, w.exceptions)
    _resolve_ties(score)
    return score


def _part_ids(parts) -> list:
    """Part ids: P plus the staff number, which MEI keeps for a staff through the whole score
    (one part is one staff in version 1)."""
    return [(f"P{n}", name, n) for _, name, n in parts]


def _bar(w, el, index, clef, meter, pending, first, counted) -> Bar:
    staves = {}
    for staff in el.findall(f"{MEI}staff"):
        n = staff.get("n")
        if n not in clef or n not in meter:
            raise ScoreError(f"staff {n} in bar {el.get('n')} has no clef or time signature")
        start = clef[n]
        changes = []
        for kind, v in pending.get(n, {}).items():
            if first:
                continue
            changes.append(_change("0", kind, v))
        if first:
            changes = [
                _change("0", "clef", clef[n]),
                _change("0", "key", w.key.get(n, 0)),
                _change("0", "time", meter[n]),
            ]
        w.memory = {}
        bar_len = Fraction(*meter[n])
        events, clefs = [], []
        for layer in staff.findall(f"{MEI}layer"):
            visible = staff.get("visible") != "false"
            lw = _Layer(w, n, int(layer.get("n", "1")), bar_len, visible)
            lw.run(layer, Fraction(0), Fraction(1))
            events += lw.events
            clefs += [(t, i, int(layer.get("n", "1")), c) for t, i, c in lw.clefs]
        clefs.sort(key=lambda c: (c[0], c[2], c[1]))
        names = [clef_name(start)]
        for t, _, _, c in clefs:
            if c != clef[n]:
                changes.append(_change(str(t), "clef", c))
                names.append(clef_name(c))
                clef[n] = c
        changes.sort(key=lambda c: Fraction(c["onset"]))
        events.sort(key=lambda e: (e.onset, e.voice, not e.grace))
        counted["events"] += len(events)
        counted["notes"] += sum(len(e.notes) for e in events)
        events = _merge_unisons(w, events)
        if not events:
            events = _empty_staff_bar(w, staff, bar_len)
        staves[n] = StaffBar(names, w.key.get(n, 0), changes, events)
    counts = {int(r.get("num", "1")) for r in el.iter(f"{MEI}multiRest")}
    if counts and (len(counts) > 1 or len(list(el.iter(f"{MEI}multiRest"))) != len(staves)):
        raise ScoreError(f"bar {el.get('n')}: a multi-bar rest that not every staff has")
    if counts:
        w.gaps["multi-bar rest"] += 1
    return Bar(el.get(XMLID), index, el.get("n"), counts.pop() if counts else 1, staves)


def _change(onset: str, kind: str, v) -> dict:
    if kind == "clef":
        return {"onset": onset, "kind": "clef", "value": clef_value(v)}
    if kind == "key":
        return {"onset": onset, "kind": "key", "value": {"fifths": v}}
    return {"onset": onset, "kind": "time", "value": {"beats": v[0], "beat_type": v[1]}}


def _merge_unisons(w, events) -> list:
    """Each pitch once per event: a unison in a chord (a double stop on one pitch) becomes one
    note that keeps both source ids."""
    for e in events:
        by_pitch: dict = {}
        for nt in e.notes:
            key = (nt.octave, STEPS.index(nt.step), nt.alter)
            if key in by_pitch:
                by_pitch[key].sources += nt.sources
                by_pitch[key].tie = by_pitch[key].tie or nt.tie
                w.exceptions["unison in a chord written as one note"] += 1
            else:
                by_pitch[key] = nt
        e.notes = [by_pitch[k] for k in sorted(by_pitch)]
    return events


def _empty_staff_bar(w, staff, bar_len) -> list:
    """A staff with nothing but spaces in a bar. Version 1 needs an event in every ground-truth
    cell; the space is written as an invisible whole-bar rest (the space's own id)."""
    space = next(staff.iter(f"{MEI}space", f"{MEI}mSpace"), None)
    if space is None:
        raise ScoreError(f"staff {staff.get('n')} {staff.get(XMLID)} has no events and no space")
    w.exceptions["staff bar of spaces only written as an invisible rest"] += 1
    return [Event(space.get(XMLID), "rest", Fraction(0), bar_len, 1, False, False, [], [])]


def _resolve_ties(score: Score) -> None:
    """A note's tie flag says it is tied to the next note of the same pitch in the same voice
    (docs/formats.md, section 10; the check of score.json). A tie the first version cannot
    express that way (to another voice, an enharmonic or missing target) is not flagged and
    is counted."""
    for _, _, n in score.parts:
        evs = [
            (b.index, e)
            for b in score.bars
            for e in (b.staves[n].events if n in b.staves else [])
            if not e.grace
        ]
        for i, (bar, e) in enumerate(evs):
            for nt in e.notes:
                if not nt.tie:
                    continue
                nxt = next(
                    (
                        x
                        for b, x in evs[i + 1 :]
                        if x.voice == e.voice and (b, x.onset) > (bar, e.onset)
                    ),
                    None,
                )
                pitch = (nt.step, nt.alter, nt.octave)
                if nxt is None or all((k.step, k.alter, k.octave) != pitch for k in nxt.notes):
                    nt.tie = False
                    score.exceptions["tie not to the next note of its voice: not flagged"] += 1
