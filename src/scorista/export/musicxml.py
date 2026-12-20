"""score.json to partwise MusicXML 4.0.

A part has one staff or two (`staves` of the part; events, changes, directions and lines
then name their `staff`). A bar's voices are written one after the other, with a backup to
the bar's start between them and forwards over gaps; clef, key and time changes, directions,
hairpins and octave lines are placed at their onset in the first voice (a direction that
falls inside one of its notes gets an offset, a clef change there is written after the
voices). Notated type, dots and tuplet ratio are derived from each duration; a duration no
single note value writes becomes tied notes (successive rests), each with its type. A
tremolo is written as an ornament with its strokes; the two notes of a fingered tremolo, each
lasting half its printed value, are written with that value and a 2:1 time modification (times
any tuplet's), as MusicXML 4.0 wants, when they pair up, else without the tremolo and flagged.
A fermata is written once per event. A note
under an 8va line is written an octave above its written pitch, with the octave-shift
direction that prints it back, as MusicXML wants. An explicitly keyed clarinet can carry
a written-to-sounding interval corroborated by the score's other key signatures. The
stitcher flags unresolved transposing parts. An unnamed part is written as "Part 1",
"Part 2", and so on.

score.json written before M2 has no ties' targets, spans, barlines or directions; such a
score is written with ties resolved to the next note of the same pitch in the same voice.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from fractions import Fraction
from functools import lru_cache

from scorista.formats import dumps
from scorista.formats.schema import SCORE_NOTATIONS, TREMOLO_STROKES, TREMOLO_TYPES
from scorista.stitch.instruments import confirmed_transpositions

TYPES = [
    ("breve", Fraction(2)),
    ("whole", Fraction(1)),
    ("half", Fraction(1, 2)),
    ("quarter", Fraction(1, 4)),
    ("eighth", Fraction(1, 8)),
    ("16th", Fraction(1, 16)),
    ("32nd", Fraction(1, 32)),
    ("64th", Fraction(1, 64)),
    ("128th", Fraction(1, 128)),
    ("256th", Fraction(1, 256)),
    ("512th", Fraction(1, 512)),
    ("1024th", Fraction(1, 1024)),
]
SHORTEST = TYPES[-1][1]
TUPLETS = [n for n in range(3, 33) if n & (n - 1)]  # actual notes; normal: the power of 2 below
ARTICULATIONS = (
    "accent", "strong-accent", "staccato", "tenuto", "detached-legato", "staccatissimo",
    "spiccato", "scoop", "plop", "doit", "falloff", "breath-mark", "caesura", "stress",
    "unstress", "soft-accent", "other-articulation",
)  # fmt: skip
TECHNICAL = ("up-bow", "down-bow", "harmonic", "open-string", "stopped", "snap-pizzicato")
DYNAMICS = (
    "p", "pp", "ppp", "pppp", "ppppp", "pppppp", "f", "ff", "fff", "ffff", "fffff", "ffffff",
    "mp", "mf", "sf", "sfp", "sfpp", "fp", "rf", "rfz", "sfz", "sffz", "fz", "n", "pf", "sfzp",
)  # fmt: skip
RIGHT_STYLES = {"double": "light-light", "final": "light-heavy", "repeat_end": "light-heavy",
                "dashed": "dashed", "dotted": "dotted", "invisible": "none"}  # fmt: skip
OCTAVE_SHIFT = {"8va": ("down", 1), "8vb": ("up", -1)}  # MusicXML type, octaves of the sound
NCNAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]*")
HEADER = (
    '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
    '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
    '"http://www.musicxml.org/dtds/partwise.dtd">\n'
)


@lru_cache(maxsize=1024)
def notated(duration: Fraction) -> tuple | None:
    """(type, dots, (actual, normal) or None) of a duration, or None when it has none."""
    for ratio in [None, *TUPLETS]:
        normal = 2 ** int(math.log2(ratio)) if ratio else 1
        plain = duration * (ratio or 1) / normal
        for name, value in TYPES:
            for dots in range(2 if ratio else 4):
                if plain == value * (2 - Fraction(1, 2**dots)):
                    return name, dots, (ratio, normal) if ratio else None
    return None


def fingered(duration: Fraction) -> tuple | None:
    """(type, dots, (actual, normal)) of one of the two notes of a fingered tremolo that lasts
    `duration` as played: MusicXML 4.0 writes the note value printed, twice what is played,
    with a time modification of 2 in the time of 1 times any tuplet's; None when no single
    note value writes twice the duration."""
    if duration <= 0:
        return None
    form = notated(2 * duration)
    if form is None:
        return None
    actual, normal = form[2] or (1, 1)
    return form[0], form[1], (2 * actual, normal)


def pieces(duration: Fraction) -> list | None:
    """A duration as note values that each have a notated form, longest first: itself when
    it has one, else its binary parts (in a tuplet when its denominator needs one); None when
    no note values write it."""
    if duration <= 0:
        return None
    if notated(duration) is not None:
        return [duration]
    for ratio in [None, *TUPLETS]:
        normal = 2 ** int(math.log2(ratio)) if ratio else 1
        scaled = duration * (ratio or 1) / normal
        if scaled.denominator & (scaled.denominator - 1) or scaled > 8:
            continue
        out, rest = [], scaled
        for _, value in TYPES:
            while rest >= value:
                out.append(value * normal / (ratio or 1))
                rest -= value
        if rest == 0:
            return out
    return None


def nearest(duration: Fraction) -> Fraction:
    """The nearest duration note values write: a multiple of the shortest value (a 1024th),
    at least one."""
    return max(round(duration / SHORTEST), 1) * SHORTEST


def musicxml(score: dict, review=None) -> str:
    """Partwise MusicXML 4.0 of a score model (score.json). What the writer can only write
    approximately (a duration no note values write, a bar without events, an articulation
    MusicXML has no element for, more overlapping slurs or lines than MusicXML numbers) is
    written as near as it can and added to the score's `flags` (kind `"export"`)."""
    return _Writer(score).write(review)


