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
import re
import zipfile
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


MUSICXML_TYPES = {
    "maxima": Fraction(8),
    "long": Fraction(4),
    "breve": Fraction(2),
    "whole": Fraction(1),
    "half": Fraction(1, 2),
    "quarter": Fraction(1, 4),
    "eighth": Fraction(1, 8),
    "16th": Fraction(1, 16),
    "32nd": Fraction(1, 32),
    "64th": Fraction(1, 64),
    "128th": Fraction(1, 128),
}
TECHNICAL = ("up-bow", "down-bow", "harmonic", "open-string", "stopped", "snap-pizzicato")
WITH_IDS = "with-ids"  # MEI source/@type of the MusicXML whose note ids the MEI carries


@dataclass
class XmlNote:
    """What the MusicXML says of one <note>: the musical truth that Verovio's conversion loses
    (hidden rests, unprinted and compound articulations, the tuplet ratio as notated)."""

    rest: bool
    visible: bool
    duration: Fraction | None  # notated value; None for a whole-bar rest
    timed: Fraction | None  # <duration> over the divisions in force; None without one
    modified: bool  # a <time-modification> gives its tuplet ratio
    alter: int
    tie: bool  # a tie starts here
    articulations: list  # MusicXML names, printed or not


def read_musicxml(path: Path):
    path = Path(path)
    if path.suffix == ".mxl":
        with zipfile.ZipFile(path) as z:
            name = re.search(r'full-path="([^"]+)"', z.read("META-INF/container.xml").decode())[1]
            data = z.read(name)
    else:
        data = path.read_bytes()
    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))


def musicxml_notes(root) -> dict:
    """note id -> XmlNote for every <note> of a MusicXML with ids (`prepare`)."""
    out = {}
    for part in root.iter("part"):
        divisions = None  # per quarter note, from the part's latest <attributes>
        for n in part.iter("divisions", "note"):
            if n.tag == "divisions":
                divisions = int(n.text)
                continue
            out[n.get("id")] = _musicxml_note(n, divisions)
    return out


def _musicxml_note(n, divisions: int | None) -> XmlNote:
    typ = n.findtext("type")
    rest = n.find("rest")
    tm = n.find("time-modification")
    duration = None
    if typ is not None and not (rest is not None and rest.get("measure") == "yes"):
        duration = MUSICXML_TYPES[typ.strip()] * (2 - Fraction(1, 2 ** len(n.findall("dot"))))
        if tm is not None and n.find("grace") is None:
            duration *= Fraction(int(tm.findtext("normal-notes")), int(tm.findtext("actual-notes")))
    ticks = n.findtext("duration")
    timed = Fraction(int(ticks), 4 * divisions) if ticks and divisions else None
    starts = [t.get("type") for t in (*n.iterfind("tie"), *n.iterfind("notations/tied"))]
    arts = [a.tag for a in n.iterfind("notations/articulations/*")]
    arts += [a.tag for a in n.iterfind("notations/technical/*") if a.tag in TECHNICAL]
    return XmlNote(
        rest=rest is not None,
        visible=n.get("print-object") != "no",
        duration=duration,
        timed=timed,
        modified=tm is not None,
        alter=round(float(n.findtext("pitch/alter") or 0)),
        tie="start" in starts,
        articulations=arts,
    )


