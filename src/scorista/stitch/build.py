"""From the events of every cell of a document to the score model (score.json).

`build_score(pages)` takes the pages of one document in reading order, each as
(layout, events, text, symbols): the four stage files the stitcher may read besides page.json
(docs/formats.md, section 3). It carries clef, key and time along each staff, gives every
staff row of every system its part, numbers the bars, turns staff positions into written
pitches, joins ties, slurs, hairpins and octave lines across cells, systems and pages,
reads repeats and volta brackets, places dynamics and tempo text, and writes beam values.

What it needs from events.json beyond version 1 (docs/formats.md, section 10): every event
and note points at the marks it was read from (`marks`): a note at its notehead and its
printed accidental, an event at its rest, stem, flags, dots, articulations and the beam
strokes over it. A note without a notehead mark keeps the pitch the events give (a hidden
note); one with neither raises.

Anything the stitcher cannot decide is either raised (`StitchError`: input it does not
handle) or kept as a flag in score.json `flags` (a choice it made without certainty).
"""

from __future__ import annotations

import copy
import itertools
import re
from dataclasses import dataclass, field
from fractions import Fraction

from ..formats import LayoutIndex
from ..formats.schema import family
from . import marks as mk
from .pitch import (
    MUSICXML_ACCIDENTAL,
    Bar,
    StitchError,
    accidental_alter,
    diatonic,
    step_octave,
)

PRODUCER = {"kind": "rule", "name": "scorista.stitch", "version": "1"}
DIRECTION_ROLES = {"dynamic": "dynamic", "tempo": "tempo", "direction": "words"}
FAMILY_NAMES = {  # instrument name tokens (lower case, without dots) -> instrument
    "violin": "violin", "violino": "violin", "vl": "violin", "vln": "violin", "vn": "violin",
    "viol": "violin", "v": "violin", "viola": "viola", "va": "viola", "vla": "viola",
    "alto": "viola", "violoncello": "cello", "cello": "cello", "vc": "cello", "vlc": "cello",
    "contrabass": "bass", "bass": "bass", "cb": "bass", "kb": "bass",
}  # fmt: skip
ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
# instruments whose written pitch is not their sound; the score model has no transposition
TRANSPOSING = re.compile(
    r"clarinet|clarinetto|klarinette|horn|corno|trumpet|tromba|cornet|sax|piccolo|"
    r"anglais|english|contrabass|double bass|kontrabass|basso|guitar|celesta|glockenspiel",
    re.IGNORECASE,
)


@dataclass
class Ev:
    """One event of the document with what the stitcher learns about it."""

    id: str  # page number and the event's id in its events.json
    e: dict  # the score.json event being built
    part: str
    bar: int
    onset: Fraction
    duration: Fraction
    grace: bool
    page: int
    staff: str
    cell: str
    x: float | None  # left edge of its noteheads or rest
    stem_x: float | None
    box: list | None  # extent of its noteheads and stem
    marks: list
    beams: list = field(default_factory=list)  # as the events give them (pages without symbols)
    notes: list = field(default_factory=list)

    @property
    def end(self) -> Fraction:
        return self.onset + (0 if self.grace else self.duration)


@dataclass
class Nt:
    src: str  # the note's id in its events.json
    tie_hint: bool  # the events mark a tie starting here
    ev: Ev
    head: dict | None
    position: int | None  # staff position of the notehead; None for a pitch the events give
    d: int  # diatonic number of the written pitch
    printed: int | None  # alteration of a printed accidental
    alter: int = 0
    id: str = ""  # the note's id in score.json
    tie_to: Nt | str | None = None  # a note, "unresolved", or None
    tied_from: Nt | None = None


@dataclass
class Page:
    k: int
    layout: dict
    events: dict
    text: dict | None
    symbols: dict | None = None
    idx: LayoutIndex = field(init=False)

    def __post_init__(self):
        self.idx = LayoutIndex(self.layout)
        self.staves = mk.by_staff(self.layout, self.symbols or {"marks": []})
        self.marks = {m["id"]: m for m in (self.symbols or {"marks": []})["marks"]}
        cells = self.events["cells"]
        self.cell_events = {c["cell"]: c["events"] for c in cells}
        self.cell_signs = {c["cell"]: c.get("signs") or [] for c in cells}
        self.cell_spans = {c["cell"]: c.get("spans") or [] for c in cells}
        self.linked = {
            mid
            for c in cells
            for e in c["events"]
            for mid in [*e.get("marks", []), *(m for n in e["notes"] for m in _note_marks(n))]
        }
        unknown = self.linked - set(self.marks)
        if self.symbols is not None and unknown:
            raise StitchError(f"page {self.k + 1}: events point at unknown marks {sorted(unknown)}")
        blocks = self.text["blocks"] if self.text is not None else []
        roles = {b["block"]: (b["string"], b["role"]) for b in blocks}
        self.blocks = [(t, *roles[t["id"]]) for t in self.layout["text_blocks"] if t["id"] in roles]


def build_score(pages, score_id: str = "document") -> dict:
    """score.json of a document from its pages, each (layout, events, text) or (layout,
    events, text, symbols); text may be None."""
    pages = [Page(k, *p) for k, p in enumerate(pages)]
    if len({p.symbols is None for p in pages}) > 1:
        raise StitchError("some pages come with their symbols and some without")
    return _Builder(pages, score_id).run()