def _sub(parent, tag, text=None, **attrib):
    el = ET.SubElement(parent, tag, {k.replace("_", "-"): str(v) for k, v in attrib.items()})
    if text is not None:
        el.text = str(text)
    return el


class _Writer:
    def __init__(self, score: dict, selection=None):
        self.selection = selection  # (part, first, last) for an editor excerpt
        self.order = []
        self.score = score
        self.problems: list = []  # flags of what was written approximately
        self.bars = score["bars"]
        self.parts = score["parts"]
        self.transpositions = confirmed_transpositions(score)
        self.active_transpose = {}
        self.staves = {p["id"]: p.get("staves", 1) for p in self.parts}
        self.measures = {(m["part"], m["bar"]): m for m in score["measures"]}
        self.divisions = self._divisions()
        self.time_at = {}  # (part, bar) -> time signature in force
        for p in self.parts:
            time = None
            for bar in self.bars:
                m = self.measures.get((p["id"], bar["index"]), {"changes": []})
                time = next((c["value"] for c in m["changes"] if c["kind"] == "time"), time)
                self.time_at[(p["id"], bar["index"])] = time
        self.notes = {
            n["id"]: (m, e, n) for m in score["measures"] for e in m["events"] for n in e["notes"]
        }
        self.tie_to = self._ties()
        self.tie_stops = {t for t in self.tie_to.values() if t in self.notes}
        self.tremolos = self._tremolos()
        self.slurs = self._slur_numbers()
        self.lines = self._line_items()

    # ---- preparation --------------------------------------------------------------------------
    def _divisions(self) -> int:
        dens = {1}
        for m in self.score["measures"]:
            for x in [*m["events"], *m.get("directions", [])]:
                dens.add((Fraction(x["onset"]) * 4).denominator)
            for e in m["events"]:
                d = Fraction(e["duration"])
                dens.add((d * 4).denominator)
                if pieces(d) is None:  # written as the nearest multiple of a 1024th
                    dens.add((SHORTEST * 4).denominator)
            for c in m["changes"]:
                dens.add((Fraction(c["onset"]) * 4).denominator)
        for s in self.score.get("spans", []):
            for end in (s["start"], s["end"]):
                if end is not None:
                    dens.add((Fraction(end["onset"]) * 4).denominator)
        return math.lcm(*dens)

    def _ticks(self, f) -> int:
        return int(Fraction(f) * 4 * self.divisions)

    def _ties(self) -> dict:
        """note id -> the note id its tie ends on (or "unresolved")."""
        out = {}
        for m in self.score["measures"]:
            for e in m["events"]:
                for n in e["notes"]:
                    if "tie_to" in n:
                        if n["tie_to"] is not None:
                            out[n["id"]] = n["tie_to"]
                    elif n["tie"]:
                        out[n["id"]] = self._next_same(m, e, n)
        return out

    def _next_same(self, m, e, n) -> str:
        """The next note of the same pitch in the same part and voice (score.json before M2)."""
        start = (m["bar"], Fraction(e["onset"]) + Fraction(e["duration"]))
        for b in range(m["bar"], min(m["bar"] + 2, len(self.bars))):
            for e2 in self.measures[(m["part"], b)]["events"]:
                if e2["voice"] != e["voice"] or (b, Fraction(e2["onset"])) < start:
                    continue
                for n2 in e2["notes"]:
                    if (n2["step"], n2["alter"], n2["octave"]) == (
                        n["step"],
                        n["alter"],
                        n["octave"],
                    ):
                        return n2["id"]
        return "unresolved"

    def _slur_numbers(self) -> dict:
        """note id -> [(slur type, number)], numbers reused once a slur has stopped."""
        out: dict = {}
        slurs = [s for s in self.score.get("spans", []) if s["kind"] == "slur" and s["end"]]
        by_part: dict = {}
        for s in slurs:
            by_part.setdefault(s["part"], []).append(s)
        for spans in by_part.values():
            spans.sort(key=lambda s: (s["start"]["bar"], Fraction(s["start"]["onset"])))
            busy: list = []  # (end place, number)
            for s in spans:
                here = (s["start"]["bar"], Fraction(s["start"]["onset"]))
                busy = [b for b in busy if b[0] > here]
                used = {n for _, n in busy}
                number = next((k for k in range(1, 17) if k not in used), None)
                if number is None:
                    self.flag(
                        f"more than 16 slurs at once in part {s['part']}; one left out",
                        s["part"],
                        s["start"]["bar"],
                    )
                    continue
                busy.append(((s["end"]["bar"], Fraction(s["end"]["onset"])), number))
                out.setdefault(s["start"]["note"], []).append(("start", number))
                out.setdefault(s["end"]["note"], []).append(("stop", number))
        return out

    def _tremolos(self) -> dict:
        signs = {}
        self.partners = {}
        for m in self.score["measures"]:
            marks, pairs, errors = tremolos(m["events"])
            signs.update(marks)
            self.partners.update(pairs)
            for problem in errors:
                self.flag(problem, m["part"], m["bar"])
        return signs

    def _line_items(self) -> dict:
        """(part, bar) -> [(onset, kind, element maker)] for hairpins and octave lines, and the
        set of notes under octave lines with their shift."""
        items: dict = {}
        self.shift = {}  # part -> [(start, end, octaves, staff or None for all)]
        numbers: dict = {}
        for s in self.score.get("spans", []):
            if s["kind"] == "slur":
                continue
            if s["end"] is None:
                continue
            part = s["part"]
            start = (s["start"]["bar"], Fraction(s["start"]["onset"]))
            end = (s["end"]["bar"], Fraction(s["end"]["onset"]))
            busy = numbers.setdefault((part, s["kind"] in OCTAVE_SHIFT), [])
            busy[:] = [b for b in busy if b[0] > start]
            number = next((k for k in range(1, 7) if k not in {n for _, n in busy}), None)
            if number is None:
                self.flag(
                    f"more than 6 {s['kind']} lines at once in part {part}; one left out"
                    + (
                        ", its notes written at their written pitch"
                        if s["kind"] in OCTAVE_SHIFT
                        else ""
                    ),
                    part,
                    start[0],
                )
                continue
            busy.append((end, number))
            if s["kind"] in OCTAVE_SHIFT:
                kind, octaves = OCTAVE_SHIFT[s["kind"]]
                self.shift.setdefault(part, []).append((start, end, octaves, s.get("staff")))
                start_el = ("octave-shift", {"type": kind, "size": 8, "number": number})
                stop_el = ("octave-shift", {"type": "stop", "size": 8, "number": number})
            else:
                wedge = "crescendo" if s["kind"] == "cresc" else "diminuendo"
                start_el = ("wedge", {"type": wedge, "number": number})
                stop_el = ("wedge", {"type": "stop", "number": number})
            staff = s.get("staff")
            if self.selection:
                selected, first, last = self.selection
                if part != selected or end <= (first, 0) or start[0] > last:
                    continue
                start = max(start, (first, Fraction(0)))
                if end[0] > last:
                    events = self.measures.get((part, last), {}).get("events", [])
                    end = (
                        last,
                        max(
                            (
                                Fraction(e["onset"]) + Fraction(e["duration"])
                                for e in events
                                if not e["grace"]
                            ),
                            default=Fraction(0),
                        ),
                    )
            items.setdefault((part, start[0]), []).append((start[1], "line", (*start_el, staff)))
            items.setdefault((part, end[0]), []).append((end[1], "line", (*stop_el, staff)))
        return items

    def flag(self, detail: str, part=None, bar=None) -> None:
        self.problems.append({"kind": "export", "part": part, "bar": bar, "detail": detail})

    # ---- document -----------------------------------------------------------------------------
    def write(self, review=None) -> str:
        root = ET.Element("score-partwise", version="4.0")
        ident = _sub(root, "identification")
        _sub(_sub(ident, "encoding"), "software", "scorista")
        if review is not None:
            _sub(
                _sub(ident, "miscellaneous"),
                "miscellaneous-field",
                dumps(review),
                name="scorista-review",
            )
        plist = _sub(root, "part-list")
        self.ids = {}
        starts, stops = {}, {}
        for number, (a, b, symbol) in enumerate(getattr(self.score, "part_groups", ()), 1):
            if self.selection is None:
                starts.setdefault(a, []).append((number, symbol))
                stops.setdefault(b, []).append(number)
        for k, p in enumerate(self.parts):
            if self.selection and p["id"] != self.selection[0]:
                continue
            pid = p["id"] if NCNAME.fullmatch(p["id"]) else f"P{k + 1}"
            while pid in self.ids.values():  # unique XML ids, also for ids such as "1", "P1"
                pid = f"{pid}_{k + 1}"
            self.ids[p["id"]] = pid
            for number, symbol in starts.get(k, []):
                group = _sub(plist, "part-group", type="start", number=number)
                _sub(group, "group-symbol", symbol)
            sp = _sub(plist, "score-part", id=pid)
            _sub(sp, "part-name", p["name"] or f"Part {k + 1}")
            for number in reversed(stops.get(k, [])):
                _sub(plist, "part-group", type="stop", number=number)
        endings = self._endings()
        for p in self.parts:
            if p["id"] not in self.ids:
                continue
            part = _sub(root, "part", id=self.ids[p["id"]])
            for bar in self.bars:
                if self.selection and not self.selection[1] <= bar["index"] <= self.selection[2]:
                    continue
                self._measure(part, p["id"], bar, endings)
        ET.indent(root, space=" ")
        if self.problems and self.selection is None:
            flags = self.score.setdefault("flags", [])
            for problem in self.problems:
                if problem not in flags:
                    flags.append(problem)
        return HEADER + ET.tostring(root, encoding="unicode") + "\n"

    def opening_changes(self, part, first, at0):
        """Expand the part-wide and numbered signs into the effective state on each staff."""
        state = {}
        for bar in self.bars:
            b = bar["index"]
            if b > first:
                break
            changes = at0 if b == first else self.measures.get((part, b), {}).get("changes", [])
            for c in changes:
                for staff in range(1, self.staves[part] + 1):
                    if c.get("staff", staff) == staff:
                        state[c["kind"], staff] = c["value"]
        changes = []
        for kind in ("key", "time", "clef"):
            values = [state.get((kind, s)) for s in range(1, self.staves[part] + 1)]
            if kind != "clef" and values.count(values[0]) == len(values):
                values = values[:1]
            for staff, value in enumerate(values, 1):
                if value is not None:
                    c = dict(kind=kind, onset="0", value=value)
                    if len(values) > 1:
                        c["staff"] = staff
                    changes.append(c)
        return changes

    def octave(self, part, bar, e, n):
        place = (bar, Fraction(e["onset"]))
        return n["octave"] + sum(
            octaves
            for start, end, octaves, staff in self.shift.get(part, ())
            if start <= place < end and staff in (None, e.get("staff", 1))
        )

    def _endings(self) -> dict:
        out: dict = {}  # bar -> [(side, ending element attributes, text)]
        for e in self.score.get("endings", []):
            number = ", ".join(str(n) for n in e["numbers"])
            out.setdefault(e["first"], []).append(("start", number, e["text"]))
            out.setdefault(e["last"], []).append(("stop", number, None))
        return out

    def _measure(self, part_el, part: str, bar: dict, endings: dict) -> None:
        b = bar["index"]
        m = self.measures.get((part, b))
        if m is None or not m["events"]:
            self.flag(f"part {part} has no events in bar {b}; written as a whole-bar rest", part, b)
            m = {
                **(m or {"part": part, "bar": b, "changes": []}),
                "events": _bar_rests(self, part, b),
            }
        attrib = (
            {"number": bar["number"]}
            if bar["number"]
            else {"number": str(b + 1), "implicit": "yes"}
        )
        el = _sub(part_el, "measure", **attrib)
        starts = [x for x in endings.get(b, []) if x[0] == "start"]
        if bar.get("break"):
            _sub(el, "print", **{f"new-{bar['break']}": "yes"})
        if bar.get("repeat_start") or starts:
            bl = _sub(el, "barline", location="left")
            if bar.get("repeat_start"):
                _sub(bl, "bar-style", "heavy-light")
            for _, number, text in starts:
                _sub(bl, "ending", text or None, number=number, type="start")
            if bar.get("repeat_start"):
                _sub(bl, "repeat", direction="forward")
        _Measure(self, el, part, m).write()
        stops = [x for x in endings.get(b, []) if x[0] == "stop"]
        right = bar.get("right")
        if right in RIGHT_STYLES or stops:
            bl = _sub(el, "barline", location="right")
            if right in RIGHT_STYLES:
                _sub(bl, "bar-style", RIGHT_STYLES[right])
            for _, number, _ in stops:
                _sub(bl, "ending", number=number, type="stop")
            if right == "repeat_end":
                _sub(bl, "repeat", direction="backward")