def octave_shifts(root) -> dict:
    """note id -> octaves an octave line moves the printed note from the sounding one (an 8va
    line: -1), for every note under one. MusicXML gives the sounding pitch; an octave-shift
    direction acts on its part from its place in the bar up to its stop."""
    out = {}
    for part in root.iter("part"):
        spans, open_ = [], {}  # spans: (start, stop, octaves); open_: number -> (start, octaves)
        notes, divisions = [], 1  # notes: (place, id)
        for b_index, measure in enumerate(part.findall("measure")):
            pos = 0
            for el in measure:
                if el.tag == "attributes" and el.findtext("divisions"):
                    divisions = int(el.findtext("divisions"))
                elif el.tag in ("backup", "forward"):
                    pos += int(el.findtext("duration")) * (-1 if el.tag == "backup" else 1)
                elif el.tag == "direction":
                    here = (b_index, Fraction(pos + int(el.findtext("offset") or 0), divisions))
                    for o in el.iter("octave-shift"):
                        number, kind = o.get("number", "1"), o.get("type")
                        if kind == "stop" and number in open_:
                            start, octaves = open_.pop(number)
                            spans.append((start, here, octaves))
                        elif kind in ("up", "down"):
                            size = int(o.get("size", "8")) // 7
                            open_[number] = (here, size * (-1 if kind == "down" else 1))
                elif el.tag == "note":
                    notes.append(((b_index, Fraction(pos, divisions)), el.get("id")))
                    if el.find("chord") is None and el.find("grace") is None:
                        pos += int(el.findtext("duration") or 0)
        spans += [(start, (len(part), 0), octaves) for start, octaves in open_.values()]
        for place, nid in notes:
            for start, stop, octaves in spans:
                if start <= place < stop:
                    out[nid] = octaves
    return out


def prepare(src: Path, dest: Path) -> Path:
    """Write the MEI of `src` with an `xml:id` on every element of its music to `dest`, unless
    `src` already is such an MEI file, which is used as it is. Returns the file to render.

    A MusicXML score first gets an id on every <note> (`xn1`, `xn2`, ...) and is kept next to
    `dest` (`<dest stem>.musicxml`); Verovio keeps those ids, so every note, rest and chord
    member of the MEI is tied to its MusicXML note, whose musical truth `walk` reads (a rest
    the MusicXML hides is a space of the MEI with the rest's id, which draws nothing). The MEI
    header records both files with their SHA-256; Verovio's conversion date is left out, so the
    same input gives the same bytes."""
    src, dest = Path(src), Path(dest)
    if src.suffix == ".mei" and has_all_ids(etree.parse(str(src)).getroot()):
        return src
    tk = render.make_toolkit(pagesettings.DEFAULT["font"], {"xmlIdSeed": 1})
    xml = None
    if src.suffix in (".mxl", ".xml", ".musicxml"):
        xml = read_musicxml(src)
        for k, n in enumerate(xml.iter("note"), 1):
            n.set("id", f"xn{k}")
        xml_bytes = etree.tostring(xml, xml_declaration=True, encoding="UTF-8")
        if not tk.loadData(xml_bytes.decode()):
            raise ScoreError(f"Verovio could not load {src}: {tk.getLog()}")
    else:
        render.load(tk, src)
    mei = tk.getMEI()
    mei = pagesettings.edit_score(mei, pagesettings.DEFAULT, pagesettings.credit_types(src)) or mei
    root = etree.fromstring(mei.encode())
    for app in root.iter(f"{MEI}application"):
        app.attrib.pop("isodate", None)
    if xml is not None:  # notes under an octave line that Verovio printed at their sound
        shifts = octave_shifts(xml)
        for note in root.iter(f"{MEI}note"):
            octaves = shifts.get(note.get(XMLID))
            if octaves and note.get("oct.ges") is None:
                note.set("oct.ges", note.get("oct"))
                note.set("oct", str(int(note.get("oct")) + octaves))
    taken = {el.get(XMLID) for el in root.iter() if el.get(XMLID)}
    counter = itertools.count(1)
    for el in root.find(f"{MEI}music").iter():
        if isinstance(el.tag, str) and not el.get(XMLID):
            while (new := f"id{next(counter)}") in taken:
                pass
            el.set(XMLID, new)
    sdesc = root.find(f"{MEI}meiHead/{MEI}fileDesc/{MEI}sourceDesc")
    if sdesc is None:
        sdesc = etree.SubElement(root.find(f"{MEI}meiHead/{MEI}fileDesc"), f"{MEI}sourceDesc")
    files = [("original", src.name, hashlib.sha256(src.read_bytes()).hexdigest())]
    if xml is not None:
        xml_dest = dest.with_suffix(".musicxml")
        _write(xml_dest, xml_bytes)
        files.append((WITH_IDS, xml_dest.name, hashlib.sha256(xml_bytes).hexdigest()))
    for kind, name, digest in files:
        source = etree.SubElement(sdesc, f"{MEI}source", {"type": kind, "target": name})
        etree.SubElement(source, f"{MEI}identifier", {"type": "sha256"}).text = digest
    _write(dest, etree.tostring(root, xml_declaration=True, encoding="UTF-8"))
    return dest