class _Builder:
    def __init__(self, pages: list, score_id: str):
        self.pages, self.score_id = pages, score_id
        self.systems = [(p, s) for p in pages for s in p.layout["systems"]]
        self.flags: list = []
        self.parts: list = []  # {id, name}
        self.staff_part: dict = {}  # (page k, staff id) -> part id
        self.clef: dict = {}  # part id -> clef in force at the end of what was read
        self.cell_bar: dict = {}  # (page k, cell id) -> (bar index, count)
        self.numbers: dict = {}  # bar index -> number
        self.measures: dict = {}  # (part, bar) -> {"signs", "events", "multirest"}
        self.bar_time: dict = {}  # bar index -> time value printed in it
        self.events: list = []  # Ev, in reading order
        self.cell_evs: dict = {}  # (page k, cell id) -> [Ev]
        self.spans: list = []
        self.endings: list = []
        self.directions: dict = {}  # (part, bar) -> [direction]
        self.bars: dict = {}  # bar index -> {"repeat_start", "right"}
        self.staff_heads: dict = {}  # (page k, staff id) -> [Nt with a notehead]
        self.given: dict = {}  # page k -> notes whose pitch the events give
        self.notes: dict = {}  # (page k, note id in events.json) -> Nt

    def flag(self, kind: str, detail: str, part: str | None = None, bar: int | None = None):
        self.flags.append({"kind": kind, "part": part, "bar": bar, "detail": detail})

    def run(self) -> dict:
        self._number_bars()
        for page, system in self.systems:
            self._read_system(page, system)
        self._fill_and_change()
        if self.pages and self.pages[0].symbols is None:
            self._event_spans()
            self.flag(
                "no symbols",
                "without the pages' symbols, hairpins, octave lines and "
                "volta brackets are not read and directions are placed by x alone",
            )
        else:
            self._curves()
        self._ties_from_events()
        self._alterations()
        self._lines()
        self._directions()
        self._barlines()
        for p in self.parts:
            if p["name"] and TRANSPOSING.search(p["name"]):
                self.flag(
                    "transposition",
                    f"{p['name']!r} may be a transposing instrument; "
                    "its pitches are written pitches",
                    p["id"],
                )
        for k, n in self.given.items():
            self.flag(
                "pitch from events",
                f"page {k + 1}: {n} notes have no notehead mark; "
                "their pitch is taken from the events",
            )
        return self._output()

    # ---- bars ---------------------------------------------------------------------------------
    def _number_bars(self) -> None:
        cells = [(p, c) for p in self.pages for c in p.layout["cells"]]
        if cells and all(c["bar"]["index"] is not None for _, c in cells):
            first = min(c["bar"]["index"] for _, c in cells)
            for p, c in cells:
                index = c["bar"]["index"] - first
                self.cell_bar[(p.k, c["id"])] = (index, c["bar"]["count"])
                for i in range(c["bar"]["count"]):
                    number = c["bar"]["number"]
                    if i and number is not None and number.isdigit():
                        number = str(int(number) + i)
                    self.numbers.setdefault(index + i, number)
            if sorted(self.numbers) != list(range(len(self.numbers))):
                raise StitchError("the pages do not hold a continuous run of bars")
            return
        nxt, anchors = 0, {}
        for p, system in self.systems:
            ends = set()
            for st in system["staves"]:
                index = nxt
                sm = p.staves[st["id"]]
                for cid in p.idx.staff_cells.get(st["id"], []):
                    count = p.idx.cells[cid]["bar"]["count"]
                    printed = mk.multirest_count(sm, [m for m in sm.marks if m["cell"] == cid])
                    whole = [e.get("whole_bars") or 1 for e in p.cell_events.get(cid, [])]
                    printed = printed or (max(whole) if max(whole, default=1) > 1 else None)
                    if printed is not None and count not in (1, printed):
                        self.flag(
                            "multi-bar rest", f"cell {cid}: layout {count}, printed {printed}"
                        )
                    count = printed or count
                    self.cell_bar[(p.k, cid)] = (index, count)
                    index += count
                ends.add(index)
                cells = p.idx.staff_cells.get(st["id"], [])
                if cells and p.idx.cells[cells[-1]]["right"] is None:
                    self.flag(
                        "bar across systems",
                        f"page {p.k + 1} staff {st['id']}: the last "
                        "bar has no right barline; it is not joined with the next system",
                    )
            if len(ends) > 1:
                self.flag(
                    "bar count",
                    f"page {p.k + 1} system {system['id']}: staves end at bars {sorted(ends)}",
                    bar=nxt,
                )
            for t, string, role in p.blocks:
                if role == "bar_number" and t["owner"] == system["id"] and string.isdigit():
                    anchors.setdefault(nxt, int(string))
            nxt = max(ends, default=nxt)
        if not anchors:
            self.flag("bar numbers", "no printed bar number; bars counted from 1")
            anchors = {0: 1}
        first = min(anchors)
        for i in range(nxt):
            at = max((a for a in anchors if a <= i), default=first)
            self.numbers[i] = str(anchors[at] + i - at)

    # ---- one system ---------------------------------------------------------------------------
    def _read_system(self, page: Page, system: dict) -> None:
        starts = {}
        for st in system["staves"]:
            cells = page.idx.staff_cells.get(st["id"], [])
            if not cells:
                raise StitchError(f"page {page.k + 1} staff {st['id']} has no cells")
            first = [s for s in self._signs(page, st, cells[0], []) if s[2] == "clef"]
            starts[st["id"]] = first[0][3] if first else None
        self._map_parts(page, system, starts)
        for st in system["staves"]:
            for j, cid in enumerate(page.idx.staff_cells[st["id"]]):
                self._read_cell(page, st, cid, j == 0)

    def _signs(self, page: Page, staff: dict, cid: str, evs: list) -> list:
        """(onset, x, kind, value) of the clefs, keys and time signatures of a cell: read from
        the marks, each at the onset of the first event right of it, or as the events give
        them (x None) on a page without symbols."""
        if page.symbols is None:
            return [
                (Fraction(s["onset"]), None, s["kind"], s["value"])
                for s in page.cell_signs.get(cid, [])
            ]
        end = _end_of(evs)
        out = []
        for x, kind, value in mk.signs(
            page.staves[staff["id"]], self._cell_marks(page, staff, cid), page.linked
        ):
            after = [ev.onset for ev in evs if ev.x is not None and ev.x > x]
            out.append((min(after, default=end), x, kind, value))
        return out

    def _cell_marks(self, page: Page, staff: dict, cid: str) -> list:
        """The cell's marks, and those of the stretch before it that belongs to no cell: the
        staff's leading region, or the clef, key or time signature printed between a barline
        and a repeat sign that opens the cell."""
        sm = page.staves[staff["id"]]
        cells = page.idx.staff_cells[staff["id"]]
        k = cells.index(cid)
        x0 = page.idx.cell_x_range(cid)[0]
        before = page.idx.cell_x_range(cells[k - 1])[1] if k else -float("inf")
        return [
            m
            for m in sm.marks
            if m["cell"] == cid or (m["cell"] is None and before <= mk.centre(m)[0] < x0)
        ]

    def _read_cell(self, page: Page, staff: dict, cid: str, system_start: bool) -> None:
        part = self.staff_part[(page.k, staff["id"])]
        bar, count = self.cell_bar[(page.k, cid)]
        evs = [self._event(page, staff, cid, e, part, bar) for e in page.cell_events.get(cid, [])]
        if not evs:
            self.flag(
                "empty cell",
                f"page {page.k + 1} cell {cid} has no events; written as a whole-bar rest",
                part,
                bar,
            )
            evs = [self._rest(part, bar, None, page.k, staff["id"], cid)]
        signs = self._signs(page, staff, cid, evs)
        if system_start:
            if not any(s[2] == "clef" and s[0] == 0 for s in signs):
                self.flag(
                    "clef",
                    f"page {page.k + 1} staff {staff['id']}: no clef at the system start",
                    part,
                    bar,
                )
            if not any(s[2] == "key" and s[0] == 0 for s in signs):
                signs.insert(0, (Fraction(0), None, "key", {"fifths": 0}))
        for _, _, kind, value in signs:
            if kind == "time":
                if self.bar_time.setdefault(bar, value) != value:
                    self.flag("time", f"bar {bar}: {value} and {self.bar_time[bar]}", part, bar)
        clefs = [(o, x, v) for o, x, kind, v in signs if kind == "clef"]
        for ev in evs:
            for nt in ev.notes:
                if nt.position is None:
                    continue
                if nt.head is not None and all(x is not None for _, x, _ in clefs):
                    cx = [v for _, x, v in clefs if x < nt.head["box"][0]]
                else:
                    cx = [v for o, _, v in clefs if o <= ev.onset and o < _end_of(evs)]
                clef = cx[-1] if cx else self.clef.get(part)
                if clef is None:
                    raise StitchError(f"page {page.k + 1} cell {cid}: a note before any clef")
                nt.d = diatonic(clef, nt.position)
        if clefs:
            self.clef[part] = clefs[-1][2]
        self.cell_evs[(page.k, cid)] = evs
        measure_signs = [(onset, kind, value) for onset, _, kind, value in signs]
        if count == 1:
            self._add_measure(part, bar, measure_signs, evs, None)
            return
        if any(ev.e["kind"] != "rest" for ev in evs) or len(evs) != 1:
            raise StitchError(f"page {page.k + 1} cell {cid}: a multi-bar rest with other events")
        rest = evs[0]
        for i in range(count):
            ev = copy.copy(rest)
            ev.e = {**rest.e, "onset": "0", "duration": str(rest.duration / count)}
            ev.bar, ev.onset, ev.duration = bar + i, Fraction(0), rest.duration / count
            self.events.append(ev)
            self._add_measure(
                part, bar + i, measure_signs if i == 0 else [], [ev], count if i == 0 else None
            )
        self.events.remove(rest)

    def _add_measure(self, part, bar, signs, evs, multirest) -> None:
        if (part, bar) in self.measures:
            raise StitchError(f"part {part} bar {bar} is read twice")
        self.measures[(part, bar)] = {"signs": signs, "events": evs, "multirest": multirest}

    def _event(self, page, staff, cid, e, part, bar) -> Ev:
        out = {k: e[k] for k in ("id", "kind", "onset", "duration", "voice", "grace", "visible")}
        out["notes"], out["articulations"] = [], list(e["articulations"])
        own = [page.marks[m] for m in e.get("marks", []) if m in page.marks]
        heads = [page.marks[m] for n in e["notes"] for m in _note_marks(n) if m in page.marks]
        drawn = [m for m in own + heads if family(m["cls"]) in ("notehead", "rest")]
        stems = [m for m in own if m["cls"] == "stem"]
        ev = Ev(
            id=f"{page.k}:{e['id']}",
            e=out,
            part=part,
            bar=bar,
            onset=Fraction(e["onset"]),
            duration=Fraction(e["duration"]),
            grace=e["grace"],
            page=page.k,
            staff=staff["id"],
            cell=cid,
            x=min((m["box"][0] for m in drawn), default=None),
            stem_x=stems[0]["geometry"]["segments"][0][0][0] if stems else None,
            box=_union([m["box"] for m in drawn + stems]),
            marks=[m["id"] for m in own],
            beams=list(e.get("beams") or []),
        )
        for n in e["notes"]:
            nmarks = [page.marks[m] for m in _note_marks(n) if m in page.marks]
            head = [m for m in nmarks if family(m["cls"]) == "notehead"]
            acc = [m for m in nmarks if family(m["cls"]) == "accidental"]
            if len(head) > 1 or len(acc) > 1:
                raise StitchError(
                    f"page {page.k + 1} note {n['id']}: {len(head)} noteheads, "
                    f"{len(acc)} accidentals"
                )
            position = head[0]["position"] if head else n.get("position")
            if position is not None:
                d = 0
                if acc:
                    printed = accidental_alter(acc[0]["cls"])
                elif n.get("accidental") is not None:
                    if n["accidental"] not in NAME_ALTERS:
                        raise StitchError(f"note {n['id']}: accidental {n['accidental']!r}")
                    printed = NAME_ALTERS[n["accidental"]]
                else:
                    printed = None
            elif n.get("step") is not None:
                d, printed = n["octave"] * 7 + "CDEFGAB".index(n["step"]), n["alter"]
                self.given[page.k] = self.given.get(page.k, 0) + 1
            else:
                raise StitchError(f"page {page.k + 1} note {n['id']} has no notehead and no pitch")
            nt = Nt(
                n["id"],
                bool(n.get("tie", False)),
                ev,
                head[0] if head else None,
                position,
                d,
                printed,
            )
            self.notes[(page.k, n["id"])] = nt
            ev.notes.append(nt)
            if head:
                self.staff_heads.setdefault((page.k, staff["id"]), []).append(nt)
        self.events.append(ev)
        return ev

    # ---- parts --------------------------------------------------------------------------------
    def _map_parts(self, page: Page, system: dict, start_clefs: dict) -> None:
        staves = system["staves"]
        names = {
            t["owner"]: string
            for t, string, role in page.blocks
            if role == "instrument_name" and t["owner"] in start_clefs
        }
        known = [st["part"] for st in staves]
        if not self.parts:
            ids = known if all(known) else [f"P{i + 1}" for i in range(len(staves))]
            self.parts = [
                {"id": i, "name": names.get(st["id"])} for i, st in zip(ids, staves, strict=True)
            ]
        ids = [p["id"] for p in self.parts]
        if all(known):
            for st in staves:
                if st["part"] not in ids:  # a part first shown after the first system
                    self.parts.append({"id": st["part"], "name": names.get(st["id"])})
                    ids.append(st["part"])
                self.staff_part[(page.k, st["id"])] = st["part"]
            if [ids.index(p) for p in known] != sorted(ids.index(p) for p in known):
                self.flag("parts", f"page {page.k + 1} system {system['id']}: parts out of order")
            return
        if len(staves) > len(ids):
            raise StitchError(
                f"page {page.k + 1} system {system['id']} has {len(staves)} staves, "
                f"more than the {len(ids)} parts of the first system"
            )
        scored = []
        for choice in itertools.combinations(range(len(ids)), len(staves)):
            score = 0
            for st, i in zip(staves, choice, strict=True):
                if st["part"] is not None:
                    score += 10 if st["part"] == ids[i] else -10
                a, b = _name_key(names.get(st["id"])), _name_key(self.parts[i]["name"])
                if a and b:
                    score += 2 if a == b else -2
                clef, have = start_clefs[st["id"]], self.clef.get(ids[i])
                if clef and have:
                    score += 1 if clef == have else -1
            scored.append((-score, choice))
        scored.sort()
        best = [c for s, c in scored if s == scored[0][0]]
        if len(best) > 1:
            self.flag(
                "parts",
                f"page {page.k + 1} system {system['id']}: rows could be parts "
                + " or ".join(str([ids[i] for i in c]) for c in best)
                + f"; took {[ids[i] for i in best[0]]}",
            )
        for st, i in zip(staves, best[0], strict=True):
            self.staff_part[(page.k, st["id"])] = ids[i]

    # ---- state changes and hidden staves ------------------------------------------------------
    def _fill_and_change(self) -> None:
        n_bars = len(self.numbers)
        if not self.bar_time:  # pages from the middle of a score
            self.flag("time", "no time signature on these pages; 4/4 assumed")
            self.bar_time[0] = {"beats": 4, "beat_type": 4}
        time, times = None, {}
        for b in range(n_bars):
            time = self.bar_time.get(b, time)
            times[b] = time
        first_time = self.bar_time[min(self.bar_time)]
        for p in self.parts:
            pid = p["id"]
            mine = [self.measures[(pid, b)] for b in range(n_bars) if (pid, b) in self.measures]
            firsts = {}
            for m in mine:
                for _, kind, value in m["signs"]:
                    firsts.setdefault(kind, value)
            if "clef" not in firsts:
                raise StitchError(f"part {pid} has no clef")
            state = {"clef": firsts["clef"], "key": firsts.get("key", {"fifths": 0})}
            current_time = None
            for b in range(n_bars):
                if (pid, b) not in self.measures:
                    self._fill(pid, b, times[b] or first_time)
                m = self.measures[(pid, b)]
                changes = []
                if b == 0:
                    changes += [
                        (Fraction(0), "clef", state["clef"]),
                        (Fraction(0), "key", state["key"]),
                    ]
                t = times[b] or first_time
                if t != current_time:
                    changes.append((Fraction(0), "time", t))
                    current_time = t
                for onset, kind, value in m["signs"]:
                    if kind != "time" and value != state[kind]:
                        state[kind] = value
                        changes.append((onset, kind, value))
                changes.sort(key=lambda c: (c[0], ("clef", "key", "time").index(c[1])))
                m["changes"] = changes

    def _fill(self, part: str, bar: int, time: dict) -> None:
        """A bar of a part its system does not show: a whole-bar rest."""
        ev = self._rest(part, bar, time)
        self.measures[(part, bar)] = {"signs": [], "events": [ev], "multirest": None}

    def _rest(self, part, bar, time, page=-1, staff="", cell="") -> Ev:
        """A rest as long as the bar: its longest part, else its time signature (or the one in
        force, `time`), else 3/4 flagged."""
        ends = [ev.end for (p, b), m in self.measures.items() if b == bar for ev in m["events"]]
        time = self.bar_time.get(bar, time)
        if not ends and time is None:
            self.flag("empty cell", "a bar of unknown length taken as 3/4", part, bar)
        default = Fraction(time["beats"], time["beat_type"]) if time else Fraction(3, 4)
        length = max(ends, default=default)
        e = {
            "id": f"rest-{part}-{bar}",
            "kind": "rest",
            "onset": "0",
            "duration": str(length),
            "voice": 1,
            "grace": False,
            "visible": True,
            "notes": [],
            "articulations": [],
        }
        ev = Ev(
            e["id"],
            e,
            part,
            bar,
            Fraction(0),
            length,
            False,
            page,
            staff,
            cell,
            None,
            None,
            None,
            [],
        )
        self.events.append(ev)
        return ev

    # ---- ties and slurs -----------------------------------------------------------------------
    def _curves(self) -> None:
        # part -> [(start note or None, start point, last fragment so far, its staff marks)]
        pending: dict = {}
        for page, system in self.systems:
            here = {}
            for st in system["staves"]:
                part = self.staff_part[(page.k, st["id"])]
                sm = page.staves[st["id"]]
                curves = [m for m in sm.marks if family(m["cls"]) == "curve"]
                lefts = [m for m in curves if "left" in m["open"]]
                waiting = pending.pop(part, [])
                for (a, p0, last, _), c in self._pair_open(waiting, lefts, page, sm):
                    if c is None:
                        self._unresolved(a, f"curve {last['id']}", part)
                    elif "right" in c["open"]:
                        here.setdefault(part, []).append((a, p0, c, sm))
                    else:
                        b = self._attach(page, sm, c, "right")
                        self._join(a, b, part, p0, c["geometry"]["points"][3], sm.space)
                for c in curves:
                    if "left" in c["open"]:
                        continue
                    a = self._attach(page, sm, c, "left")
                    p0, p3 = c["geometry"]["points"][0], c["geometry"]["points"][3]
                    if "right" in c["open"]:
                        here.setdefault(part, []).append((a, p0, c, sm))
                        continue
                    a, b = self._prefer_tie(page, sm, c, *self._ends(page, sm, c))
                    self._join(a, b, part, p0, p3, sm.space)
            for part, waiting in pending.items():  # parts this system does not show
                here.setdefault(part, waiting)
            pending = here
        for part, waiting in pending.items():
            for a, _, last, _ in waiting:
                self._unresolved(a, f"curve {last['id']}", part)

    def _event_spans(self) -> None:
        """Ties and slurs as the events give them (cell `spans`) on pages without symbols. A
        curve that leaves a system joins the first left-open curve of the next system that
        shows its part, a tie first with a tie to a note of the same written step."""
        pending: dict = {}  # part -> [(start note or None, kind)]
        for page, system in self.systems:
            here: dict = {}
            for st in system["staves"]:
                part = self.staff_part[(page.k, st["id"])]
                spans = [
                    sp for cid in page.idx.staff_cells[st["id"]] for sp in page.cell_spans[cid]
                ]
                note = {
                    sp["mark"]: [
                        self.notes.get((page.k, sp[k])) if sp[k] else None for k in ("start", "end")
                    ]
                    for sp in spans
                }
                waiting = pending.pop(part, [])
                for sp in [sp for sp in spans if "left" in sp["open"]]:
                    b = note[sp["mark"]][1]
                    pick = min(
                        range(len(waiting)),
                        key=lambda i: (
                            waiting[i][1] != sp["kind"],
                            not (b and waiting[i][0] and b.d == waiting[i][0].d),
                            i,
                        ),
                        default=None,
                    )
                    if pick is None:
                        self.flag(
                            "curve",
                            f"page {page.k + 1}: curve {sp['mark']} continues "
                            "from no curve of the system before",
                            part,
                        )
                        continue
                    a, kind = waiting.pop(pick)
                    if "right" in sp["open"]:
                        here.setdefault(part, []).append((a, kind))
                    else:
                        self._join_kind(a, b, kind, part)
                for a, _ in waiting:
                    self._unresolved(a, "a curve", part)
                for sp in spans:
                    if "left" in sp["open"]:
                        continue
                    a, b = note[sp["mark"]]
                    if "right" in sp["open"]:
                        here.setdefault(part, []).append((a, sp["kind"]))
                    else:
                        self._join_kind(a, b, sp["kind"], part)
            for part, waiting in pending.items():
                here.setdefault(part, []).extend(waiting)
            pending = here
        for part, waiting in pending.items():
            for a, _ in waiting:
                self._unresolved(a, "a curve", part)

    def _join_kind(self, a: Nt | None, b: Nt | None, kind: str, part: str) -> None:
        """Join two notes by a curve the events call a tie or a slur; a tie between notes of
        different steps, or not one after the other, is kept as a slur and flagged."""
        if a is None or b is None or a.ev is b.ev:
            self.flag(
                "curve",
                "a curve with an end at no note",
                part,
                (a or b).ev.bar if (a or b) else None,
            )
            return
        if kind == "tie":
            if a.d == b.d and self._consecutive(a, b) and not (a.tie_to or b.tied_from):
                a.tie_to, b.tied_from = b, a
                return
            self.flag(
                "tie",
                f"a tie from note {a.src} does not join two notes of one step "
                "one after the other; kept as a slur",
                part,
                a.ev.bar,
            )
        self.spans.append({"kind": "slur", "part": part, "start": a, "end": b})

    def _pair_open(self, waiting: list, lefts: list, page: Page, sm) -> list:
        """Pair curves open on the right of the system before with the curves open on the left
        on this staff: a tie candidate (same written step at both ends) first, then by height
        relative to the staff."""

        def rel(csm, m, k):
            p = m["geometry"]["points"][k]
            return (p[1] - csm.y(2, p[0])) / csm.space

        cands = []
        for i, (a, _, c, csm) in enumerate(waiting):
            for j, m in enumerate(lefts):
                b = self._attach(page, sm, m, "right") if "right" not in m["open"] else None
                same = a is not None and b is not None and a.d == b.d
                cands.append((0 if same else 1, abs(rel(csm, c, 3) - rel(sm, m, 0)), i, j))
        cands.sort()
        used_i, used_j, out = set(), set(), []
        for _, _, i, j in cands:
            if i in used_i or j in used_j:
                continue
            used_i.add(i)
            used_j.add(j)
            out.append((waiting[i], lefts[j]))
        for i, w in enumerate(waiting):
            if i not in used_i:
                out.append((w, None))
        for j, m in enumerate(lefts):
            if j not in used_j:
                self.flag(
                    "curve",
                    f"page {page.k + 1} staff {sm.staff['id']}: curve {m['id']} "
                    "continues from no curve of the system before",
                )
        return out

    def _attach(self, page: Page, sm, c: dict, side: str) -> Nt | None:
        return next(iter(self._near(page, sm, c, side)), None)

    def _ends(self, page: Page, sm, c: dict) -> tuple:
        """The notes at both ends of a curve that lies on one system: the nearest pair of two
        different events, the left one not later than the right one."""
        lefts, rights = self._near(page, sm, c, "left"), self._near(page, sm, c, "right")
        pairs = [
            (i + j, x, y)
            for i, x in enumerate(lefts[:3])
            for j, y in enumerate(rights[:3])
            if x.ev is not y.ev and (x.ev.bar, x.ev.onset) <= (y.ev.bar, y.ev.onset)
        ]
        if not pairs:
            return (lefts or [None])[0], (rights or [None])[0]
        _, a, b = min(pairs, key=lambda t: t[0])
        return a, b

    def _near(self, page: Page, sm, c: dict, side: str) -> list:
        """Notes at the left or right end of a curve, nearest first: the end lies beside or
        over the extent of the note's event (noteheads and stem: a slur may end at the tip of
        the stem); events as near as each other within half a staff space are ordered by the
        height of the notehead (in a chord, or against another voice's note in the column)."""
        p = c["geometry"]["points"][0 if side == "left" else 3]
        s = sm.space
        out = []
        for nt in self.staff_heads.get((page.k, sm.staff["id"]), []):
            x0, y0, x1, y1 = nt.ev.box
            dx = max(x0 - p[0], p[0] - x1, 0)
            dy = max(y0 - p[1], p[1] - y1, 0)
            if dx < 1.5 * s and dy < 4 * s:
                head_dy = abs((nt.head["box"][1] + nt.head["box"][3]) / 2 - p[1])
                out.append((int((dx + dy) / (s / 2)), head_dy, nt))
        out.sort(key=lambda t: t[:2])
        return [t[2] for t in out]

    def _prefer_tie(self, page, sm, c, a, b):
        """Between two chords, the pair of their noteheads that a tie joins, if there is one."""
        if a is None or b is None or a.d == b.d:
            return a, b
        lefts = [x for x in self._near(page, sm, c, "left") if x.ev is a.ev]
        rights = [y for y in self._near(page, sm, c, "right") if y.ev is b.ev]
        p0, p3 = c["geometry"]["points"][0], c["geometry"]["points"][3]
        for x, y in itertools.product(lefts, rights):
            if self._is_tie(x, y, p0, p3, sm.space):
                return x, y
        return a, b

    def _is_tie(self, a: Nt, b: Nt, p0, p3, space: float) -> bool:
        """A curve is a tie when it joins two consecutive notes (not grace notes) of the same
        written step and hugs both noteheads: each end lies within a staff space of its
        notehead's facing side, and beside the notehead (right of the first, left of the
        second) or level with it. A slur over the same two notes attaches above or below
        them. On seven rendered training scores (663 ties and 581 slurs between two notes of the
        same step) no slur passed the test and 8 ties failed it."""
        if a.d != b.d or a.ev.grace or b.ev.grace or a.tie_to or b.tied_from:
            return False
        if not self._consecutive(a, b):
            return False
        for nt, p, side in ((a, p0, "left"), (b, p3, "right")):
            x0, y0, x1, y1 = nt.head["box"]
            out = (p[0] - x1 if side == "left" else x0 - p[0]) / space  # > 0: beside the head
            if not -1 < out < 1.5:
                return False
            if not (out > -0.1 or abs(p[1] - (y0 + y1) / 2) < 0.9 * space):
                return False
        return True

    def _consecutive(self, a: Nt, b: Nt) -> bool:
        ea, eb = a.ev, b.ev
        if ea.part != eb.part:
            return False
        if ea.bar == eb.bar:
            return ea.end == eb.onset
        if eb.bar != ea.bar + 1 or eb.onset != 0:
            return False
        return ea.end >= max(ev.end for ev in self.measures[(ea.part, ea.bar)]["events"])

    def _join(self, a: Nt | None, b: Nt | None, part: str, p0, p3, space: float) -> None:
        if a is None or b is None or a.ev is b.ev:
            self.flag(
                "curve",
                "a curve with an end at no notehead, or both ends at one",
                part,
                (a or b).ev.bar if (a or b) else None,
            )
            return
        if self._is_tie(a, b, p0, p3, space):
            a.tie_to, b.tied_from = b, a
            return
        self.spans.append({"kind": "slur", "part": part, "start": a, "end": b})

    def _unresolved(self, a: Nt | None, what: str, part: str) -> None:
        self.flag(
            "curve",
            f"{what} continues past the last system that shows its part",
            part,
            a.ev.bar if a else None,
        )
        if a is not None:
            self.spans.append({"kind": "slur", "part": part, "start": a, "end": None})

    def _ties_from_events(self) -> None:
        """A tie the events mark (`tie`) that no curve resolved: the next note of the same
        written step in the same voice, else unresolved."""
        by_part: dict = {}
        for ev in self.events:
            by_part.setdefault(ev.part, []).append(ev)
        for evs in by_part.values():
            evs.sort(key=lambda ev: (ev.bar, ev.onset))
            for i, ev in enumerate(evs):
                for nt in ev.notes:
                    if not nt.tie_hint or nt.tie_to is not None:
                        continue
                    nxt = next(
                        (
                            x
                            for later in evs[i + 1 :]
                            if later.e["voice"] == ev.e["voice"] and later.onset >= ev.end
                            for x in later.notes
                            if x.d == nt.d and x.tied_from is None
                        ),
                        None,
                    )
                    if nxt is not None and self._consecutive(nt, nxt):
                        nt.tie_to, nxt.tied_from = nxt, nt
                    else:
                        nt.tie_to = "unresolved"
                        self.flag("tie", f"note {ev.id} is tied to nothing found", ev.part, ev.bar)

    # ---- alterations --------------------------------------------------------------------------
    def _alterations(self) -> None:
        for p in self.parts:
            fifths = 0
            for b in range(len(self.numbers)):
                m = self.measures[(p["id"], b)]
                keys = [(c[0], c[2]["fifths"]) for c in m["changes"] if c[1] == "key"]
                fifths = next((f for o, f in keys if o == 0), fifths)
                acc = Bar(fifths)
                # grace notes come before the note they precede; the accidentals printed at
                # one onset hold for every voice there
                times = sorted({(ev.onset, not ev.grace) for ev in m["events"]})
                for onset, main in times:
                    for o, f in keys:
                        if 0 < o <= onset and acc.fifths != f:
                            acc.fifths, acc.memory = f, {}
                    notes = [
                        nt
                        for ev in m["events"]
                        if (ev.onset, not ev.grace) == (onset, main)
                        for nt in ev.notes
                    ]
                    for nt in sorted(notes, key=lambda nt: (nt.printed is None, nt.d)):
                        tied = nt.tied_from
                        if nt.position is None:
                            nt.alter = nt.printed
                        else:
                            nt.alter = acc.alter(nt.d, nt.printed, tied and tied.alter)
                fifths = acc.fifths

    # ---- hairpins, octave lines, endings ------------------------------------------------------
    def _lines(self) -> None:
        open_: dict = {}  # (part, kind) -> span waiting for its continuation
        for page, system in self.systems:
            done_endings = False
            for st in system["staves"]:
                part = self.staff_part[(page.k, st["id"])]
                sm = page.staves[st["id"]]
                for line in mk.hairpins(sm) + mk.octave_lines(sm):
                    start = self._at(page, st, line.x0, True)
                    # a hairpin stops at the note its end reaches, an octave line after the
                    # last note under it
                    end = self._at(page, st, line.x1, line.kind in ("cresc", "dim"))
                    key = (part, line.kind)
                    if line.open_left and key in open_:
                        span = open_.pop(key)
                    else:
                        if line.open_left:
                            self.flag(
                                "line",
                                f"{line.kind} on page {page.k + 1} continues from nothing",
                                part,
                                start[0],
                            )
                        span = {"kind": line.kind, "part": part, "start": start, "end": None}
                        self.spans.append(span)
                    span["end"] = end
                    if line.open_right and line.x1 < st["lines"][0][-1][0] - sm.space:
                        self.flag(
                            "line",
                            f"{line.kind} on page {page.k + 1} is marked as continuing on the "
                            "next system but ends before the end of the staff; taken as ended",
                            part,
                            end[0],
                        )
                    elif line.open_right:
                        open_[key] = span
                if not done_endings:
                    blocks = [(t["box"], s) for t, s, role in page.blocks if role == "other"]
                    for line in mk.endings(sm, blocks):
                        done_endings = True
                        self._ending(page, st, line)
        for (part, kind), span in open_.items():
            self.flag("line", f"{kind} continues past the last system", part, span["end"][0])

    def _at(self, page: Page, staff: dict, x: float, after: bool) -> tuple:
        """(bar, onset) of a point of a line over a staff: the onset of the first event at or
        right of x (else the end of the cell), or with `after` false the end of the last event
        at or left of x (else the start of the cell)."""
        cid = page.idx.cell_at(staff["id"], x)
        cells = page.idx.staff_cells[staff["id"]]
        if cid is None:
            cid = cells[0] if x < page.idx.cell_x_range(cells[0])[0] else cells[-1]
        evs = [ev for ev in self.cell_evs[(page.k, cid)] if ev.x is not None]
        tol = page.staves[staff["id"]].space
        if after:
            ev = min((ev for ev in evs if ev.x >= x - tol), key=_place, default=None)
            if ev is not None:
                return ev.bar, ev.onset
            ev = max(self.cell_evs[(page.k, cid)], key=lambda ev: (ev.bar, ev.end))
            return ev.bar, ev.end
        ev = max((ev for ev in evs if ev.x <= x + tol), key=_place, default=None)
        if ev is None:
            return self.cell_bar[(page.k, cid)][0], Fraction(0)
        return ev.bar, ev.end

    def _ending(self, page: Page, staff: dict, line) -> None:
        space = page.staves[staff["id"]].space
        cells = [page.idx.cell_at(staff["id"], x) for x in (line.x0 + space, line.x1 - space)]
        if None in cells:
            self.flag("ending", f"page {page.k + 1}: a volta bracket outside the bars")
            return
        first = self.cell_bar[(page.k, cells[0])][0]
        last = sum(self.cell_bar[(page.k, cells[1])]) - 1
        if line.open_left and self.endings and self.endings[-1]["last"] + 1 == first:
            self.endings[-1]["last"] = last
            return
        text = (line.label or "").strip()
        numbers = [int(n) for n in re.findall(r"\d+", text) if int(n) > 0]
        if not numbers:
            self.flag("ending", f"volta bracket over bar {first} has no number", bar=first)
        self.endings.append({"numbers": numbers, "text": text, "first": first, "last": last})

    # ---- directions ---------------------------------------------------------------------------
    def _directions(self) -> None:
        for page in self.pages:
            for t, string, role in page.blocks:
                if role not in DIRECTION_ROLES:
                    continue
                owner = t["owner"]
                cid = owner if owner in page.idx.cells else None
                if cid is None and owner in page.idx.staves:
                    cid = page.idx.cell_at(owner, (t["box"][0] + t["box"][2]) / 2)
                if cid is None:
                    self.flag("direction", f"page {page.k + 1} {role} {string!r} has no bar")
                    continue
                staff = page.idx.cells[cid]["staff"]
                part = self.staff_part[(page.k, staff)]
                sm = page.staves[staff]
                ref = t["box"][0] + (sm.space / 2 if role == "dynamic" else 0)
                bar, onset = self._onset_at(page, cid, ref)
                cx, cy = (t["box"][0] + t["box"][2]) / 2, (t["box"][1] + t["box"][3]) / 2
                self.directions.setdefault((part, bar), []).append(
                    {
                        "onset": str(onset),
                        "kind": DIRECTION_ROLES[role],
                        "text": string,
                        "placement": "above" if cy < sm.y(2, cx) else "below",
                        "block": t["id"],
                    }
                )

    def _onset_at(self, page: Page, cid: str, x: float) -> tuple:
        """(bar, onset) of the event nearest to x in a cell; without the events' positions
        (no symbols), the onset whose share of the bar is nearest to x's share of the cell."""
        evs = self.cell_evs[(page.k, cid)]
        placed = [ev for ev in evs if ev.x is not None]
        if placed:
            ev = min(placed, key=lambda ev: abs(ev.x - x))
            return ev.bar, ev.onset
        x0, x1 = page.idx.cell_x_range(cid)
        at = _end_of(evs) * Fraction(max(0.0, min(1.0, (x - x0) / (x1 - x0)))).limit_denominator(64)
        ev = min(evs, key=lambda ev: abs(ev.onset - at))
        return ev.bar, ev.onset

    # ---- barlines -----------------------------------------------------------------------------
    def _barlines(self) -> None:
        def put(b, key, value):
            have = self.bars.setdefault(b, {"repeat_start": False, "right": None, "break": None})
            if key == "right" and have["right"] not in (None, value):
                self.flag("barline", f"bar {b}: {have['right']} and {value}", bar=b)
            have[key] = have[key] or value if key == "repeat_start" else value

        for k, (page, system) in enumerate(self.systems):
            first = min(
                self.cell_bar[(page.k, c)][0]
                for st in system["staves"]
                for c in page.idx.staff_cells[st["id"]]
            )
            if k and first < len(self.numbers):
                new_page = system is page.layout["systems"][0]
                put(first, "break", "page" if new_page else "system")
        for page in self.pages:
            for c in page.layout["cells"]:
                first, count = self.cell_bar[(page.k, c["id"])]
                last = first + count - 1
                if c["left"] is not None:
                    if page.idx.barlines[c["left"]]["kind"] in ("repeat_start", "repeat_both"):
                        put(first, "repeat_start", True)
                if c["right"] is not None:
                    kind = page.idx.barlines[c["right"]]["kind"]
                    if kind == "repeat_both":
                        put(last + 1, "repeat_start", True)
                        kind = "repeat_end"
                    put(last, "right", "single" if kind == "repeat_start" else kind)
                for b in range(first, last):
                    put(b, "right", "single")

    # ---- output -------------------------------------------------------------------------------
    def _output(self) -> dict:
        n_bars = len(self.numbers)
        beams = self._beams()
        e_count = n_count = 0
        measures = []
        for b in range(n_bars):
            for p in self.parts:
                m = self.measures[(p["id"], b)]
                evs = sorted(m["events"], key=lambda ev: (ev.onset, ev.e["voice"], not ev.grace))
                for ev in evs:
                    e_count += 1
                    ev.e["id"] = f"e{e_count}"
                    for nt in sorted(ev.notes, key=_pitch_order):
                        n_count += 1
                        nt.id = f"n{n_count}"
        for b in range(n_bars):
            for p in self.parts:
                m = self.measures[(p["id"], b)]
                evs = sorted(m["events"], key=lambda ev: (ev.onset, ev.e["voice"], not ev.grace))
                out = []
                for ev in evs:
                    ev.e["notes"] = [_note(nt) for nt in sorted(ev.notes, key=_pitch_order)]
                    ev.e["beams"] = beams.get(ev.id, [])
                    out.append(ev.e)
                measures.append(
                    {
                        "part": p["id"],
                        "bar": b,
                        "changes": [
                            {"onset": str(o), "kind": k, "value": v} for o, k, v in m["changes"]
                        ],
                        "events": out,
                        "multirest": m["multirest"],
                        "directions": sorted(
                            self.directions.get((p["id"], b), []),
                            key=lambda d: Fraction(d["onset"]),
                        ),
                    }
                )
        spans = []
        for k, s in enumerate(self.spans, 1):
            spans.append(
                {
                    "id": f"s{k}",
                    "kind": s["kind"],
                    "part": s["part"],
                    "start": _span_end(s["start"]),
                    "end": None if s["end"] is None else _span_end(s["end"]),
                }
            )
        bars = []
        for b in range(n_bars):
            extra = self.bars.get(b, {"repeat_start": False, "right": None, "break": None})
            bars.append({"index": b, "number": self.numbers[b], **extra})
        return {
            "format": "scorista-score",
            "version": 1,
            "score": self.score_id,
            "kind": "prediction",
            "producer": PRODUCER,
            "edited_by": [],
            "parts": self.parts,
            "bars": bars,
            "measures": measures,
            "spans": spans,
            "endings": self.endings,
            "flags": self.flags,
        }

    def _beams(self) -> dict:
        """Beam values per event, from the events of each staff on its system (a beam may
        cross a barline)."""
        groups: dict = {}
        out = {}
        for ev in self.events:
            if ev.page >= 0 and self.pages[ev.page].symbols is not None:
                groups.setdefault((ev.page, ev.staff), []).append(ev)
            else:
                out[ev.id] = ev.beams
        for (k, _), evs in groups.items():
            out.update(mk.beam_values(evs, self.pages[k].marks))
        return out