def _tremolo(t) -> tuple | None:
    """(type, strokes) of a score event's `tremolo`, or None when it has none MusicXML writes."""
    if not isinstance(t, dict) or t.get("type") not in TREMOLO_TYPES:
        return None
    strokes, (lo, hi) = t.get("strokes"), TREMOLO_STROKES
    if not isinstance(strokes, int) or isinstance(strokes, bool) or not lo <= strokes <= hi:
        return None
    return t["type"], strokes


def tremolos(events):
    """Printable signs, partners of starts, and warnings for one measure.

    Review, audition and export share this decision. An edit can break a pair after
    assembly. Keep both elapsed durations if that happens and report the missing sign.
    """
    marked, partners, problems = {}, {}, []
    if not any(e.get("tremolo") for e in events):
        return marked, partners, problems
    previous = {}
    for e in events:
        key = e.get("staff", 1), e["voice"]
        first = previous.pop(key, None)
        t = _tremolo(e.get("tremolo")) if e["kind"] == "note" else None
        if first is not None:
            duration = Fraction(first["duration"])
            if (
                t == ("stop", first["tremolo"]["strokes"])
                and not e["grace"]
                and Fraction(e["onset"]) == Fraction(first["onset"]) + duration
                and Fraction(e["duration"]) == duration
                and fingered(duration) is not None
            ):
                marked[id(first)] = "start", t[1]
                marked[id(e)] = t
                partners[id(first)] = e
                continue
            problems.append(f"Unmatched tremolo at {first['onset']}. Written without the strokes.")
        if e.get("tremolo") is None:
            continue
        if t and t[0] == "single":
            marked[id(e)] = t
        elif t and t[0] == "start" and not e["grace"]:
            previous[key] = e
        else:
            problems.append(f"Invalid tremolo at {e['onset']}. Written without the strokes.")
    for first in previous.values():
        problems.append(f"Unmatched tremolo at {first['onset']}. Written without the strokes.")
    return marked, partners, problems