def _write(path: Path, data: bytes) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def companion(mei_path: Path, root=None) -> bytes | None:
    """The MusicXML with ids next to a prepared MEI, checked against the SHA-256 its header
    records; None for an MEI made without one."""
    root = etree.parse(str(mei_path)).getroot() if root is None else root
    for src in root.iter(f"{MEI}source"):
        if src.get("type") == WITH_IDS:
            data = (Path(mei_path).parent / src.get("target")).read_bytes()
            want = src.findtext(f"{MEI}identifier")
            if hashlib.sha256(data).hexdigest() != want:
                raise ScoreError(f"{src.get('target')} does not match the checksum in {mei_path}")
            return data
    return None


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
    hidden_rests: set = field(default_factory=set)  # ids of spaces that are hidden rests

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


def notated(el, ratio: Fraction | None) -> Fraction:
    """Duration of a note, chord, rest or space from @dur and @dots, scaled by the tuplets
    around it; None inside a tuplet without num and numbase, which only MusicXML values time."""
    if ratio is None:
        raise ScoreError(f"<{_local(el)}> {el.get(XMLID)} is in a tuplet without num and numbase")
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

    def run(self, node, t: Fraction, ratio: Fraction | None, tremolo: int = 1) -> Fraction:
        for ch in node:
            if not isinstance(ch.tag, str):
                continue
            tag = _local(ch)
            if tag in EVENT_TAGS:
                t = self.event(ch, tag, t, ratio, tremolo)
            elif tag == "space" and _hidden_rest(self.walk.xml.get(ch.get(XMLID))):
                self.walk.hidden_rests.add(ch.get(XMLID))
                t = self.event(ch, tag, t, ratio, tremolo)  # an invisible rest of the voice
            elif tag == "space" and ch.get("dur") is None and ch.get("dur.ppq") == "0":
                pass  # Verovio fills a rounding gap of a MusicXML voice with an empty space
            elif tag in ("space", "mSpace"):
                t += self.bar_len if tag == "mSpace" else notated(ch, ratio)
            elif tag == "clef":
                if ch.get("sameas") is None:  # a sameas clef repeats one of another layer
                    self.clefs.append((t, len(self.clefs), _clef_of(ch)))
            elif tag == "tuplet":  # without num and numbase, only MusicXML values time it
                num, base = ch.get("num"), ch.get("numbase")  # both, or no ratio at all
                inner = ratio * Fraction(int(base), int(num)) if ratio and num and base else None
                t = self.run(ch, t, inner)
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
        notes = [el] if tag == "note" else list(el.iter(f"{MEI}note"))
        xml = [self.walk.xml.get(x.get(XMLID)) for x in (notes or [el])]
        if all(xml):  # tied to MusicXML notes: their notated value, ties, articulations
            dur = None if tag in ("mRest", "multiRest") else xml[0].duration
            if ratio is None and not grace:  # in a tuplet whose MEI ratio is incomplete
                dur = _timed(xml[0], el)
            visible = self.visible and any(x.visible for x in xml)
            arts = [a for k, x in enumerate(xml) for a in x.articulations if a not in _seen(xml, k)]
            pitches = [
                self.walk.pitch(n, self.n, x) for n, x in zip(notes, xml[: len(notes)], strict=True)
            ]
        else:
            # a grace note has its notated value; the two notes of a fingered tremolo share it
            dur = (
                None
                if tag in ("mRest", "multiRest")
                else notated(el, Fraction(1) if grace else ratio) / tremolo
            )
            hidden = [el.get("visible"), *(n.get("visible") for n in notes)]
            visible = self.visible and "false" not in hidden
            arts = _artics(el)
            pitches = [self.walk.pitch(n, self.n) for n in notes]
        if dur is None:  # a whole-bar rest lasts the bar, or the bars
            dur = self.bar_len * int(el.get("num", "1"))
        pitches.sort(key=lambda p: (p.octave * 7 + STEPS.index(p.step), p.alter))  # low to high
        kind = "note" if notes else "rest"
        self.events.append(
            Event(el.get(XMLID), kind, t, dur, self.voice, grace, visible, pitches, arts)
        )
        if el.get("grace") == "unacc":  # an acciaccatura, drawn with a slash
            self.walk.gaps["grace slashes"] += 1
        return t if grace else t + dur