NAME_ALTERS = {v: k for k, v in MUSICXML_ACCIDENTAL.items()}


def _note_marks(n: dict) -> list:
    """The marks a note points at: its notehead (`head`) and any `marks`."""
    return [m for m in [n.get("head"), *n.get("marks", [])] if m is not None]


def _end_of(evs: list) -> Fraction:
    return max((ev.end for ev in evs), default=Fraction(0))


def _pitch_order(nt: Nt) -> tuple:
    """Notes of a chord low to high, a lower step first between enharmonic notes."""
    return nt.d, nt.alter


def _place(ev: Ev) -> tuple:
    return ev.bar, ev.onset


def _union(boxes: list) -> list | None:
    if not boxes:
        return None
    return [
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    ]


def _note(nt: Nt) -> dict:
    step, octave = step_octave(nt.d)
    target = nt.tie_to
    return {
        "id": nt.id,
        "step": step,
        "alter": nt.alter,
        "octave": octave,
        "tie": target is not None,
        "tie_to": target.id if isinstance(target, Nt) else target,
        "accidental": MUSICXML_ACCIDENTAL[nt.printed]
        if nt.printed is not None and nt.position is not None
        else None,
    }


def _span_end(at) -> dict:
    if isinstance(at, Nt):
        return {"bar": at.ev.bar, "onset": str(at.ev.onset), "note": at.id}
    return {"bar": at[0], "onset": str(at[1]), "note": None}


def _name_key(name: str | None) -> tuple | None:
    """(instrument, number) of an instrument name, such as ("violin", 2) for "Vl. II"."""
    if not name:
        return None
    tokens = re.findall(r"[a-z]+|\d+", name.lower())
    if not tokens:
        return None
    instrument = FAMILY_NAMES.get(tokens[0], tokens[0])
    number = next(
        (int(t) if t.isdigit() else ROMAN[t] for t in tokens[1:] if t.isdigit() or t in ROMAN), None
    )
    return instrument, number