def _bar_rests(w: _Writer, part: str, bar: int) -> list:
    """Whole-bar rests for a bar the score model leaves empty, one per staff: as long as the
    time signature in force, else a whole note."""
    t = w.time_at.get((part, bar))
    length = Fraction(t["beats"], t["beat_type"]) if t else Fraction(1)
    return [
        {
            "id": f"empty-{part}-{bar}-{staff}",
            "kind": "rest",
            "onset": "0",
            "duration": str(length),
            "voice": 1 + 4 * (staff - 1),
            "grace": False,
            "visible": True,
            "notes": [],
            "articulations": [],
            "staff": staff,
        }
        for staff in range(1, w.staves[part] + 1)
    ]


class _Measure:
    """The music of one part in one bar."""

    def __init__(self, w: _Writer, el, part: str, m: dict):
        self.w, self.el, self.part, self.m = w, el, part, m
        self.pos = 0  # ticks from the bar's start
        self.bar = m["bar"]
        self.time = w.time_at[(part, m["bar"])]
        self.time_length = Fraction(self.time["beats"], self.time["beat_type"]) if self.time else 0
        self.two = w.staves[part] == 2  # a part on two staves: notes and the rest name theirs

    def write(self) -> None:
        m = self.m
        at0 = [c for c in m["changes"] if Fraction(c["onset"]) == 0]
        first = self.bar == (self.w.selection[1] if self.w.selection else 0)
        if first and self.bar:
            at0 = self.w.opening_changes(self.part, self.bar, at0)
        self._attributes(at0, first=first, multirest=m.get("multirest"))
        items = [
            (Fraction(c["onset"]), "change", c) for c in m["changes"] if Fraction(c["onset"]) != 0
        ]
        items += [(Fraction(d["onset"]), "direction", d) for d in m.get("directions", [])]
        items += self.w.lines.get((self.part, self.bar), [])
        items.sort(key=lambda it: it[0])
        voices: dict = {}
        for e in m["events"]:
            voices.setdefault(e["voice"], []).append(e)
        late = []
        for k, v in enumerate(sorted(voices)):
            if k:
                self._move(0)
            for e in voices[v]:
                onset = self._ticks(e["onset"])
                if k == 0:
                    while items and self._ticks(items[0][0]) <= onset:
                        late += self._item(items.pop(0))
                if onset != self.pos:
                    self._move(onset, voice=v, staff=e.get("staff", 1))
                self._event(e)
        for it in items + late:
            t = self._ticks(it[0])
            if it[1] == "change":
                self._move(t)
                self._attributes([it[2]])
            else:
                self._direction(it, offset=0 if t == self.pos else t - self.pos)

    def _ticks(self, f) -> int:
        return self.w._ticks(f)

    def _move(self, t: int, voice=None, staff=None) -> None:
        if t > self.pos:
            fw = _sub(self.el, "forward")
            _sub(fw, "duration", t - self.pos)
            if voice is not None:
                _sub(fw, "voice", voice)
            if staff is not None and self.two:
                _sub(fw, "staff", staff)
        elif t < self.pos:
            _sub(_sub(self.el, "backup"), "duration", self.pos - t)
        self.pos = t

    def _item(self, it) -> list:
        """Write a change, direction or line at its onset in the first voice; returns it when
        it falls inside a note and has to wait until after the voices."""
        t = self._ticks(it[0])
        if t > self.pos:
            self._move(t)
        if t < self.pos and it[1] == "change":
            return [it]
        if it[1] == "change":
            self._attributes([it[2]])
        else:
            self._direction(it, offset=t - self.pos)
        return []

    def _attributes(self, changes: list, first=False, multirest=None) -> None:
        if not (changes or first or multirest):
            return
        at = _sub(self.el, "attributes")
        if first:
            _sub(at, "divisions", self.w.divisions)
        changes = list({(c["kind"], c.get("staff")): c for c in changes}.values())  # the last
        for c in (c for c in changes if c["kind"] == "key"):
            number = {"number": c["staff"]} if "staff" in c else {}
            _sub(_sub(at, "key", **number), "fifths", c["value"]["fifths"])
        times = [c for c in changes if c["kind"] == "time"]
        numbered = self.two and self.part in getattr(self.w.score, "_staff_time_edits", ())
        for c in times if numbered else times[:1]:
            v = c["value"]
            attrs = {"symbol": v["symbol"]} if "symbol" in v else {}
            if numbered and "staff" in c:
                attrs["number"] = c["staff"]
            t = _sub(at, "time", **attrs)
            _sub(t, "beats", v["beats"])
            _sub(t, "beat-type", v["beat_type"])
        if first and self.two:
            _sub(at, "staves", 2)
        for c in (c for c in changes if c["kind"] == "clef"):
            v = c["value"]
            el = _sub(at, "clef", **({"number": c["staff"]} if "staff" in c else {}))
            _sub(el, "sign", v["sign"])
            _sub(el, "line", v["line"])
            if v["octave"]:
                _sub(el, "clef-octave-change", v["octave"])
        interval = self.w.transpositions.get(self.part)
        clef = next((c["value"] for c in changes if c["kind"] == "clef"), None)
        if interval and interval[:2] == (0, 0) and clef:
            # The pitch reader has already included an explicit octave clef.
            interval = (0, 0, interval[2] - clef["octave"])
        elif not first:
            interval = None
        if interval and interval != self.w.active_transpose.get(self.part, (0, 0, 0)):
            self.w.active_transpose[self.part] = interval
            diatonic, chromatic, octaves = interval
            transpose = _sub(at, "transpose")
            _sub(transpose, "diatonic", diatonic)
            _sub(transpose, "chromatic", chromatic)
            if octaves:
                _sub(transpose, "octave-change", octaves)
        if multirest:
            _sub(_sub(at, "measure-style"), "multiple-rest", multirest)

    def _direction(self, it, offset: int) -> None:
        _, kind, x = it
        if kind == "line":
            tag, attrib, staff = x
            d = _sub(self.el, "direction")
            _sub(_sub(d, "direction-type"), tag, **attrib)
        else:
            staff = x.get("staff")
            d = _sub(self.el, "direction", placement=x["placement"])
            dt = _sub(d, "direction-type")
            if x["kind"] == "dynamic":
                dyn = _sub(dt, "dynamics")
                if x["text"] in DYNAMICS:
                    _sub(dyn, x["text"])
                else:
                    _sub(dyn, "other-dynamics", x["text"])
            else:
                _sub(
                    dt,
                    "words",
                    x["text"],
                    **({"font-weight": "bold"} if x["kind"] == "tempo" else {}),
                )
        if offset:
            _sub(d, "offset", offset)
        if staff is not None and self.two:
            _sub(d, "staff", staff)

    def _event(self, e: dict) -> None:
        """One event; a duration no single note value writes is written as tied notes (rests
        as successive rests), each with its type."""
        dur = Fraction(e["duration"])
        # a rest alone in its voice that lasts the bar's time signature is a whole-bar rest
        alone = sum(1 for x in self.m["events"] if x["voice"] == e["voice"]) == 1
        time_length = self.time_length
        if self.part in getattr(self.w.score, "_staff_time_edits", ()):
            meter, _ = self.w.score._meters[self.part, self.bar, e.get("staff", 1)]
            if meter:
                time_length = Fraction(meter["beats"], meter["beat_type"])
        whole_bar = (
            e["kind"] == "rest"
            and alone
            and Fraction(e["onset"]) == 0
            and (dur == time_length or bool(self.m.get("multirest")))
        )
        if dur <= 0 and not e["grace"]:
            self.w.flag(f"an event of duration {dur} at {e['onset']} left out", self.part, self.bar)
            return
        tremolo = self.w.tremolos.get(id(e))
        paired = tremolo is not None and tremolo[0] != "single"  # half its written value
        if whole_bar or paired:
            segments = [dur]
        elif e["grace"]:  # a grace note takes no time: its value is only printed
            segments = [dur if notated(dur) else (pieces(nearest(dur)) or [SHORTEST])[0]]
        else:
            segments = pieces(dur)
            if segments is None:
                self.w.flag(
                    f"a duration of {dur} at {e['onset']} that no note values write, written as "
                    f"{nearest(dur)}",
                    self.part,
                    self.bar,
                )
                segments = pieces(nearest(dur))
        for si, seg in enumerate(segments):
            first, last = si == 0, si == len(segments) - 1
            form = None if whole_bar else fingered(seg) if paired else notated(seg)
            for k, n in enumerate(e["notes"] or [None]):
                el = _sub(self.el, "note", **({} if e["visible"] else {"print-object": "no"}))
                if self.w.selection:
                    source = n["id"] if n is not None else e["id"]
                    el.set("id", source if first else f"{source}-piece-{si + 1}")
                    self.w.order.append(source)
                if e["grace"]:
                    _sub(el, "grace")
                if k:
                    _sub(el, "chord")
                if n is None:
                    _sub(el, "rest", **({"measure": "yes"} if whole_bar else {}))
                else:
                    self._pitch(el, e, n)
                if not e["grace"]:
                    _sub(el, "duration", self._ticks(seg))
                ties = []
                if n is not None and (not first or n["id"] in self.w.tie_stops):
                    ties.append("stop")
                if n is not None and (not last or n["id"] in self.w.tie_to):
                    ties.append("start")
                for t in ties:
                    _sub(el, "tie", type=t)
                _sub(el, "voice", e["voice"])
                if form is not None:
                    _sub(el, "type", form[0])
                    for _ in range(form[1]):
                        _sub(el, "dot")
                if first and n is not None and n.get("accidental"):
                    _sub(el, "accidental", n["accidental"])
                if form is not None and form[2] and not e["grace"]:
                    tm = _sub(el, "time-modification")
                    _sub(tm, "actual-notes", form[2][0])
                    _sub(tm, "normal-notes", form[2][1])
                if self.two:
                    _sub(el, "staff", e.get("staff", 1))
                if first and k == 0:
                    for b in e.get("beams", []):
                        _sub(el, "beam", b["value"], number=b["level"])
                self._notations(
                    el,
                    e if first and k == 0 else None,
                    n if first else None,
                    ties,
                    tremolo if k == 0 else None,  # strokes on every tied piece, once per chord
                )
            if not e["grace"]:
                self.pos += self._ticks(seg)

    def _pitch(self, el, e, n) -> None:
        octave = self.w.octave(self.part, self.bar, e, n)
        p = _sub(el, "pitch")
        _sub(p, "step", n["step"])
        if n["alter"]:
            _sub(p, "alter", n["alter"])
        _sub(p, "octave", octave)

    def _notations(self, el, e, n, ties, tremolo=None) -> None:
        slurs = self.w.slurs.get(n["id"], []) if n is not None else []
        arts = e["articulations"] if e is not None else []
        signs = e.get("notations") if e is not None else None
        signs = signs if isinstance(signs, list) else []
        fermata = "fermata" in signs
        unwritten = [s for s in signs if s not in SCORE_NOTATIONS]
        if unwritten:
            self.w.flag(
                f"notations {unwritten} have no MusicXML element here; left out",
                self.part,
                self.bar,
            )
        if not (ties or slurs or arts or tremolo or fermata):
            return
        nt = _sub(el, "notations")
        for t in ties:
            _sub(nt, "tied", type=t)
        for kind, number in sorted(slurs, key=lambda s: s[0] != "stop"):
            _sub(nt, "slur", type=kind, number=number)
        plain = [a for a in arts if a in ARTICULATIONS]
        tech = [a for a in arts if a in TECHNICAL]
        unknown = set(arts) - set(plain) - set(tech)
        if unknown:
            self.w.flag(
                f"articulations {sorted(unknown)} have no MusicXML element; left out",
                self.part,
                self.bar,
            )
        if plain:
            a = _sub(nt, "articulations")
            for x in plain:
                _sub(a, x)
        if tech:
            a = _sub(nt, "technical")
            for x in tech:
                _sub(a, x)
        if tremolo is not None:
            _sub(_sub(nt, "ornaments"), "tremolo", tremolo[1], type=tremolo[0])
        if fermata:
            _sub(nt, "fermata")