def _timed(x: XmlNote, el) -> Fraction:
    """Duration of a note in a tuplet without its full MEI ratio, from the MusicXML: its
    <duration> over the divisions, or its type under a <time-modification>. Neither, or the
    two disagreeing, raises."""
    where = f"<{_local(el)}> {el.get(XMLID)} in a tuplet without a full MEI ratio"
    if x.modified and x.timed is not None and x.duration != x.timed:
        raise ScoreError(f"{where}: MusicXML duration {x.timed}, time-modification {x.duration}")
    if x.timed is not None:
        return x.timed
    if x.modified:
        return x.duration
    raise ScoreError(f"{where} has no MusicXML duration or time-modification")


def _hidden_rest(xml: XmlNote | None) -> bool:
    return xml is not None and xml.rest and not xml.visible


def _seen(xml, k) -> list:
    return [a for x in xml[:k] for a in x.articulations]


class _Walk:
    def __init__(self, root, xml: dict):
        self.root, self.xml = root, xml
        self.hidden_rests: set = set()  # ids of the spaces that are rests the score hides
        self.gaps, self.exceptions = Counter(), Counter()
        self.tie_starts = set()
        for t in root.iter(f"{MEI}tie"):
            if t.get("startid"):
                self.tie_starts.add(t.get("startid").lstrip("#"))
        self.key: dict = {}  # staff n -> fifths
        self.memory: dict = {}  # (staff n, step, octave) -> alteration, within the bar

    def pitch(self, note, n, xml: XmlNote | None = None) -> Note:
        """Written pitch of a note: step and octave as Verovio prints them; the alteration and
        the tie start from the MusicXML note when there is one, else from the MEI accidentals,
        the bar's earlier accidentals and the key."""
        if note.get("pname") is None or note.get("oct") is None:
            raise ScoreError(f"note {note.get(XMLID)} has no written pitch")
        step, octave = note.get("pname").upper(), int(note.get("oct"))
        if xml is not None:
            return Note([note.get(XMLID)], step, xml.alter, octave, xml.tie)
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


def walk(mei: str | bytes, musicxml: bytes | None = None) -> Score:
    """Parts, bars, events and changes of an MEI score (`prepare`'s output). With the MusicXML
    whose note ids the MEI carries (`companion`), every event tied to it takes its notated
    value, visibility, alteration, tie starts and articulations from there."""
    root = etree.fromstring(mei.encode() if isinstance(mei, str) else mei)
    xml = musicxml_notes(etree.fromstring(musicxml)) if musicxml else {}
    w = _Walk(root, xml)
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
    return Score(_part_ids(parts), bars, counted, w.gaps, w.exceptions, w.hidden_rests)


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


def _empty_staff_bar(w, staff, bar_len) -> list:
    """A staff with nothing but spaces in a bar. Version 1 needs an event in every ground-truth
    cell; the space is written as an invisible whole-bar rest (the space's own id)."""
    space = next(staff.iter(f"{MEI}space", f"{MEI}mSpace"), None)
    if space is None:
        raise ScoreError(f"staff {staff.get('n')} {staff.get(XMLID)} has no events and no space")
    w.exceptions["staff bar of spaces only written as an invisible rest"] += 1
    return [Event(space.get(XMLID), "rest", Fraction(0), bar_len, 1, False, False, [], [])]
