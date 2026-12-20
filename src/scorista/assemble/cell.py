"""The marks of one cell read as rhythmic items: chords and rests with their notated values,
dots, tuplets, accidentals, articulations and tremolos, plus the clef, key and time signs
printed in the cell. Onsets and voices are decided later (`schedule`), once the page knows
the bar's length.

All distances are in staff spaces of the cell's staff (`s`). The thresholds were measured on
generator pages (docs/assembly.md lists them with the measurement); every mark the rules cannot
place is kept in `CellReading.loose` with the reason, for the checks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from scorista.formats import geometry as geo
from scorista.formats.schema import family

HEAD_VALUE = {
    "doublewhole": Fraction(2),
    "whole": Fraction(1),
    "half": Fraction(1, 2),
    "black": Fraction(1, 4),
}
REST_VALUE = {
    "doublewhole": Fraction(2),
    "whole": Fraction(1),
    "half": Fraction(1, 2),
    "quarter": Fraction(1, 4),
    "8th": Fraction(1, 8),
    "16th": Fraction(1, 16),
    "32nd": Fraction(1, 32),
    "64th": Fraction(1, 64),
}
FLAG_COUNT = {"8th": 1, "16th": 2, "32nd": 3, "64th": 4}
TYPE_NAME = {
    Fraction(2): "breve",
    Fraction(1): "whole",
    Fraction(1, 2): "half",
    Fraction(1, 4): "quarter",
    Fraction(1, 8): "eighth",
    Fraction(1, 16): "16th",
    Fraction(1, 32): "32nd",
    Fraction(1, 64): "64th",
    Fraction(1, 128): "128th",
}
# glyph class -> MusicXML articulation or technical name (as the ground truth writes them)
ARTICULATIONS = {
    "artic.staccato": "staccato",
    "artic.accent": "accent",
    "artic.tenuto": "tenuto",
    "artic.wedge.above": "staccatissimo",
    "artic.wedge.below": "staccatissimo",
    "artic.marcato.above": "strong-accent",
    "artic.softaccent": "soft-accent",
    "artic.harmonic": "harmonic",
    "artic.open": "open-string",
    "artic.bow.down": "down-bow",
    "artic.bow.up": "up-bow",
}
# marks printed after the note they belong to, MusicXML articulation names
AFTER_NOTE = {"breath.comma": "breath-mark", "caesura": "caesura"}
# glyph class -> MusicXML notation that is not an articulation
NOTATIONS = {
    "fermata.above": "fermata",
    "fermata.below": "fermata",
    "ornament.trill": "trill-mark",
    "ornament.turn": "turn",
    "ornament.turn.inverted": "inverted-turn",
    "ornament.mordent.short": "inverted-mordent",
    "ornament.tremblement": "tremblement",
}
ACCIDENTALS = {
    "sharp": "sharp",
    "flat": "flat",
    "natural": "natural",
    "doublesharp": "double-sharp",
    "doubleflat": "flat-flat",
}
# tuplet number -> the number of notes it stands in for (3 in the time of 2, ...)
# the first is read unless the bar only adds up with another
TUPLET_NORMAL = {
    2: (3,),
    3: (2,),
    4: (3, 6),
    5: (4,),
    6: (4,),
    7: (4, 8),
    8: (6,),
    9: (8,),
    10: (8,),
    11: (8,),
    12: (8,),
    13: (8,),
}

# thresholds, in staff spaces
STEM_X = 0.3  # a head's left or right edge to its stem's centre line
STEM_X_FAR = 0.5  # the same for a head and a stem that found nothing nearer (scan boxes)
STEM_Y = 0.6  # a head's centre beyond the end of its stem
STEM_END = 0.5  # a stem's notehead end to the centre of its outer notehead
# glyph families whose marks cannot share their ink with another of the family
MERGED = ("accidental", "rest", "clef", "timesig", "dot", "artic", "fermata", "tuplet", "flag")
DUPLICATE_X = 0.25  # two stem marks on one line: the same stroke found twice
OFF_GRID = 0.35  # staff positions (not spaces) between a notehead's centre and its position
BEAM_X = 0.35  # a beam stroke's end beyond the stem it ends on
LEVEL_GAP = 0.5  # strokes closer than this at a stem are one beam level (levels lie 0.75 to
# 0.83 apart, centre to centre; on scans the strokes of one beam differ by up to about 0.5)
GRACE_SCALE = 0.7  # grace notes are engraved at about 70% size: their beams lie closer
BEAM_Y = 0.5  # a beam stroke beyond the end of a stem
FLAG_X = 0.65  # a flag's left edge to its stem (scan boxes reach 0.5 left of the stem)
DOT_X = (0.1, 1.6)  # first dot centre right of the event's right edge (older editions
# print dots up to 1.5 spaces from the head; the nearest head to the left is taken)
DOT_NEXT = (0.3, 1.0)  # a further dot right of the dot before it
DOT_Y = 0.8
ACC_GAP = 2.2  # accidental's right edge to its head's left edge
ACC_NEAR = 1.0  # the innermost accidental column of the first chord lies closer than this
ACC_CLUSTER = 0.6  # the first chord's accidentals stand closer together than this
ACC_SPLIT = 0.8  # a key signature ending closer than this to the note's accidentals: flagged
ACC_KEY_NEAR = 1.05  # a key accidental this close to a head at its position: flagged (measured:
# a note's accidental lies 0.24 to 1.9 spaces before its head, a key's at least 1.02)
ARTIC_X = 0.6
ARTIC_Y = 7.0
TUPLET_CENTRE = 0.75  # a tuplet number over the middle of the notes it governs
TIE_START = 1.2  # a tie starts at the right side of its head, at most this far above or below


def mark_name(cls: str) -> str:
    """A printed sign's name for a musician reading a finding."""
    fam = family(cls)
    name = ARTICULATIONS.get(cls) or NOTATIONS.get(cls) or AFTER_NOTE.get(cls)
    if name:
        return name.replace("-", " ")
    if fam == "accidental":
        return {"doublesharp": "double sharp", "doubleflat": "double flat"}.get(
            shape(cls), shape(cls)
        )
    return {
        "timesig": "time signature",
        "curve": "tie or slur",
        "slash": "grace slash",
        "artic": "articulation",
    }.get(fam, fam)


def shape(cls: str) -> str:
    """The shape part of a class name: `notehead.black.small` -> `black`."""
    parts = cls.split(".")
    return parts[1] if len(parts) > 1 else ""


def small(cls: str) -> bool:
    return cls.endswith(".small")


def centre(m) -> tuple[float, float]:
    b = m["box"]
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


@dataclass
class Stem:
    mark: dict
    x: float
    top: float
    bottom: float
    heads: list = field(default_factory=list)
    copies: list = field(default_factory=list)  # the same stroke found again


def _iou(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - w * h
    return w * h / union if union > 0 else 0.0


@dataclass
class Item:
    """One event being read: a chord (heads on one stem, or stemless heads in one column) or
    a rest."""

    kind: str  # note or rest
    heads: list  # notehead marks, bottom to top
    rest: dict | None
    stem: Stem | None
    grace: bool
    base: Fraction | None  # notated value before dots and tuplets; None: not decidable
    dots: int = 0
    tuplet: tuple | None = None  # (actual, normal)
    beams: list = field(default_factory=list)  # (level, stroke mark)
    flags: list = field(default_factory=list)
    accidentals: dict = field(default_factory=dict)  # head id -> accidental mark
    articulations: list = field(default_factory=list)  # (name, mark)
    notations: list = field(default_factory=list)  # (name, mark)
    tremolo: dict | None = None
    tremolo_marks: list = field(default_factory=list)
    dot_marks: list = field(default_factory=list)
    other_marks: list = field(default_factory=list)
    whole_bars: int | None = None
    voice: int = 1
    onset: Fraction | None = None
    fingered: bool = False  # one of the two notes of a fingered tremolo: half the value

    @property
    def box(self) -> list:
        ms = self.heads if self.heads else [self.rest]
        return [
            min(m["box"][0] for m in ms),
            min(m["box"][1] for m in ms),
            max(m["box"][2] for m in ms),
            max(m["box"][3] for m in ms),
        ]

    @property
    def x(self) -> float:
        return self.box[0]

    @property
    def stem_dir(self) -> str | None:
        if self.stem is None or not self.heads:
            return None
        mid = (self.stem.top + self.stem.bottom) / 2
        cy = sum(centre(h)[1] for h in self.heads) / len(self.heads)
        return "up" if cy > mid else "down"

    @property
    def value(self) -> Fraction | None:
        """Sounding duration from the notated value, dots, tuplet and fingered tremolo."""
        if self.base is None:
            return None
        v = self.base * (2 - Fraction(1, 2**self.dots))
        if self.tuplet is not None:
            v *= Fraction(self.tuplet[1], self.tuplet[0])
        if self.fingered:
            v /= 2
        return v

    @property
    def marks(self) -> list:
        """Ids of every mark the item was read from."""
        out = [h["id"] for h in self.heads]
        if self.rest is not None:
            out.append(self.rest["id"])
        if self.stem is not None:
            out.append(self.stem.mark["id"])
            out += [m["id"] for m in self.stem.copies]
        out += [b["id"] for _, b in self.beams]
        out += [f["id"] for f in self.flags]
        out += [a["id"] for a in self.accidentals.values()]
        out += [m["id"] for m in self.dot_marks]
        out += [m["id"] for _, m in self.articulations]
        out += [m["id"] for _, m in self.notations]
        out += [m["id"] for m in self.tremolo_marks]
        out += [m["id"] for m in self.other_marks]
        return list(dict.fromkeys(out))


@dataclass
class Sign:
    kind: str  # clef, key, time
    value: dict
    marks: list
    x: float


@dataclass
class CellReading:
    cell: str
    items: list
    signs: list
    loose: list  # (mark, reason): marks the rules attached to nothing
    doubts: list  # (kind, marks, text): readings the rules had to choose between
    tuplet_marks: list  # (number, marks, items)
    timing: list = field(default_factory=list)  # doubts of the latest `schedule`, as `doubts`
    copies: list = field(default_factory=list)  # ids of marks found twice, merged with a twin


class CellReader:
    """Reads one cell. `marks` are the marks the cell owns; `staff_marks` every mark of its
    staff (beams and curves may be owned by a neighbouring cell)."""

    def __init__(self, staff: dict, cell_id: str, marks: list, staff_marks: list):
        self.staff, self.cell = staff, cell_id
        self.s = staff["staff_space"]
        self.loose, self.doubts = [], []
        self.marks = self._merge_glyphs(marks)
        self.by_fam = {}
        for m in self.marks:
            self.by_fam.setdefault(family(m["cls"]), []).append(m)
        self.staff_beams = [m for m in staff_marks if m["cls"] == "beam"]

    def _merge_glyphs(self, marks) -> list:
        """One glyph per glyph: two marks of a family in `MERGED` whose boxes cover each other
        (box overlap at least half) are one glyph the reader found twice, kept as the one it
        scored higher; when the two classes differ, the reading is flagged."""
        kept, self.glyph_copies = [], []
        for m in sorted(marks, key=lambda m: -(m.get("score") or 1)):
            twin = next(
                (
                    k
                    for k in kept
                    if family(k["cls"]) == family(m["cls"]) in MERGED
                    and _iou(k["box"], m["box"]) >= 0.5
                ),
                None,
            )
            if twin is None:
                kept.append(m)
                continue
            self.glyph_copies.append(m["id"])
            if twin["cls"] != m["cls"]:
                self.doubts.append(
                    (
                        "ambiguous",
                        [twin["id"], m["id"]],
                        f"Check this {mark_name(m['cls'])}. "
                        "The same sign has two possible readings.",
                    )
                )
        return kept

    def fam(self, name: str) -> list:
        return self.by_fam.get(name, [])

    def read(self) -> CellReading:
        stems = self._merge_stems([self._stem(m) for m in self.fam("stem")])
        items = self._chords(stems) + self._rests()
        self._durations(items)
        self._dots(items)
        signs = self._signs(items)
        self._articulations(items)
        self._tremolos(items, stems)
        tuplets = self._tuplets(items)
        for m in self.fam("slash"):  # the slash of a grace note: kept with its item
            it = self._nearest(items, centre(m), lambda it: it.grace)
            if it is None:
                self.loose.append((m, "This slash has no grace note beside it."))
            else:
                it.other_marks.append(m)
        copies = [m["id"] for st in stems for m in st.copies]
        copies += [m["id"] for ms in self.head_copies.values() for m in ms] + self.glyph_copies
        return CellReading(self.cell, items, signs, self.loose, self.doubts, tuplets, copies=copies)

    # ---- chords ----------------------------------------------------------------------------
    def _stem(self, m) -> Stem:
        ((a, b),) = m["geometry"]["segments"]
        return Stem(m, (a[0] + b[0]) / 2, min(a[1], b[1]), max(a[1], b[1]))

    def _merge_stems(self, stems) -> list:
        """One stem per stroke: two stem marks on one line that overlap over at least half
        the shorter (a stroke the reader found twice) become one, spanning both."""
        kept: list[Stem] = []
        for st in sorted(stems, key=lambda st: st.top - st.bottom):  # longest first
            for k in kept:
                overlap = min(k.bottom, st.bottom) - max(k.top, st.top)
                if abs(k.x - st.x) <= DUPLICATE_X * self.s and overlap >= 0.5 * (
                    st.bottom - st.top
                ):
                    k.top, k.bottom = min(k.top, st.top), max(k.bottom, st.bottom)
                    k.copies.append(st.mark)
                    break
            else:
                kept.append(st)
        return kept

    def _merge_heads(self, heads) -> list:
        """One notehead per head: a notehead mark that covers another of the same class at
        the same position (the reader found it twice) goes with it. Two that cover each other
        at different positions are flagged."""
        kept: list[dict] = []
        self.head_copies: dict = {}
        for h in sorted(heads, key=lambda h: -(h.get("score") or 1)):
            twin = next((k for k in kept if _iou(k["box"], h["box"]) >= 0.5), None)
            if twin is None:
                kept.append(h)
            elif twin["position"] == h["position"] and twin["cls"] == h["cls"]:
                self.head_copies.setdefault(twin["id"], []).append(h)
            else:
                kept.append(h)
                self.doubts.append(
                    (
                        "ambiguous",
                        [twin["id"], h["id"]],
                        "Two noteheads appear in the same spot. Check the pitch.",
                    )
                )
        return kept

    def _chords(self, stems) -> list:
        s = self.s
        heads = self._merge_heads(self.fam("notehead"))
        for h in heads:
            raw = geo.raw_position(self.staff, *centre(h))
            if abs(raw - h["position"]) > OFF_GRID:
                self.doubts.append(
                    (
                        "position",
                        [h["id"]],
                        "This notehead lies between a line and a space. Check the pitch.",
                    )
                )
        free = list(heads)
        # first at the head's edge; then the heads left over may take a stem that has no
        # head yet a little further in or out (scan boxes do not hug the ink)
        for reach in (STEM_X, STEM_X_FAR):
            held = {id(st) for st in stems if st.heads} if reach == STEM_X_FAR else set()
            left = []
            for h in free:
                x0, _, x1, _ = h["box"]
                cy = centre(h)[1]
                scored = []
                for st in stems:
                    if id(st) in held:
                        continue  # holds the heads of the first pass
                    dx = min(abs(st.x - x0), abs(st.x - x1))
                    beyond = max(0.0, st.top - cy, cy - st.bottom)
                    if dx <= reach * s and beyond <= STEM_Y * s:
                        scored.append((round(beyond / s, 1), dx, st))
                if not scored:
                    left.append(h)
                    continue
                scored.sort(key=lambda t: (t[0], t[1]))
                if len(scored) > 1 and scored[0][:2] == scored[1][:2]:
                    self.doubts.append(
                        (
                            "ambiguous",
                            [h["id"]],
                            "Check which of these two stems belongs to the notehead.",
                        )
                    )
                scored[0][2].heads.append(h)
            free = left
        items = []
        for st in stems:
            if not st.heads:
                self.loose.append(
                    (st.mark, "Check for a missing notehead at the end of this stem.")
                )
                continue
            hs = sorted(st.heads, key=lambda h: -centre(h)[1])
            grace = all(small(h["cls"]) for h in hs)
            items.append(Item("note", hs, None, st, grace, None))
        # stemless heads: one chord per column of overlapping heads
        free.sort(key=lambda h: h["box"][0])
        columns: list[list] = []
        for h in free:
            if columns and h["box"][0] <= max(g["box"][2] for g in columns[-1]) + 0.3 * s:
                columns[-1].append(h)
            else:
                columns.append([h])
        for col in columns:
            hs = sorted(col, key=lambda h: -centre(h)[1])
            items.append(Item("note", hs, None, None, all(small(h["cls"]) for h in hs), None))
        for it in items:
            it.other_marks += [c for h in it.heads for c in self.head_copies.get(h["id"], [])]
        return items

    def _rests(self) -> list:
        return [Item("rest", [], m, None, small(m["cls"]), None) for m in self.fam("rest")]

    # ---- durations -------------------------------------------------------------------------
    def _durations(self, items) -> None:
        s = self.s
        flags = list(self.fam("flag"))
        for it in items:
            if it.kind == "rest":
                it.base = REST_VALUE.get(shape(it.rest["cls"]))
                if it.base is None:
                    self.doubts.append(
                        ("unknown", [it.rest["id"]], "Check the length of this rest.")
                    )
                continue
            shapes = {shape(h["cls"]) for h in it.heads}
            if "black" in shapes:
                head = "black"
            elif shapes & {"half", "diamond"}:
                head = "half"
            elif "whole" in shapes:
                head = "whole"
            else:
                head = "doublewhole"
            if len(shapes - {"diamond"}) > 1:
                self.doubts.append(
                    (
                        "ambiguous",
                        [h["id"] for h in it.heads],
                        "These noteheads share a stem but have different shapes. Check the chord.",
                    )
                )
            base = HEAD_VALUE[head]
            st = it.stem
            if st is None:
                if head in ("black", "half"):
                    self.doubts.append(
                        (
                            "no_stem",
                            [h["id"] for h in it.heads],
                            "This notehead needs a stem. Check the note value.",
                        )
                    )
                it.base = base
                continue
            up = it.stem_dir == "up"
            far = st.top if up else st.bottom
            touching = []
            for b in self.staff_beams:
                ((p, q),) = b["geometry"]["segments"]
                if not p[0] - BEAM_X * s <= st.x <= q[0] + BEAM_X * s:
                    continue
                t = 0.0 if q[0] == p[0] else (st.x - p[0]) / (q[0] - p[0])
                y = p[1] + (q[1] - p[1]) * min(1.0, max(0.0, t))
                if not st.top - BEAM_Y * s <= y <= st.bottom + BEAM_Y * s:
                    continue
                ys = [centre(h)[1] for h in it.heads]
                if min(ys) - 0.5 * s <= y <= max(ys) + 0.5 * s:
                    continue  # across the heads, not at the free end: not this stem's beam
                touching.append((abs(y - far), abs(b["geometry"]["offset"][1]), b))
            level = self._levels(it, touching)
            mine = []
            for f in flags:
                fx0, fy0, fx1, fy1 = f["box"]
                if abs(fx0 - st.x) <= FLAG_X * s and fy0 - BEAM_Y * s <= far <= fy1 + BEAM_Y * s:
                    mine.append(f)
            for f in mine:
                flags.remove(f)
            it.flags = mine
            # a stem carries one flag glyph (eighth, sixteenth, ...): two found on one stem are
            # one glyph read twice; the larger count stands, and the doubt is flagged
            counts = {FLAG_COUNT.get(shape(f["cls"]), 1) for f in mine}
            if len(counts) > 1:
                self.doubts.append(
                    (
                        "ambiguous",
                        [f["id"] for f in mine],
                        "This stem has two different flags. Check the note value.",
                    )
                )
            n = level + max(counts, default=0)
            if shapes == {"diamond"}:  # a hollow diamond (harmonic) at any value
                head = "black" if n else "half"
                base = HEAD_VALUE[head]
                if not n:
                    self.doubts.append(
                        (
                            "ambiguous",
                            [h["id"] for h in it.heads],
                            "Is this diamond notehead a half note or a quarter note?",
                        )
                    )
            if head != "black" and n:
                self.doubts.append(
                    (
                        "ambiguous",
                        [h["id"] for h in it.heads],
                        "The notehead shape and the beams or flags suggest different note values.",
                    )
                )
                n = 0
            it.base = base / 2**n
            near = st.bottom if up else st.top  # the stem starts at its outer notehead
            if min(abs(centre(h)[1] - near) for h in it.heads) > STEM_END * s:
                self.doubts.append(
                    (
                        "no_head",
                        [st.mark["id"]],
                        "Check for a missing notehead at the end of this stem.",
                    )
                )
        for f in flags:
            self.loose.append((f, "This flag has no stem."))

    def _levels(self, it, touching) -> int:
        """Beam levels at a stem. Strokes whose centres lie within `LEVEL_GAP` of each other
        at the stem are one level (pieces of one beam meeting there, or one beam found
        twice): levels lie 0.75 to 0.83 spaces apart, centre to centre. Returns the number
        of levels."""
        if not touching:
            return 0
        gap = LEVEL_GAP * self.s * (GRACE_SCALE if it.grace else 1)
        level, last = 0, None
        for d, _, b in sorted(touching, key=lambda x: x[0]):
            if last is None or d - last > gap:
                level += 1
            last = d
            it.beams.append((level, b))
        return level

    def _dots(self, items) -> None:
        s = self.s
        dots = sorted(self.fam("dot"), key=lambda d: centre(d)[0])
        owner = {}  # dot id -> (item, row y)
        for d in dots:
            dx, dy = centre(d)
            prev = [
                e
                for e in dots
                if e["id"] in owner
                and DOT_NEXT[0] * s <= dx - centre(e)[0] <= DOT_NEXT[1] * s
                and abs(dy - centre(e)[1]) <= 0.25 * s
            ]
            if prev:
                owner[d["id"]] = (owner[prev[0]["id"]][0], owner[prev[0]["id"]][1])
                continue
            best = None
            for it in items:
                x1 = it.box[2]
                if not DOT_X[0] * s <= dx - x1 <= DOT_X[1] * s:
                    continue
                ys = [centre(h)[1] for h in it.heads] or [centre(it.rest)[1]]
                vy = min(abs(dy - y) for y in ys)
                if it.rest is not None and it.rest["box"][1] - 0.5 * s <= dy <= it.rest["box"][3]:
                    vy = 0.0
                if vy <= DOT_Y * s and (best is None or (vy, dx - x1) < best[0]):
                    best = ((vy, dx - x1), it)
            if best is None:
                self.loose.append((d, "This dot has no note or rest beside it."))
                continue
            owner[d["id"]] = (best[1], round(dy / (0.25 * s)))
        rows = {}
        for d in dots:
            if d["id"] in owner:
                it, row = owner[d["id"]]
                it.dot_marks.append(d)
                rows.setdefault(id(it), {}).setdefault(row, 0)
                rows[id(it)][row] += 1
        for it in items:
            if id(it) in rows:
                it.dots = max(rows[id(it)].values())

    # ---- clef, key, time and accidentals ----------------------------------------------------
    def _signs(self, items) -> list:
        s = self.s
        signs = []
        for c in self.fam("clef"):
            parts = c["cls"].split(".")
            sign = parts[1].upper()
            line = (c["position"] + 4) // 2 + 1 if c["position"] is not None else None
            octave = {"8vb": -1, "8va": 1}.get(parts[2] if len(parts) > 2 else "", 0)
            if line is None or not 1 <= line <= 5 or c["position"] % 2:
                self.doubts.append(
                    ("unknown", [c["id"]], "Check which staff line this clef marks.")
                )
                continue
            value = {"sign": sign, "line": line, "octave": octave}
            signs.append(Sign("clef", value, [c["id"]], c["box"][0]))
        signs += self._time(items)
        firsts = [it for it in items if it.kind == "note" or not it.grace]
        start = min((it.box[0] for it in firsts), default=float("inf"))
        heads = [h for it in items for h in it.heads]
        accs = [a for a in self.fam("accidental") if a["position"] is not None]
        for a in self.fam("accidental"):
            if a["position"] is None:  # printed over an ornament: kept with the note it is over
                it = self._nearest(items, centre(a), lambda it: it.kind == "note")
                if it is not None:
                    it.other_marks.append(a)
                else:
                    self.loose.append(
                        (a, "Check which note carries the ornament under this accidental.")
                    )
        right = self._parentheses(accs)  # cautionary accidentals: never a key signature
        zone = sorted(
            (a for a in accs if a["box"][2] <= start and a["id"] not in right),
            key=lambda a: a["box"][0],
        )
        times = [sg.x for sg in signs if sg.kind == "time"]
        first = min(firsts, key=lambda it: it.box[0]) if firsts else None
        key = self._key_split(zone, first, times)
        if key:
            value = self._key_value(key)
            if value is None:
                self.doubts.append(
                    (
                        "unknown",
                        [a["id"] for a in key],
                        "Check the opening accidentals. They do not form a standard key signature.",
                    )
                )
                for a in key:
                    self.loose.append((a, "Check which note this accidental belongs to."))
            else:
                signs.append(
                    Sign("key", {"fifths": value}, [a["id"] for a in key], key[0]["box"][0])
                )
        taken = {a["id"] for a in key}
        pairs = []
        for a in accs:
            if a["id"] in taken:
                continue
            for h in heads:
                gap = h["box"][0] - right.get(a["id"], a)["box"][2]
                if h["position"] == a["position"] and -0.3 * s <= gap <= ACC_GAP * s:
                    pairs.append((gap, a, h))
        pairs.sort(key=lambda t: t[0])
        used_a, used_h = set(), set()
        for _, a, h in pairs:
            if a["id"] in used_a or h["id"] in used_h:
                continue
            used_a.add(a["id"])
            used_h.add(h["id"])
            it = next(it for it in items if h in it.heads)
            it.accidentals[h["id"]] = a
            it.other_marks += self.paren_marks.get(a["id"], [])
        for a in accs:
            if a["id"] not in taken and a["id"] not in used_a:
                self.loose.append((a, "Check which note this accidental belongs to."))
        signs.sort(key=lambda sg: sg.x)
        return signs

    def _parentheses(self, accs) -> dict:
        """Accidentals between a left and a right parenthesis (cautionary): accidental id ->
        the right parenthesis, from whose edge the gap to the notehead is measured. The
        parentheses are kept in `paren_marks` for the note."""
        s = self.s
        lefts = [m for m in self.marks if m["cls"].startswith("paren.left")]
        rights = [m for m in self.marks if m["cls"].startswith("paren.right")]
        out, self.paren_marks = {}, {}

        def beside(p, a, side):
            gap = a["box"][0] - p["box"][2] if side == "left" else p["box"][0] - a["box"][2]
            return -0.2 * s <= gap <= 0.5 * s and p["box"][1] <= centre(a)[1] <= p["box"][3]

        for a in accs:
            left = [p for p in lefts if beside(p, a, "left")]
            right = [p for p in rights if beside(p, a, "right")]
            if left and right:
                out[a["id"]] = right[0]
                self.paren_marks[a["id"]] = [left[0], right[0]]
        return out

    @staticmethod
    def _with_rests(group, pool, n) -> list:
        """`group` grown by the rests next to it in `pool` (left to right) up to n items."""
        group = list(group)
        while len(group) < n:
            k0, k1 = pool.index(group[0]), pool.index(group[-1])
            near = [k for k in (k0 - 1, k1 + 1) if 0 <= k < len(pool) and pool[k].kind == "rest"]
            if not near:
                break
            if near[0] < k0:
                group.insert(0, pool[near[0]])
            else:
                group.append(pool[near[0]])
        return group

    def _key_split(self, zone, first, times) -> list:
        """The accidentals of `zone` (left of the first event) that form the key signature;
        the rest belong to the first chord: those sit at its heads' positions, stand close
        together (`ACC_CLUSTER`) apart from the key signature, and reach to within
        `ACC_NEAR` of the heads. A split that could go either way is flagged."""
        if not zone:
            return []
        if times:  # a time signature closes the key signature
            return [a for a in zone if a["box"][2] <= min(times)]
        s = self.s
        positions = [h["position"] for h in first.heads] if first is not None else []
        x0 = first.box[0] if first is not None else float("inf")

        def gap(k):  # between the k-th accidental and those before it
            return zone[k]["box"][0] - max(a["box"][2] for a in zone[:k])

        k = next(
            (
                k
                for k in range(len(zone))
                if all(
                    [a["position"] for a in zone[k:]].count(p) <= positions.count(p)
                    for p in {a["position"] for a in zone[k:]}
                )
                and x0 - max(a["box"][2] for a in zone[k:]) <= ACC_NEAR * s
                and all(gap(j) <= ACC_CLUSTER * s for j in range(k + 1, len(zone)))
                and (k == 0 or gap(k) > ACC_CLUSTER * s)
            ),
            len(zone),
        )
        ids = [a["id"] for a in zone]
        if 0 < k < len(zone) and gap(k) <= ACC_SPLIT * s:
            self.doubts.append(
                (
                    "ambiguous",
                    ids,
                    "Check where the key signature ends and the first note’s accidentals begin.",
                )
            )
        elif (
            k == len(zone)
            and zone[-1]["position"] in positions
            and (x0 - zone[-1]["box"][2] <= ACC_KEY_NEAR * s)
        ):
            self.doubts.append(
                (
                    "ambiguous",
                    ids,
                    "Does this accidental belong to the key signature or to the first note?",
                )
            )
        return zone[:k]

    @staticmethod
    def _key_value(key) -> int | None:
        kinds = [shape(a["cls"]) for a in key]
        while kinds and kinds[0] == "natural":
            kinds = kinds[1:]
        if not kinds:
            return 0
        if len(set(kinds)) != 1 or kinds[0] not in ("sharp", "flat") or len(kinds) > 7:
            return None
        return len(kinds) if kinds[0] == "sharp" else -len(kinds)

    def _time(self, items) -> list:
        s = self.s
        digits = [m for m in self.fam("timesig") if shape(m["cls"]).isdigit()]
        out = []
        for m in self.fam("timesig"):
            if shape(m["cls"]) in ("common", "cut"):
                beats = (4, 4) if shape(m["cls"]) == "common" else (2, 2)
                out.append(
                    Sign("time", {"beats": beats[0], "beat_type": beats[1]}, [m["id"]], m["box"][0])
                )
        # digits stacked in two rows on the staff: beats over beat type
        mid = [geo.raw_position(self.staff, *centre(m)) for m in digits]
        groups: list[list] = []
        for m in sorted(digits, key=lambda m: m["box"][0]):
            if groups and m["box"][0] <= max(g["box"][2] for g in groups[-1]) + 0.5 * s:
                groups[-1].append(m)
            else:
                groups.append([m])
        for g in groups:
            pos = {m["id"]: p for m, p in zip(digits, mid, strict=True)}
            top = sorted((m for m in g if pos[m["id"]] > 0), key=lambda m: m["box"][0])
            bottom = sorted((m for m in g if pos[m["id"]] <= 0), key=lambda m: m["box"][0])
            if not top or not bottom:
                self.doubts.append(
                    (
                        "unknown",
                        [m["id"] for m in g],
                        "Only one row of the time signature is visible. Check the meter.",
                    )
                )
                for m in g:
                    self.loose.append(
                        (m, "Check whether this digit belongs to the time signature.")
                    )
                continue
            beats = int("".join(shape(m["cls"]) for m in top))
            beat_type = int("".join(shape(m["cls"]) for m in bottom))
            if beats < 1 or beat_type < 1:
                self.doubts.append(
                    (
                        "unknown",
                        [m["id"] for m in g],
                        "The time signature appears to contain a zero. Check the meter.",
                    )
                )
                continue
            out.append(
                Sign(
                    "time",
                    {"beats": beats, "beat_type": beat_type},
                    [m["id"] for m in g],
                    g[0]["box"][0],
                )
            )
        return out

    # ---- marks attached to events ----------------------------------------------------------
    def _nearest(self, items, point, ok=lambda it: True):
        """The item whose box is nearest to `point` (by distance to the box)."""
        px, py = point
        best = None
        for it in items:
            if not ok(it):
                continue
            x0, y0, x1, y1 = it.box
            d = max(x0 - px, 0, px - x1) ** 2 + max(y0 - py, 0, py - y1) ** 2
            if best is None or d < best[0]:
                best = (d, it)
        return None if best is None else best[1]

    def _articulations(self, items) -> None:
        s = self.s
        for m in self.marks:
            cls = m["cls"]
            name = ARTICULATIONS.get(cls) or NOTATIONS.get(cls) or AFTER_NOTE.get(cls)
            if name is None:
                continue
            cx, cy = centre(m)
            if cls in AFTER_NOTE:  # after the note: the nearest event to its left
                left = [it for it in items if it.box[2] <= cx and not it.grace]
                it = max(left, key=lambda it: it.box[2], default=None)
                if it is None:
                    self.loose.append(
                        (m, f"Check which note comes before this {name.replace('-', ' ')}.")
                    )
                else:
                    it.articulations.append((name, m))
                continue
            notes_only = cls in ARTICULATIONS
            cands = []
            for it in items:
                if it.grace or (notes_only and it.kind != "note"):
                    continue
                x0, y0, x1, y1 = it.box
                if it.stem is not None:
                    y0, y1 = min(y0, it.stem.top), max(y1, it.stem.bottom)
                if not x0 - ARTIC_X * s <= cx <= x1 + ARTIC_X * s:
                    continue
                dy = max(y0 - cy, 0, cy - y1)
                if dy <= ARTIC_Y * s:
                    hx = (x0 + x1) / 2
                    cands.append((dy + abs(cx - hx) * 0.5, it))
            if not cands:
                self.loose.append(
                    (m, f"Check which note this {name.replace('-', ' ')} belongs to.")
                )
                continue
            it = min(cands, key=lambda t: t[0])[1]
            (it.articulations if cls in ARTICULATIONS else it.notations).append((name, m))

    def _tremolos(self, items, stems) -> None:
        s = self.s
        for m in self.fam("tremolo"):
            n = int(shape(m["cls"]))
            x0, y0, x1, y1 = m["box"]
            hit = [
                it
                for it in items
                if it.stem is not None
                and x0 - 0.2 * s <= it.stem.x <= x1 + 0.2 * s
                and it.stem.top - s <= (y0 + y1) / 2 <= it.stem.bottom + s
            ]
            # A whole note may carry strokes above or below the head. If the reader
            # missed a stem, allow the same local fallback. A mark a few notes away
            # (often on a barline) must never be attached simply for being nearest.
            cx, cy = centre(m)
            it = (
                hit[0]
                if hit
                else self._nearest(
                    items,
                    (cx, cy),
                    lambda it, cx=cx, cy=cy: (
                        it.kind == "note"
                        and it.box[0] - s <= cx <= it.box[2] + s
                        and it.box[1] - 4 * s <= cy <= it.box[3] + 4 * s
                    ),
                )
            )
            if it is None:
                self.loose.append((m, "Check which note carries this tremolo stroke."))
                continue
            it.tremolo = {"type": "single", "strokes": n}
            it.tremolo_marks.append(m)
        strokes = [b for b in self.fam("beam") if b["cls"] == "beam.tremolo"]
        if not strokes:
            return
        notes = [it for it in items if it.kind == "note" and not it.grace]
        groups: dict = {}
        for b in strokes:
            ((p, q),) = b["geometry"]["segments"]
            mid = (p[0] + q[0]) / 2  # between two notes: the nearest on each side
            left = self._nearest([it for it in notes if it.box[2] <= mid], (p[0], p[1]))
            right = self._nearest([it for it in notes if it.box[0] >= mid], (q[0], q[1]))
            if left is None or right is None or left is right:
                self.loose.append((b, "Check which two notes this tremolo beam connects."))
                continue
            groups.setdefault((id(left), id(right)), (left, right, []))[2].append(b)
        for left, right, bs in groups.values():
            for it, kind in ((left, "start"), (right, "stop")):
                it.fingered = True
                it.tremolo = {"type": kind, "strokes": len(bs)}
                it.tremolo_marks += bs

    def _tuplets(self, items) -> list:
        """Tuplet numbers and the items each one governs: the items under its bracket, or
        the beam group it is printed over or under."""
        s = self.s
        digits = sorted(
            (m for m in self.fam("tuplet") if shape(m["cls"]).isdigit()), key=lambda m: m["box"][0]
        )
        brackets = [m for m in self.fam("tuplet") if m["cls"] == "tuplet.bracket"]
        numbers: list[list] = []
        for m in digits:
            last = numbers[-1][-1] if numbers else None
            if (
                last is not None
                and m["box"][0] - last["box"][2] <= 0.3 * s
                and abs(centre(m)[1] - centre(last)[1]) <= 0.3 * s
            ):
                numbers[-1].append(m)
            else:
                numbers.append([m])
        out = []
        for ms in numbers:
            n = int("".join(shape(m["cls"]) for m in ms))
            cx, cy = (
                centre(ms[0])
                if len(ms) == 1
                else (
                    (ms[0]["box"][0] + ms[-1]["box"][2]) / 2,
                    centre(ms[0])[1],
                )
            )
            marks = [m["id"] for m in ms]
            group, beams = [], []
            br = [
                b
                for b in brackets
                if b["box"][0] <= cx <= b["box"][2] and b["box"][1] - s <= cy <= b["box"][3] + s
            ]
            if br:
                b = br[0]
                marks.append(b["id"])
                group = [
                    it
                    for it in items
                    if not it.grace
                    and b["box"][0] - 0.5 * s
                    <= (it.box[0] + it.box[2]) / 2
                    <= b["box"][2] + 0.5 * s
                ]
            else:  # the beam group under the number: every note joined to it by strokes
                seeds = [
                    it
                    for it in items
                    if not it.grace
                    and any(
                        b["box"][0] - 0.5 * s <= cx <= b["box"][2] + 0.5 * s for _, b in it.beams
                    )
                ]
                beamed = _joined(seeds, [it for it in items if not it.grace])
                beams = [b for it in beamed for _, b in it.beams]
                if beams:
                    span = (min(b["box"][0] for b in beams), max(b["box"][2] for b in beams))
                    group = beamed + [
                        it
                        for it in items
                        if it.kind == "rest"
                        and not it.grace
                        and span[0] <= (it.box[0] + it.box[2]) / 2 <= span[1]
                    ]
                    group.sort(key=lambda it: it.x)
            guess = None
            pool = sorted((it for it in items if not it.grace), key=lambda it: it.x)
            if not br and not group and n in TUPLET_NORMAL:  # no bracket or beam drawn
                group = pool
                guess = f"This tuplet has no bracket or beam. Check the group of {n} nearest notes."
            if n not in TUPLET_NORMAL:
                group = []  # no tuplet has this number
            elif (
                not br
                and len(group) > n
                and not (
                    beams
                    and len(group) % n == 0
                    and len({it.base for it in group}) == 1
                    and abs((group[0].box[0] + group[-1].box[2]) / 2 - cx) <= s
                )
            ):  # the n notes the number is centred on; a number centred over a beam of
                # 2n, 3n ... equal notes stands for every group of n under it
                mid = [(it.box[0] + it.box[2]) / 2 for it in group]
                k = min(
                    range(len(group) - n + 1),
                    key=lambda k: abs((mid[k] + mid[k + n - 1]) / 2 - cx),
                )
                guess = guess or (f"Check which {n} notes under this beam belong to the tuplet.")
                group = group[k : k + n]
                if (
                    abs((mid[k] + mid[k + n - 1]) / 2 - cx) <= TUPLET_CENTRE * s
                    and len({(it.base, it.dots) for it in group}) == 1
                ):
                    guess = None  # n equal notes centred under the number: no doubt
            elif not br and 0 < len(group) < n:
                group = self._with_rests(group, pool, n)  # rests beside the beam
                if len(group) < n:
                    guess = f"The tuplet says {n}, but the beamed group looks too short."
            if guess and group:
                self.doubts.append(("ambiguous", marks, guess))
            if not group:
                self.doubts.append(
                    ("unknown", marks, f"Check which notes belong to the tuplet marked {n}.")
                )
                for m in ms:
                    self.loose.append((m, f"Check which notes belong to the tuplet marked {n}."))
                continue
            group.sort(key=lambda it: it.x)
            if group and all(it.tuplet == (n, TUPLET_NORMAL[n][0]) for it in group):
                for it in group:  # printed again over notes it already governs (6 as 3 + 3)
                    it.other_marks += ms
                continue
            if any(it.tuplet is not None for it in group):  # a second number over the same notes
                self.doubts.append(
                    (
                        "ambiguous",
                        marks,
                        "Two tuplet numbers cover these notes. Check the grouping.",
                    )
                )
                for m in ms:
                    self.loose.append(
                        (m, "Two tuplet numbers cover these notes. Check the grouping.")
                    )
                continue
            for it in group:
                it.tuplet = (n, TUPLET_NORMAL[n][0])
                it.other_marks += ms + br[:1]
            out.append((n, marks, group))
        return out


def _joined(seeds: list, items: list) -> list:
    """`seeds` and every item joined to them through shared beam strokes, left to right."""
    group = list(seeds)
    strokes = {b["id"] for it in group for _, b in it.beams}
    grown = True
    while grown:
        grown = False
        for it in items:
            if it not in group and strokes & {b["id"] for _, b in it.beams}:
                group.append(it)
                strokes |= {b["id"] for _, b in it.beams}
                grown = True
    return sorted(group, key=lambda it: it.x)


def type_name(base: Fraction | None) -> str | None:
    return TYPE_NAME.get(base) if base is not None else None
