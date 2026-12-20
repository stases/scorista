"""From the events of every cell of a document to the score model (score.json).

`build_score(pages)` takes the pages of one document in reading order, each as
(layout, events, text) or (layout, events, text, symbols); text may be None. It carries
clef, key and time along each staff, gives every staff row of every system its part,
numbers the bars, turns staff positions into written pitches, joins ties and slurs across
cells, systems and pages, reads repeats, places dynamics and tempo text, and writes beam
values; with symbols it also reads hairpins, octave lines and volta brackets, and decides
ties and slurs from the curves' geometry.

What it reads from events.json beyond version 1 is in docs/formats.md, section 11 ("What the
stitcher reads"): per note `head`, `position` and `accidental`; per event `marks`, `beams` and
`whole_bars`; per cell `signs` and `spans`. An event's `tremolo` and the fermata among its
`notations` are kept in score.json under the same keys, on the events that carry them.

Anything the stitcher cannot decide is either raised (`StitchError`: input it does not
handle) or kept as a flag in score.json `flags` (a choice it made without certainty).
"""

from __future__ import annotations

import copy
import itertools
import re
from dataclasses import dataclass, field
from fractions import Fraction

from ..assemble import assemble_page
from ..formats import LayoutIndex
from ..formats._check import is_int, show
from ..formats.schema import SCORE_NOTATIONS, TREMOLO_STROKES, TREMOLO_TYPES, family, score_version
from . import marks as mk
from . import parts as pt
from .instruments import (
    CROOK_CONFIDENCE,
    LABEL_MODEL,
    READABLE_LABEL_VERSIONS,
    confirmed_transpositions,
    instrument,
)
from .names import is_transposing, name_key
from .overrides import SignChanges, in_force
from .pitch import (
    CLEF_PITCH,
    MUSICXML_ACCIDENTAL,
    Bar,
    StitchError,
    accidental_alter,
    diatonic,
    step_octave,
)

PRODUCER = {"kind": "rule", "name": "scorista.stitch", "version": "2"}
# an ensemble of this many parts or more may hold transposing instruments (a quartet, a song
# or a piano trio does not; a wind quintet does)
TRANSPOSING_ENSEMBLE = 5
FULL = "two full systems of the same staves"  # a reason not to join that needs no flag
DIRECTION_ROLES = {"dynamic": "dynamic", "tempo": "tempo", "direction": "words"}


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
    tremolo: dict | None = None  # score.json `tremolo`, as the events give it
    notations: list = field(default_factory=list)  # score.json `notations` (SCORE_NOTATIONS)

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
    given_alter: int | None = None  # the alteration of a pitch the events give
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
        self.problems: list = []  # what could not be read, for the builder to flag
        self.staves = mk.by_staff(self.layout, self.symbols or {"marks": []}, self.problems)
        self.marks = {m["id"]: m for m in (self.symbols or {"marks": []})["marks"]}
        cells = self.events["cells"]
        self.cell_events = {c["cell"]: c["events"] for c in cells}
        self.cell_signs = {c["cell"]: c.get("signs") for c in cells}  # None: not given
        self.cell_spans = {c["cell"]: c.get("spans") or [] for c in cells}
        self.has_spans = any("spans" in c for c in cells)
        self._rest_counts: dict[str, int | None] = {}
        self.linked = {
            mid
            for c in cells
            for e in c["events"]
            for mid in [*e.get("marks", []), *(m for n in e["notes"] for m in _note_marks(n))]
        }
        # Older page events can supply exact pitches and durations without mark links
        # or signs. In that case unlinked accidentals include ordinary note accidentals.
        # Use the normal page reader's sign ownership and onsets, preserving the events.
        if self.marks and not self.linked and any(v is None for v in self.cell_signs.values()):
            for cell in assemble_page(self.layout, self.symbols)["cells"]:
                if self.cell_signs.get(cell["cell"]) is None:
                    self.cell_signs[cell["cell"]] = cell["signs"]
        unknown = self.linked - set(self.marks)
        if self.symbols is not None and unknown:
            self.problems.append(
                f"events point at marks symbols.json does not have: {sorted(unknown)[:5]}; left out"
            )
            self.linked -= unknown
        text = self.text or {}
        producer = text.get("producer", {})
        blocks = text.get("blocks", [])
        automatic = set()
        if producer.get("name") == LABEL_MODEL:
            automatic = {b["block"] for b in blocks if b.get("by", "model") == "model"}
            if producer.get("version") not in READABLE_LABEL_VERSIONS:
                # A stage-only caller has no page pixels to verify the old crop.
                blocks = [b for b in blocks if b["block"] not in automatic]
        roles = {b["block"]: (b["string"], b["role"]) for b in blocks}
        self.blocks = [(t, *roles[t["id"]]) for t in self.layout["text_blocks"] if t["id"] in roles]
        confidence = {
            b["block"]: (b.get("score") or 0)
            if b.get("by") == "model" or b["block"] in automatic
            else 1
            for b in blocks
        }
        self.crook_labels = [
            (t["owner"], label, confidence[t["id"]])
            for t, string, role in self.blocks
            if role == "instrument_name"
            and (label := instrument(string))
            and label.family in ("horn", "trumpet")
            and label.key
        ]
        # A person's correction or supplied reference text can identify a row directly.
        self.mapping_names = {}
        self.automatic_names = {}
        for t, string, role in self.blocks:
            if role == "instrument_name":
                if t["id"] in automatic:
                    self.automatic_names.setdefault(t["owner"], []).append(string)
                else:
                    self.mapping_names[t["owner"]] = string

    def rest_count(self, cid: str) -> int | None:
        """The same count for checking a join and for numbering the resulting bars."""
        if cid not in self._rest_counts:
            # A number above notes can be a playing direction (e.g. "a 2").
            # Expanding it as a rest shifts every later bar on this staff.
            raw = self.cell_events.get(cid, [])
            printed = None
            if not raw or len(raw) == 1 and raw[0]["kind"] == "rest":
                sm = self.staves[self.idx.cells[cid]["staff"]]
                printed = mk.multirest_count(sm, [m for m in sm.marks if m["cell"] == cid])
            whole = max((e.get("whole_bars") or 1 for e in raw), default=1)
            self._rest_counts[cid] = printed or (whole if whole > 1 else None)
        return self._rest_counts[cid]


def build_score(pages, score_id: str = "document", overrides=None) -> StitchedScore:
    """score.json of a document from its pages, each (layout, events, text) or (layout,
    events, text, symbols); text may be None."""
    pages = [Page(k, *p) for k, p in enumerate(pages)]
    if len({p.symbols is None for p in pages}) > 1:
        raise StitchError("some pages come with their symbols and some without")
    return _Builder(pages, score_id, overrides).run()


class StitchedScore(dict):
    """The score stage plus export evidence available when stitching the saved pages."""

    repeated_crooks: dict
    part_groups: list
    cells: dict  # (page, cell) -> (score part, staff number, first bar, bar count)
    sources: dict  # score event/note id -> (page, original id)
    systems: list  # {page, system, staves: [{staff_id, part, decided}], options, joined}
    staff_systems: dict  # (page, staff id) -> id of the system it is read in (as `systems`)
    breaks: list  # the person's system breaks: {page, staff, value, applied, reason}
    _printed_changes: dict  # (score part, staff number, kind) -> sorted bars with a printed sign


class _Builder:
    def __init__(self, pages: list, score_id: str, overrides=None):
        self.overrides = overrides or {}
        self.position_first = self.overrides.get("notes", {}).get("position_first", True)
        self.sign_changes = SignChanges(self.overrides.get("changes", ()))
        self.tie_choices = {(t["page"], t["note"]): t["on"] for t in self.overrides.get("ties", ())}
        self.reference_rows = {}
        self.decisions = {}
        self.options = {}
        self.meters = {}
        self.printed_bars = {}
        self.printed_clef = {}
        self.first_printed = {}
        self.local_time_bars = {}
        self.edited_times = {}
        self.pages, self.score_id = pages, score_id
        self.systems: list = []  # (page, system) in reading order, split systems joined
        self.joined: dict = {}  # (page k, system id) -> ids of the layout's systems it is made of
        self.breaks: list = []  # the person's system breaks and whether each could be applied
        self.flags: list = []
        self.parts: list = []  # {id, name}: one per staff row of the score
        self.mapping_names: dict = {}  # part id -> name with independent support for alignment
        self.staff_part: dict = {}  # (page k, staff id) -> part id
        self.template_keys: dict = {}
        self.last_keys: dict = {}
        self.template_groups: list = []
        self.use_template_signs = True
        self.template_pairs: set = set()  # row j where rows j, j + 1 are one part (a brace)
        self.template_clefs: dict = {}  # part id -> clef at the start of the fullest system
        self.score_part: dict = {}  # part id -> id of the score part it is a staff of
        self.score_staff: dict = {}  # part id -> its staff number in that part
        self.clef: dict = {}  # part id -> clef in force at the end of what was read
        self.cell_bar: dict = {}  # (page k, cell id) -> (bar index, count)
        self.numbers: dict = {}  # bar index -> number
        self.measures: dict = {}  # (part, bar) -> {"signs", "events", "multirest"}
        self.bar_time: dict = {}  # bar index -> time value printed in it
        self.time_onset: dict = {}  # bar index -> onset of that time signature in the bar
        self.part_time: dict = {}  # (part, bar) -> (onset, time value) printed on its staff
        self._unanchored = False  # bars counted without a printed bar number
        self.events: list = []  # Ev, in reading order
        self.cell_evs: dict = {}  # (page k, cell id) -> [Ev]
        self.spans: list = []
        self.endings: list = []
        self.directions: dict = {}  # (part, bar) -> [direction]
        self.bars: dict = {}  # bar index -> {"repeat_start", "right"}
        self.staff_heads: dict = {}  # (page k, staff id) -> [Nt with a notehead]
        self.given: dict = {}  # page k -> notes whose pitch the events give
        self.notes: dict = {}  # (page k, note id in events.json) -> Nt
        self.disagree: dict = {}  # page k -> notes whose given pitch the staff position contradicts
        self.carried: dict = {}  # (part, bar) -> signs printed at the end of the bar before
        self.cross: dict = {}  # page k -> notes drawn on another staff than their cell's

    def flag(self, kind: str, detail: str, part: str | None = None, bar: int | None = None):
        self.flags.append({"kind": kind, "part": part, "bar": bar, "detail": detail})

    def run(self) -> dict:
        self._document_systems()
        self._number_bars()
        self._flag_breaks()
        self._resolve_reference_rows()
        for page, system in self.systems:
            self._read_system(page, system)
        self._number_unanchored()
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
        for key in self.tie_choices:
            nt = self.notes.get(key)
            if nt is not None:
                if isinstance(nt.tie_to, Nt):
                    nt.tie_to.tied_from = None
                nt.tie_to, nt.tie_hint = None, False
        self._ties_from_events()
        self._alterations()
        if self._explicit_ties():
            self._alterations()  # an unmarked tie stop inherits the source accidental
        self._lines()
        self._directions()
        self._barlines()
        for page in self.pages:
            seen = list(page.problems)
            for sid, sm in page.staves.items():
                seen += [(m, self.staff_part.get((page.k, sid))) for m in sm.problems]
            for item in dict.fromkeys(x if isinstance(x, tuple) else (x, None) for x in seen):
                self.flag("unread mark", f"page {page.k + 1}: {item[0]}", item[1])
        for k, found in self.disagree.items():
            part, bar, note = found[0]
            self.flag(
                "pitch",
                f"page {k + 1}: {len(found)} notes whose pitch the events give do not sit where "
                f"the clef in force puts it (first: note {note}); the events' pitch is kept",
                part,
                bar,
            )
        for k, found in self.cross.items():
            part, bar, note = found[0]
            self.flag(
                "note",
                f"page {k + 1}: {len(found)} notes drawn on another staff than their own (first: "
                f"note {note}); their pitch is read in the clef that staff starts with, and the "
                "score writes them on their own staff (it cannot show a cross-staff note)",
                part,
                bar,
            )
        for k, n in self.given.items():
            self.flag(
                "pitch from events",
                f"page {k + 1}: {n} notes have no notehead mark; "
                "their pitch is taken from the events",
            )
        score = StitchedScore(self._output())
        score.part_groups = self._part_groups(score["parts"])
        score.repeated_crooks = self._repeated_crooks()
        self._drop_conflicting_names(score["parts"])
        self._editor_evidence(score)
        parts = {p["id"]: p for p in score["parts"]}
        for choice in self.overrides.get("names", ()):
            row = self.staff_part.get((choice["page"], choice["staff"]))
            if row is not None:
                parts[self.score_part[row]]["name"] = choice["name"]
        unnamed = [p for p in score["parts"] if not p["name"]]
        if unnamed and len(score["parts"]) >= TRANSPOSING_ENSEMBLE:
            self.flag(
                "transposition",
                f"{len(unnamed)} parts have no instrument name read; notes are exported as "
                "printed (written pitch), so a transposing instrument (clarinet, horn, "
                "trumpet) may sound at another pitch on playback",
            )
        confirmed = confirmed_transpositions(score)
        for p in score["parts"]:
            if is_transposing(p["name"]) and p["id"] not in confirmed:
                self.flag(
                    "transposition",
                    f"{p['name']!r} may be a transposing instrument; its notes are exported "
                    "as printed (written pitch), so playback may sound at another pitch",
                    p["id"],
                )
        return score

    def _editor_evidence(self, score):
        score.cells = {}
        for p in self.pages:
            for c in p.layout["cells"]:
                anchor = p.k, c["id"]
                row = self.staff_part[p.k, c["staff"]]
                score.cells[anchor] = (
                    self.score_part[row],
                    self.score_staff[row],
                    *self.cell_bar[anchor],
                )
        score.sources = {}
        score._measures = {(m["part"], m["bar"]): m for m in score["measures"]}
        for ev in self.events:
            if not ev.id.startswith(f"{ev.page}:"):
                continue  # a rest the stitcher supplied
            score.sources[ev.e["id"]] = (ev.page, ev.id.split(":", 1)[1])
            for nt in ev.notes:
                score.sources[nt.id] = (ev.page, nt.src)
        score._incoming = {
            nt.tie_to.id for ev in self.events for nt in ev.notes if isinstance(nt.tie_to, Nt)
        }
        score._staff_time_edits = {
            score.cells[c["page"], c["cell"]][0]
            for c in self.overrides.get("changes", ())
            if c["kind"] == "time" and (c["page"], c["cell"]) in score.cells
        }
        score._meters = {
            (self.score_part[row], b, self.score_staff[row]): value
            for (row, b), value in self.meters.items()
        }
        score._printed_changes = {
            (self.score_part[row], self.score_staff[row], kind): sorted(bars)
            for (row, kind), bars in self.printed_bars.items()
        }
        score.systems = []
        score.breaks = [dict(b) for b in self.breaks]
        score.staff_systems = {
            (page.k, st["id"]): system["id"]
            for page, system in self.systems
            for st in system["staves"]
        }
        grouping = pt.system_changes(self.systems)
        for page, system in self.systems:
            rows = []
            for st in system["staves"]:
                key = page.k, st["id"]
                rows.append(
                    dict(
                        staff_id=st["id"],
                        part=self.score_part[self.staff_part[key]],
                        decided=self.decisions.get(key, "full"),
                    )
                )
            options = [
                [self.score_part[p] for p in path]
                for path in self.options.get((page.k, system["id"]), ())
            ]
            if len(options) == 2 and options[0] == options[1]:
                options = []  # Both paths assign the same two-staff instrument.
            score.systems.append(
                dict(
                    page=page.k,
                    system=system["id"],
                    staves=rows,
                    options=options,
                    joined=grouping.get((page.k, system["id"])),
                )
            )

    def _part_groups(self, parts):
        """Project the fullest observed brackets onto score parts, including hidden rows."""
        position = {p["id"]: i for i, p in enumerate(parts)}
        found = set()
        for page, system in sorted(self.systems, key=lambda ps: -len(ps[1]["staves"])):
            mapped = [
                position[self.score_part[self.staff_part[page.k, st["id"]]]]
                for st in system["staves"]
            ]
            groups = set()
            for kind, members in pt.group_rows(system):
                rows = [mapped[i] for i in members]
                if not rows or rows != sorted(rows) or rows[0] == rows[-1]:
                    continue  # MusicXML already braces both staves of a multi-staff part.
                span = (rows[0], rows[-1], kind)
                if not any(a <= span[0] and span[1] <= b and k == kind for a, b, k in found):
                    groups.add(span)
            found.update(groups)
        return sorted(found, key=lambda span: (span[0], -span[1], span[2]))

    def _repeated_crooks(self):
        readings = {}
        for page, system in self.systems:
            ids = {st["id"] for st in system["staves"]}
            for sid, label, confidence in page.crook_labels:
                if sid in ids:
                    pid = self.staff_part[page.k, sid]
                    votes = readings.setdefault(pid, {}).setdefault(
                        (label.family, label.key), set()
                    )
                    if confidence >= CROOK_CONFIDENCE:
                        votes.add((page.k, system["id"]))
        return {
            pid: kind
            for pid, kinds in readings.items()
            if len(kinds) == 1
            for kind, votes in kinds.items()
            if len(votes) >= 2
        }

    def _drop_conflicting_names(self, parts):
        # A cropped number or a different keyed instrument on a later system can
        # contradict an otherwise convincing label. Keep the generic part in that case.
        seen = {}
        for page in self.pages:
            if not page.text or page.text.get("producer", {}).get("name") != LABEL_MODEL:
                continue
            for block, string, role in page.blocks:
                pid = self.staff_part.get((page.k, block["owner"]))
                label = instrument(string)
                if pid and role == "instrument_name" and label:
                    seen.setdefault(self.score_part[pid], []).append(label.identity())
        for part in parts:
            readings = seen.get(part["id"], [])
            if any(
                len({v for v in column if v is not None}) > 1
                for column in zip(*readings, strict=True)
            ):
                part["name"] = None
                self.flag("parts", "Conflicting printed instrument names on this row.", part["id"])

    # ---- systems and the score's rows ---------------------------------------------------------
    def _document_systems(self) -> None:
        """The systems in reading order. Where the staves' parts are not all known (a
        prediction), the fullest system seeds the roster. Other labels extend it. Systems the
        layout split are joined first (`parts.join_split`, `_against_join`), each join
        flagged, and so is a neighbour that looks like part of the system above but is not
        joined. The person's system breaks come last (`_user_breaks`), before the roster."""
        layouts = [s for p in self.pages for s in p.layout["systems"]]
        most = max((len(s["staves"]) for s in layouts), default=0)
        known = bool(layouts) and all(st["part"] is not None for s in layouts for st in s["staves"])
        gaps = pt.largest_gap(layouts)
        for page in self.pages:
            systems = page.layout["systems"]
            reasons: dict = {}  # (upper id, lower id) -> why they were not joined, to flag

            def allowed(prev, upper, lower, page=page, reasons=reasons):
                why = self._against_join(page, prev, upper, lower, most)
                if why:
                    reasons[(upper["id"], lower["id"])] = why
                return why is None

            if known:
                joined = [(s, [s["id"]]) for s in systems]
            else:
                joined = pt.join_split(
                    systems,
                    gaps,
                    lambda st, p=page: self._onset_x(p, st),
                    allowed,
                    lambda s, p=page: self._resting(p, s),
                )
            by_id = {s["id"]: s for s in systems}
            for k, (system, ids) in enumerate(joined):
                if len(ids) > 1:
                    self.flag(
                        "layout",
                        f"page {page.k + 1}: systems {', '.join(ids)} start and end at the same "
                        "x and their barlines stand at the same x; read as one system",
                    )
                below = joined[k + 1][0] if k + 1 < len(joined) else None
                why = below is not None and reasons.get((ids[-1], below["id"]))
                if why is None and below is not None and not known:
                    why = "the gap or the notes do not make them one system"
                if (
                    why
                    and why != FULL
                    and pt.same_frame(by_id[ids[-1]], below, self._resting(page, below))
                ):
                    self.flag(
                        "layout",
                        f"page {page.k + 1}: systems {ids[-1]} and {below['id']} start and end "
                        f"at the same x and their barlines stand at the same x, but {why}; read "
                        "one after the other",
                    )
                self.joined[(page.k, system["id"])] = ids
                self.systems.append((page, system))
        if not self.systems:
            self._user_breaks()
            return
        if known:
            self._user_breaks()
            if self.overrides.get("staff_map"):
                for p, system in self.systems:
                    self._known_parts(p, system)
            return
        self._split_repeated_rosters()
        self._user_breaks()  # after every automatic join and split: the person's choice wins
        self._confirm_mapping_names()
        page, fullest = max(self.systems, key=lambda ps: len(ps[1]["staves"]))  # the first one
        pairs = set(self._pairs(page, fullest))
        names = self._names(page, fullest)
        used = {st["part"] for s in layouts for st in s["staves"]} - {None}
        for j, st in enumerate(fullest["staves"]):
            name = names.get(st["id"])
            if j - 1 in pairs and not name:  # a two-staff part's name
                name = self.parts[-1]["name"]
            pid = st["part"] if st["part"] is not None else _new_part_id(sorted(used), j + 1)
            used.add(pid)
            self.parts.append({"id": pid, "name": name})
            self.mapping_names[pid] = page.mapping_names.get(st["id"])
            if j - 1 in pairs and not self.mapping_names[pid]:
                self.mapping_names[pid] = self.mapping_names[self.parts[j - 1]["id"]]
            self.template_clefs[pid] = self._start_clef(page, st)
            self.template_keys[pid] = self._start_key(page, st)
        # An anonymous box larger than the opening can contain two successive systems.
        # Its bracket membership and signatures would relabel every earlier system.
        self.use_template_signs = len(fullest["staves"]) == len(
            self.systems[0][1]["staves"]
        ) or all(
            st["part"] is not None or instrument(names.get(st["id"])) for st in fullest["staves"]
        )
        self.template_groups = pt.group_rows(fullest)
        self.template_pairs = pairs
        # The opening names are often printed in full just once. A sequence of independent
        # readings can corroborate an otherwise unique reduction (including its abbreviations).
        reference = [instrument(names.get(st["id"])) for st in fullest["staves"]]
        for other_page, system in self.systems:
            labels = self._row_labels(other_page, system)
            anchors = self._anchors(reference, labels)
            if len(anchors) >= 3 and all(a[1] < b[1] for a, b in itertools.pairwise(anchors)):
                for i, j in anchors:
                    st = system["staves"][i]
                    other_page.mapping_names.setdefault(st["id"], labels[i])
                    pid = self.parts[j]["id"]
                    if not self.mapping_names[pid]:
                        self.mapping_names[pid] = names[fullest["staves"][j]["id"]]

        self._identify_shared_labels()
        self._extend_roster()
        self._check_template(page, fullest)

    def _identify_shared_labels(self):
        """A bare 'a 2' can inherit a family only from a single ordered pair of players."""
        reference = [instrument(p["name"]) for p in self.parts]
        for page, system in self.systems:
            strings = self._row_labels(page, system)
            if not any((instrument(s) or (None,))[0] == "players" for s in strings):
                continue
            anchors = self._anchors(reference, strings)
            for i, st in enumerate(system["staves"]):
                label = instrument(strings[i])
                if not label or label.family != "players":
                    continue
                lo = max((j + 1 for k, j in anchors if k < i), default=0)
                hi = min((j for k, j in anchors if k > i), default=len(reference))
                pairs = [
                    a
                    for a, b in itertools.pairwise(reference[lo:hi])
                    if a
                    and b
                    and (a.number, b.number) == (1, 2)
                    and a.family == b.family
                    and a.key == b.key
                ]
                if len(pairs) == 1:
                    # Preserve an explicit crook if both separate parts carry it.
                    a = pairs[0]
                    name = a.family.title() + (" in " + a.key.upper() if a.key else "") + " a 2"
                    page.mapping_names[st["id"]] = name
                    page.blocks = [
                        (
                            t,
                            name if t["owner"] == st["id"] and role == "instrument_name" else text,
                            role,
                        )
                        for t, text, role in page.blocks
                    ]

    def _extend_roster(self):
        """Merge named entries absent from the seed system, between their visible neighbours."""
        for page, system in self.systems:
            strings = self._row_labels(page, system)
            labels = list(map(instrument, strings))
            if not any(labels):
                continue
            reference = [instrument(p["name"]) for p in self.parts]
            anchors = dict(self._anchors(reference, strings))
            if any(a >= b for a, b in itertools.pairwise(anchors.values())):
                continue  # conflicting order cannot establish a new roster slot
            for i, (st, label) in enumerate(zip(system["staves"], labels, strict=True)):
                if not label or any(ref and ref.agrees_with(label) for ref in reference):
                    continue
                if label.key and any(
                    ref
                    and ref.family == label.family
                    and ref.number == label.number
                    and ref.key
                    and ref not in labels
                    for ref in reference
                ):
                    continue  # a change of crook alone cannot establish another player
                # One conflicting OCR crop at a fixed row is insufficient. Independent
                # ordered neighbours can confirm the crop even on its first appearance.
                if not label.shared and st["id"] not in page.mapping_names and len(anchors) < 2:
                    continue
                lo = max((j + 1 for k, j in anchors.items() if k < i), default=0)
                hi = min((j for k, j in anchors.items() if k > i), default=len(reference))
                if not label.shared and None in reference[lo:hi]:
                    continue  # this can be an already counted but unread staff
                # Another system can show this entrant together with a neighbour
                # that rests here. Use those order constraints before breaking a tie.
                for other_page, other_system in self.systems:
                    if system is other_system:
                        continue
                    others = self._row_labels(other_page, other_system)
                    same = [k for k, text in enumerate(others) if instrument(text) == label]
                    if len(same) == 1:
                        for k, j in self._anchors(reference, others):
                            if k < same[0]:
                                lo = max(lo, j + 1)
                            elif k > same[0]:
                                hi = min(hi, j)
                # A bracket with an anchored neighbour can further bound the insertion.
                groups = pt.group_rows(system)
                for kind, members in groups:
                    if i not in members:
                        continue
                    peers = [anchors[k] for k in members if k in anchors]
                    candidates = [
                        g
                        for t, g in self.template_groups
                        if t == kind and peers and all(j in g for j in peers)
                    ]
                    if len(candidates) == 1:
                        lo = max(lo, candidates[0][0])
                        hi = min(hi, candidates[0][-1] + 1)
                if lo > hi or hi - 1 in self.template_pairs:
                    continue
                at = hi
                ids = [p["id"] for p in self.parts]
                pid = st["part"] or _new_part_id(ids)
                if pid in ids:
                    continue
                self.parts.insert(at, {"id": pid, "name": strings[i]})
                reference.insert(at, label)
                anchors = {k: j + (j >= at) for k, j in anchors.items()}
                anchors[i] = at
                page.mapping_names[st["id"]] = self.mapping_names[pid] = strings[i]
                self.template_keys[pid] = self._start_key(page, st)
                self.template_clefs[pid] = self._start_clef(page, st)
                self.template_pairs = {j + (j >= at) for j in self.template_pairs}
                self.template_groups = [
                    (kind, tuple(range(g[0] + (g[0] >= at), g[-1] + (g[-1] >= at) + 1)))
                    for kind, g in self.template_groups
                    if g
                ]

    def _row_labels(self, page, system):
        labels = self._names(page, system)
        return [
            labels.get(st["id"]) if len(set(page.automatic_names.get(st["id"], []))) <= 1 else None
            for st in system["staves"]
        ]

    @staticmethod
    def _anchors(reference, labels):
        anchors = []
        for i, text in enumerate(labels):
            label = instrument(text)
            if label:
                slots = [j for j, ref in enumerate(reference) if ref and ref.agrees_with(label)]
                if len(slots) == 1:
                    anchors.append((i, slots[0]))
        return anchors

    def _split_repeated_rosters(self):
        """A longer system can be two successive reductions in one detector box. Require
        the opening's printed order to restart, with independent labels on both sides."""
        page, opening = self.systems[0]
        reference = list(map(instrument, self._row_labels(page, opening)))

        def clefs(p, sy):
            return [
                (c["sign"], c["line"], c["octave"]) if (c := self._start_clef(p, st)) else None
                for st in sy["staves"]
            ]

        opening_clefs = clefs(page, opening)
        systems = []
        for page, system in self.systems:
            rows = system["staves"]
            if len(rows) <= len(reference):
                systems.append((page, system))
                continue
            anchors = self._anchors(reference, self._row_labels(page, system))
            cuts = pt.roster_cuts(system, anchors, len(reference))
            evidence = "printed part order"
            if not cuts and not any(reference) and not any(self._row_labels(page, system)):
                cuts = pt.repeated_end_group(opening_clefs, opening, clefs(page, system), system)
                evidence = "closing bracket and clefs"
            if cuts:
                for start, end in itertools.pairwise([0, *cuts, len(rows)]):
                    half = rows[start:end]
                    ids = {st["id"] for st in half}
                    piece = dict(
                        system,
                        staves=half,
                        groups=[g for g in system["groups"] if set(g["staves"]) <= ids],
                    )
                    if start:
                        piece["id"] = system["id"] + "/" + half[0]["id"]
                        self.joined[page.k, piece["id"]] = []
                    systems.append((page, piece))
                self.flag(
                    "layout",
                    f"page {page.k + 1} system {system['id']}: {evidence} restarts "
                    f"at staves {[i + 1 for i in cuts]}",
                )
                continue
            systems.append((page, system))
        self.systems = systems

    def _user_breaks(self) -> None:
        """The person's system breaks (`overrides["breaks"]`: {page, staff, value}, one per
        staff) over the systems read so far, joined and split as the editor shows them. True
        starts a new system at the staff; false joins the system the staff starts to the one
        just above it on its page. A choice that the bars contradict changes nothing. Every
        choice is kept in `self.breaks` with its outcome. Staves keep their ids and order."""
        choices = {(c["page"], c["staff"]): c["value"] for c in self.overrides.get("breaks", ())}
        if not choices:
            return
        indexed = all(c["bar"]["index"] is not None for p in self.pages for c in p.layout["cells"])
        systems = []
        for page in self.pages:
            entries = [s for p, s in self.systems if p is page]
            staves = [st for s in entries for st in s["staves"]]
            order = {st["id"]: i for i, st in enumerate(staves)}
            owner = []  # per staff: (its system so far, the index of that system's first staff)
            for s in entries:
                owner += [(s, len(owner))] * len(s["staves"])
            before = {start for _, start in owner}
            starts = set(before)
            mine = sorted(
                (order.get(sid, -1), sid, value)
                for (k, sid), value in choices.items()
                if k == page.k
            )
            joins, outcome = [], {}
            for i, sid, value in mine:
                if i < 0:
                    outcome[sid] = "This staff is no longer on the page."
                elif (i in starts) == value:
                    outcome[sid] = None  # already read so; the choice keeps it
                elif value:
                    outcome[sid] = self._against_split(page, staves[i - 1], staves[i], indexed)
                    if outcome[sid] is None:
                        starts.add(i)
                elif i == 0:
                    outcome[sid] = "No system stands above this staff on the page."
                else:
                    starts.discard(i)
                    joins.append(i)
                    outcome[sid] = None
            for i in joins:  # top to bottom, each against the systems it would join
                lo = max(s for s in starts if s < i)
                hi = min((s for s in starts if s > i), default=len(staves))
                why = self._against_join_choice(page, staves[lo:i], staves[i:hi], indexed)
                if why:
                    starts.add(i)
                    outcome[staves[i]["id"]] = why
            for _, sid, value in mine:
                self._break_outcome(page.k, sid, value, outcome[sid])
            if starts == before:
                systems += [(page, s) for s in entries]
                continue
            for lo, hi in itertools.pairwise(sorted(starts | {len(staves)})):
                entry, start = owner[lo]
                if start == lo and len(entry["staves"]) == hi - lo:
                    systems.append((page, entry))
                    continue
                run = staves[lo:hi]
                ids = {st["id"] for st in run}
                pieces = list({id(s): s for s, _ in owner[lo:hi]}.values())
                piece = dict(
                    entry,
                    id=entry["id"] if start == lo else f"{entry['id']}/{run[0]['id']}",
                    staves=run,
                    barlines=[b for s in pieces for b in s["barlines"]],
                    groups=[g for s in pieces for g in s["groups"] if set(g["staves"]) <= ids],
                )
                # A printed bar number belongs to the system holding its layout system's top.
                self.joined[page.k, piece["id"]] = [
                    s["id"]
                    for s in page.layout["systems"]
                    if s["staves"] and s["staves"][0]["id"] in ids
                ]
                systems.append((page, piece))
        for (k, sid), value in choices.items():
            if not 0 <= k < len(self.pages):
                self._break_outcome(k, sid, value, "This staff is no longer on the page.")
        self.systems = systems

    def _break_outcome(self, k: int, staff: str, value: bool, reason: str | None) -> None:
        self.breaks.append(
            dict(page=k, staff=staff, value=value, applied=reason is None, reason=reason)
        )

    def _against_split(self, page: Page, upper: dict, lower: dict, indexed: bool):
        """Why `lower` cannot start a new system below `upper`, or None. Only where the layout
        numbers the bars (ground truth): staves over the same bars are one system."""
        if not indexed:
            return None
        bars = _covered(page, [upper])
        if bars and bars == _covered(page, [lower]):
            return "These staves are numbered as the same bars as the staves above."
        return None

    def _against_join_choice(self, page: Page, above: list, below: list, indexed: bool):
        """Why two neighbouring runs of staves cannot be one system, or None: they must stand
        over the same bars (`parts.same_grid`; a side that only rests may show a multi-bar
        rest), or, where the layout numbers the bars, be numbered as the same bars."""
        if indexed:
            if _covered(page, above) != _covered(page, below):
                return "These staves are numbered as other bars than the system above."
            return None
        refs = [self._grid_staff(page, run) for run in (above, below)]
        if None in refs:
            return "These staves or the system above have no bars."
        grids = [pt.bar_grid(page, st["id"]) for st in refs]
        resting = tuple(self._resting(page, {"staves": run}) for run in (above, below))
        space = max(st["staff_space"] for st in refs)
        if pt.same_grid(*grids, space, resting):
            return None
        if grids[0][0] != grids[1][0]:
            return f"The system above has {grids[0][0]} bars and these staves have {grids[1][0]}."
        return "The barlines of these staves do not line up with those of the system above."

    def _grid_staff(self, page: Page, run: list) -> dict | None:
        """The staff whose bars stand for a run of staves: the first one with notes, else the
        first one with bars."""
        with_bars = [st for st in run if page.idx.staff_cells.get(st["id"])]
        sounding = [st for st in with_bars if not self._resting(page, {"staves": [st]})]
        return (sounding or with_bars or [None])[0]

    def _flag_breaks(self) -> None:
        """A system break of the person that the bars contradict (after a later correction),
        flagged at the first bar of its staff."""
        for b in self.breaks:
            page = self.pages[b["page"]] if 0 <= b["page"] < len(self.pages) else None
            cells = page.idx.staff_cells.get(b["staff"], []) if page else []
            if b["applied"] or not cells:
                continue
            where = f"On page {b['page'] + 1}"
            self.flag(
                "parts",
                f"{where}, the app could not use your system change. {b['reason']}",
                bar=self.cell_bar.get((b["page"], cells[0]), (None,))[0],
            )

    def _check_template(self, page: Page, fullest: dict) -> None:
        """Flag what makes the score's rows doubtful: a fullest system whose clefs (and names)
        repeat one sequence (two systems in one, or two systems of one ensemble), and a brace
        over other than two staves (an organ's three: read as three parts)."""
        signs = self._sequence(page, fullest["staves"])
        n = len(signs)
        for period in range(2, n // 2 + 1):
            if n % period == 0 and len(set(signs[:period])) > 1:
                if signs == signs[:period] * (n // period):
                    self.flag(
                        "parts",
                        f"page {page.k + 1} system {fullest['id']}: its {n} staves repeat the "
                        f"clefs of {period} staves {n // period} times; it may be "
                        f"{n // period} systems read as one, and its staves are read as {n} parts",
                    )
                    break
        for g in fullest["groups"]:
            if g["kind"] == "brace" and len(g["staves"]) != 2:
                self.flag(
                    "parts",
                    f"page {page.k + 1} system {fullest['id']}: a brace over {len(g['staves'])} "
                    "staves (an organ?) is read as one part per staff",
                )

    def _confirm_mapping_names(self):
        """One vote per joined system. Conflicting readings at a row veto its OCR evidence."""
        slots = {}
        for page, system in self.systems:
            for i, st in enumerate(system["staves"]):
                strings = page.automatic_names.get(st["id"], [])
                if strings:
                    slot = (len(system["staves"]), i)
                    slots.setdefault(slot, []).append((page, st["id"], strings))
        for votes in slots.values():
            identities = {instrument(s) for _, _, strings in votes for s in strings}
            if len(votes) >= 2 and len(identities) == 1 and None not in identities:
                for page, sid, strings in votes:
                    page.mapping_names.setdefault(sid, strings[-1])

    def _sequence(self, page: Page, staves: list) -> list:
        """What tells staves apart without reading them: start clef and printed name."""
        out = []
        for st in staves:
            clef = self._start_clef(page, st)
            out.append(
                (clef and (clef["sign"], clef["line"]), name_key(page.mapping_names.get(st["id"])))
            )
        return out

    def _against_join(self, page: Page, prev: dict, upper: dict, lower: dict, most: int):
        """Why two neighbouring systems are not one, before their positions are compared, or
        None. `prev` is what the upper one belongs to so far."""
        n_prev, n_low = len(prev["staves"]), len(lower["staves"])
        above, below = self._sequence(page, prev["staves"]), self._sequence(page, lower["staves"])
        if n_low >= most > 1:  # (where every system has one staff, runs decide)
            if n_prev < most:
                return "a full system does not continue a smaller one above it"
            if above == below:
                return FULL  # two full systems of the same staves: two systems
        if all(s.get("by") == "model" and not s.get("flags") for s in (upper, lower)):
            return "the page reader found each as a system of its own"
        up, low = (s.get("left_line") or {} for s in (upper, lower))
        if up.get("staves") and low.get("staves") and not (up["below"] or low["above"]):
            return "each has its own left line, and neither line reaches the other"
        if n_low >= 2 and below == above[:n_low]:
            return "the lower one repeats the staves the upper one starts with"
        named = {k for _, k in above if k} & {k for _, k in below if k}
        if named:
            return "an instrument name appears in both"
        numbers = []
        for x in (prev, lower):
            owners = {s["id"] for s in page.layout["systems"] if s["staves"][0] in x["staves"]}
            printed = [
                string
                for t, string, role in page.blocks
                if role == "bar_number" and t["owner"] in owners and string.isdigit()
            ]
            numbers.append(printed[:1])
        if numbers[0] and numbers[1] and numbers[0] != numbers[1]:
            return f"their printed bar numbers {numbers[0][0]} and {numbers[1][0]} differ"
        return None

    def _resting(self, page: Page, system: dict) -> bool:
        """Every event of the system's staves is a rest."""
        cells = [c for st in system["staves"] for c in page.idx.staff_cells.get(st["id"], [])]
        return bool(cells) and all(
            e["kind"] == "rest" for c in cells for e in page.cell_events.get(c, [])
        )

    def _onset_x(self, page: Page, staff: dict) -> list:
        """Per bar of a staff, {onset: left edge of its noteheads or rest} of its events, from
        the marks the events link to; empty bars without marks."""
        out = []
        for cid in page.idx.staff_cells.get(staff["id"], []):
            bar = {}
            for e in page.cell_events.get(cid, []):
                ids = [*e.get("marks", []), *(m for n in e["notes"] for m in _note_marks(n))]
                xs = [
                    page.marks[m]["box"][0]
                    for m in ids
                    if m in page.marks and family(page.marks[m]["cls"]) in ("notehead", "rest")
                ]
                if xs and not e["grace"]:
                    bar[Fraction(e["onset"])] = min(xs)
            out.append(bar)
        return out

    def _names(self, page: Page, system: dict) -> dict:
        """staff id -> the instrument name printed at it, as text.json reads it."""
        ids = {st["id"] for st in system["staves"]}
        return {
            t["owner"]: string
            for t, string, role in page.blocks
            if role == "instrument_name" and t["owner"] in ids
        }

    def _pairs(self, page: Page, system: dict) -> list:
        """`parts.braced_pairs` of a system: its braces over one instrument on two staves."""
        clefs = [self._start_clef(page, st) for st in system["staves"]]
        named = {t["owner"] for t in page.layout["text_blocks"] if t["role"] == "instrument_name"}
        return pt.braced_pairs(system, clefs, named)

    def _start_clef(self, page: Page, st: dict) -> dict | None:
        """The clef printed at the start of a staff, or None when none is read."""
        cells = page.idx.staff_cells.get(st["id"], [])
        if not cells:
            return None
        first = [s for s in self._signs(page, st, cells[0], []) if s[2] == "clef"]
        return first[0][3] if first else None

    def _start_key(self, page, st):
        cells = page.idx.staff_cells.get(st["id"], [])
        if cells:
            signs = self._signs(page, st, cells[0], [])
            for onset, _, kind, value in signs:
                if onset == 0 and kind == "key":
                    return value["fifths"] if value else None
            if any(onset == 0 and kind == "clef" for onset, _, kind, _ in signs):
                return 0
        return None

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
                for cid in p.idx.staff_cells.get(st["id"], []):
                    count = p.idx.cells[cid]["bar"]["count"]
                    printed = p.rest_count(cid)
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
            top = system["staves"][0]["id"]
            for t, string, role in p.blocks:
                owned = t["owner"] in self.joined[(p.k, system["id"])]
                if role == "bar_number" and owned and string.isdigit():
                    cid = self._column(p, top, (t["box"][0] + t["box"][2]) / 2)
                    anchors.setdefault(self.cell_bar[(p.k, cid)][0], int(string))
            nxt = max(ends, default=nxt)
        self._unanchored = not anchors
        for i, number in self._numbering(anchors, nxt).items():
            self.numbers[i] = number

    def _column(self, page: Page, staff: str, x: float) -> str:
        """The cell of a staff a printed bar number stands over: the one holding x, else the
        nearest."""
        cells = page.idx.staff_cells[staff]
        held = page.idx.cell_at(staff, x)
        if held is not None:
            return held
        return min(cells, key=lambda c: min(abs(v - x) for v in page.idx.cell_x_range(c)))

    def _numbering(self, anchors: dict, n_bars: int) -> dict:
        """Bar numbers from printed ones (bar index -> number): counted on from each. A
        printed number that disagrees with the two around it, which agree with each other, is
        taken as misread and left out; any other disagreement (numbering that restarts) is
        followed. Both are flagged."""
        points = sorted(anchors.items())
        kept = []
        for k, (i, n) in enumerate(points):
            off = n - i
            around = [b - a for a, b in points[max(0, k - 1) : k] + points[k + 1 : k + 2]]
            if len(around) == 2 and around[0] == around[1] != off:
                self.flag(
                    "bar numbers",
                    f"printed number {n} over bar {i} disagrees with the count; left out",
                    bar=i,
                )
                continue
            if kept and kept[-1][1] - kept[-1][0] != off:
                self.flag(
                    "bar numbers",
                    f"printed number {n} over bar {i}, counting gives "
                    f"{kept[-1][1] + i - kept[-1][0]}; the printed number is followed",
                    bar=i,
                )
            kept.append((i, n))
        if not kept:
            kept = [(0, 1)]
        out = {}
        for i in range(n_bars):
            at, n = max((x for x in kept if x[0] <= i), default=kept[0])
            out[i] = str(n + i - at)
        return out

    def _number_unanchored(self) -> None:
        """Without a printed bar number: the first bar is 0 when it is shorter than its time
        signature (a pickup), else 1. With printed numbers, a document that starts a piece (a
        time signature in its first bar) whose numbers make the first bar other than 0 or 1
        is flagged: a printed number may be misread."""
        if not self._unanchored:
            first = self.numbers.get(0)
            if 0 in self.bar_time and first not in ("0", "1") and self.numbers:
                self.flag(
                    "bar numbers",
                    f"the printed bar numbers make the first bar {first}; one may be misread",
                    bar=0,
                )
            return
        length = self._bar_length(0)
        content = max(
            (ev.end for (p, b), m in self.measures.items() if b == 0 for ev in m["events"]),
            default=None,
        )
        base = 0 if length is not None and content is not None and content < length else 1
        self.flag(
            "bar numbers",
            f"no printed bar number; bars counted from {base}"
            + (" (the first bar is a pickup)" if base == 0 else ""),
        )
        for i in self.numbers:
            self.numbers[i] = str(base + i)

    # ---- one system ---------------------------------------------------------------------------
    def _read_system(self, page: Page, system: dict) -> None:
        for st in system["staves"]:
            if not page.idx.staff_cells.get(st["id"]):
                self.flag("layout", f"page {page.k + 1} staff {st['id']} has no cells; not read")
        if self.template_clefs:
            starts = {st["id"]: self._start_clef(page, st) for st in system["staves"]}
            self._map_rows(page, system, starts)
        else:
            self._map_parts(page, system)
        for st in system["staves"]:
            for j, cid in enumerate(page.idx.staff_cells.get(st["id"], [])):
                self._read_cell(page, st, cid, j == 0)

    def _signs(self, page: Page, staff: dict, cid: str, evs: list) -> list:
        """(onset, x, kind, value) of the clefs, keys and time signatures of a cell: as the
        events give them (cell `signs`, x from their marks when the page has symbols), else
        read from the marks, each at the onset of the first event right of it."""
        given = page.cell_signs.get(cid)
        if given is not None or page.symbols is None:
            out = []
            for sg in given or []:
                xs = [page.marks[m]["box"][0] for m in sg.get("marks", []) if m in page.marks]
                out.append((Fraction(sg["onset"]), min(xs, default=None), sg["kind"], sg["value"]))
            return sorted(out, key=lambda t: t[0])
        end = _end_of(evs)
        out = []
        for x, kind, value, _ in mk.signs(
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
        evs = [ev for ev in evs if ev is not None]
        if not evs:
            self.flag(
                "empty cell",
                f"page {page.k + 1} cell {cid} has no events; written as a whole-bar rest",
                part,
                bar,
            )
            evs = [self._rest(part, bar, None, page.k, staff["id"], cid)]
        signs = self._signs(page, staff, cid, evs)
        for _, _, kind, value in signs:
            if value is not None:
                self.printed_bars.setdefault((part, kind), set()).add(bar)
        implicit_key = False
        if system_start:
            if not any(s[2] == "clef" and s[0] == 0 for s in signs):
                self.flag(
                    "clef",
                    f"page {page.k + 1} staff {staff['id']}: no clef at the system start",
                    part,
                    bar,
                )
            if not any(s[2] == "key" and s[0] == 0 for s in signs):
                implicit_key = True
                signs.insert(0, (Fraction(0), None, "key", {"fifths": 0}))
        signs = [s for s in signs if s[3] is not None]  # an unread key: the one before holds
        end = _end_of(evs)
        for onset, _, kind, value in signs:
            if kind != "time":
                continue
            # a time signature after the last note holds from the next bar
            at, onset = (bar + count, Fraction(0)) if onset >= end > 0 else (bar, onset)
            # parts may differ in metre (a polymetric bar): each keeps its own
            self.bar_time.setdefault(at, value)
            self.time_onset.setdefault(at, onset)
        for _, _, kind, value in signs:
            self.first_printed.setdefault((part, kind), value)
            if kind == "clef":
                self.printed_clef[part] = value
        signs, scopes = self.sign_changes.apply(part, (page.k, cid), signs, implicit_key)
        if (part, bar) in self.carried:
            self.carried[part, bar] = [
                s for s in self.carried[part, bar] if in_force(scopes, s[1], 0) is None
            ]
        meter = in_force(scopes, "time", Fraction(0))
        length = Fraction(meter["beats"], meter["beat_type"]) if meter else None
        if length and len(evs) == 1 and evs[0].e["kind"] == "rest":
            raw = page.cell_events.get(cid, [])
            if not raw or any(e.get("whole_bars") for e in raw):
                evs[0].duration = count * length
                evs[0].e["duration"] = str(evs[0].duration)
                end = _end_of(evs)
        for onset, _, kind, value in signs:
            if kind == "time":
                chosen = in_force(scopes, "time", onset) is not None
                at, onset = (bar + count, Fraction(0)) if onset >= end > 0 else (bar, onset)
                self.part_time[part, at] = onset, value
                self.local_time_bars[part, at] = chosen
                if "time" in scopes:
                    self.edited_times.setdefault((part, at), {})[onset] = value
        clefs = [(o, x, v) for o, x, kind, v in signs if kind == "clef"]
        for ev in evs:
            for nt in ev.notes:
                if nt.position is None:
                    continue
                if nt.given_alter is not None and any(
                    in_force(scopes, kind, ev.onset) for kind in ("clef", "key")
                ):
                    nt.given_alter = None
                drawn = nt.head["staff"] if nt.head is not None else staff["id"]
                if drawn not in (None, staff["id"]) and drawn in page.idx.staves:
                    # a cross-staff note: its position counts on the staff it is drawn on
                    clef = in_force(scopes, "clef", ev.onset) or self._start_clef(
                        page, page.idx.staves[drawn]
                    )
                    self.cross.setdefault(page.k, []).append((part, bar, nt.src))
                else:
                    if nt.head is not None and all(x is not None for _, x, _ in clefs):
                        cx = [v for _, x, v in clefs if x < nt.head["box"][0]]
                    else:
                        cx = [v for o, _, v in clefs if o <= ev.onset and o < _end_of(evs)]
                    clef = cx[-1] if cx else self.clef.get(part)
                if clef is not None and clef["sign"] not in CLEF_PITCH:
                    clef = None  # a percussion clef gives no pitch
                if nt.given_alter is not None:  # the events give the pitch: check it
                    if clef is None or diatonic(clef, nt.position) != nt.d:
                        self.disagree.setdefault(page.k, []).append((part, bar, nt.src))
                    continue
                if clef is None:
                    self.flag(
                        "clef",
                        f"page {page.k + 1} cell {cid}: a note before any clef "
                        "that gives pitches; read in the treble clef",
                        part,
                        bar,
                    )
                    clef = self.clef[part] = TREBLE
                nt.d = diatonic(clef, nt.position)
        if clefs:
            self.clef[part] = clefs[-1][2]
        if part in self.clef:
            self.printed_clef.setdefault(part, TREBLE)
        self.cell_evs[(page.k, cid)] = evs
        # a clef or key printed after the bar's last note (only rests or nothing after it,
        # before the barline) holds from the next bar
        last_note = max((ev.onset for ev in evs if ev.notes), default=None)
        measure_signs = []
        for onset, _, kind, value in signs:
            after_notes = last_note is None or onset > last_note
            if kind != "time" and onset > 0 and (onset >= end or after_notes):
                self.carried.setdefault((part, bar + count), []).append((Fraction(0), kind, value))
            else:
                measure_signs.append((onset, kind, value))
        if count == 1:
            self._add_measure(part, bar, measure_signs, evs, None)
            return
        if any(ev.e["kind"] != "rest" for ev in evs) or len(evs) != 1:
            self.flag(
                "multi-bar rest",
                f"page {page.k + 1} cell {cid} stands for {count} bars "
                "but holds more than one rest; its events go to the first, rests fill "
                "the others",
                part,
                bar,
            )
            self._add_measure(part, bar, measure_signs, evs, None)
            for i in range(1, count):
                self._add_measure(part, bar + i, [], [self._rest(part, bar + i, None)], None)
            return
        rest = evs[0]
        length = length or self._bar_length(bar)
        if length is None:
            length = rest.duration / count
            self.flag(
                "multi-bar rest",
                f"no time signature for the {count} bars of a multi-bar "
                f"rest; each taken as {length}",
                part,
                bar,
            )
        elif rest.duration != count * length:
            self.flag(
                "multi-bar rest",
                f"a rest of {rest.duration} stands for {count} bars of "
                f"{length}; written as {count} bars of {length}",
                part,
                bar,
            )
        for i in range(count):
            ev = copy.copy(rest)
            ev.e = {**rest.e, "onset": "0", "duration": str(length)}
            ev.bar, ev.onset, ev.duration = bar + i, Fraction(0), length
            ev.notations = list(rest.notations) if i == 0 else []  # a fermata over the rest
            self.events.append(ev)
            self._add_measure(
                part, bar + i, measure_signs if i == 0 else [], [ev], count if i == 0 else None
            )
        self.events.remove(rest)

    def _bar_length(self, bar: int) -> Fraction | None:
        """The length of a bar by the time signature in force, or None before any."""
        printed = [b for b in self.bar_time if b <= bar]
        if not printed:
            return None
        t = self.bar_time[max(printed)]
        return Fraction(t["beats"], t["beat_type"])

    def _add_measure(self, part, bar, signs, evs, multirest) -> None:
        if (part, bar) in self.measures:
            self.flag(
                "bar count",
                f"part {part} bar {bar} is read twice; the second reading is left out",
                part,
                bar,
            )
            self.events = [ev for ev in self.events if ev not in evs]
            return
        self.measures[(part, bar)] = {"signs": signs, "events": evs, "multirest": multirest}

    def _event(self, page, staff, cid, e, part, bar) -> Ev | None:
        if Fraction(e["duration"]) <= 0 and not e["grace"]:
            self.flag(
                "duration",
                f"page {page.k + 1} cell {cid} event {e['id']}: a duration of "
                f"{e['duration']}; left out",
                part,
                bar,
            )
            return None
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
                self.flag(
                    "note",
                    f"page {page.k + 1} note {n['id']}: {len(head)} noteheads, "
                    f"{len(acc)} accidentals; the first of each is read",
                    part,
                    bar,
                )
            position = head[0]["position"] if head else n.get("position")
            if self.position_first and n.get("position") is not None:
                position = n["position"]
            printed = None
            try:
                if acc:
                    printed = accidental_alter(acc[0]["cls"])
                elif n.get("accidental") is not None:
                    if n["accidental"] not in NAME_ALTERS:
                        raise StitchError(f"accidental {n['accidental']!r}")
                    printed = NAME_ALTERS[n["accidental"]]
            except StitchError as e:
                self.flag("note", f"page {page.k + 1} note {n['id']}: {e} not read", part, bar)
            # a pitch the events give wins over the one read from the staff position
            given = n.get("step") is not None
            if given:
                d = n["octave"] * 7 + "CDEFGAB".index(n["step"])
                if position is None:
                    self.given[page.k] = self.given.get(page.k, 0) + 1
            elif position is not None:
                d = 0  # from the clef, once the cell's clefs are known
            else:
                self.flag(
                    "note",
                    f"page {page.k + 1} note {n['id']} has no notehead and no pitch; left out",
                    part,
                    bar,
                )
                continue
            nt = Nt(
                n["id"],
                # a tie flag counts only where no curve says more: no symbols and no spans
                bool(n.get("tie", False)) and page.symbols is None and not page.has_spans,
                ev,
                head[0] if head else None,
                position,
                d,
                printed,
                n["alter"] if given else None,
            )
            self.notes[(page.k, n["id"])] = nt
            ev.notes.append(nt)
            if head:
                self.staff_heads.setdefault((page.k, staff["id"]), []).append(nt)
        if out["kind"] == "note" and not ev.notes:  # every note was left out
            out["kind"] = "rest"
        ev.notations = [x for x in SCORE_NOTATIONS if x in _listed(e.get("notations"))]
        given = e.get("tremolo")
        if given is not None:
            ev.tremolo = _tremolo(given)
            if ev.tremolo is None or out["kind"] != "note":
                ev.tremolo = None
                self.flag(
                    "tremolo",
                    f"page {page.k + 1} cell {cid} event {e['id']}: the tremolo "
                    f"{show(given)} of this {out['kind']} is not one the score can hold; "
                    "left out",
                    part,
                    bar,
                )
        self.events.append(ev)
        return ev

    # ---- parts --------------------------------------------------------------------------------
    def _resolve_reference_rows(self):
        """Recover the automatic part of each observed staff used as an answer's anchor."""
        requested = {
            (ref["page"], ref["staff"])
            for choice in self.overrides.get("staff_map", ())
            for ref in [choice["part_of"]]
        }
        if not requested:
            return
        missing = set()
        for p, system in self.systems:
            for i, st in enumerate(system["staves"]):
                key = p.k, st["id"]
                if key not in requested:
                    continue
                if not self.template_clefs:
                    self.reference_rows[key] = st["part"]
                elif len(system["staves"]) == len(self.parts):
                    self.reference_rows[key] = self.parts[i]["id"]
                else:
                    missing.add(key)
        if not missing:
            return
        # An entrant can rest throughout the fullest system. Resolve its observed staff
        # from the automatic reading, even if the answer precedes its first appearance.
        # The person's system breaks shape the systems that reading sees, as in the editor.
        breaks = self.overrides.get("breaks")
        auto = _Builder(
            [Page(p.k, p.layout, p.events, p.text, p.symbols) for p in self.pages],
            self.score_id,
            {"breaks": breaks} if breaks else None,
        )
        auto._document_systems()
        auto._number_bars()
        for p, system in auto.systems:
            auto._read_system(p, system)
            for st in system["staves"]:
                key = p.k, st["id"]
                if key in missing:
                    self.reference_rows[key] = auto.staff_part[key]
                    missing.remove(key)
            if not missing:
                break

    def _fixed_rows(self, page, system, ids):
        staves = system["staves"]
        fixed = {}
        for choice in self.overrides.get("staff_map", ()):
            target = choice["part_of"]
            pid = self.reference_rows.get((target["page"], target["staff"]))
            if choice["page"] == page.k and pid in ids:
                for i, st in enumerate(staves):
                    if st["id"] == choice["staff"]:
                        j = ids.index(pid)
                        if j in self.template_pairs:
                            fixed[i] = (j, j + 1)
                        elif j - 1 in self.template_pairs:
                            fixed[i] = (j - 1, j)
                        else:
                            fixed[i] = (j,)
        if fixed:
            # Taking the earliest allowed slot leaves the most room for later rows.
            slot = -1
            for i, st in enumerate(staves):
                slot += 1
                if i in fixed:
                    slot = next((j for j in fixed[i] if j >= slot), len(ids))
                if slot >= len(ids):
                    first = page.idx.staff_cells.get(st["id"], [])
                    bar = self.cell_bar[page.k, first[0]][0] if first else None
                    self.flag(
                        "parts",
                        f"On page {page.k + 1}, the app could not use your answer "
                        "because the instruments would be out of printed order.",
                        bar=bar,
                    )
                    return {}
        return fixed

    def _known_parts(self, page: Page, system: dict) -> None:
        """Every staff's part is given (ground truth): the parts in the order they first
        appear."""
        names = self._names(page, system)
        ids = [p["id"] for p in self.parts]
        known = [st["part"] for st in system["staves"]]
        for i, st in enumerate(system["staves"]):
            if st["part"] not in ids:  # a part first shown after the first system
                at = next((ids.index(pid) for pid in known[i + 1 :] if pid in ids), len(ids))
                self.parts.insert(at, {"id": st["part"], "name": names.get(st["id"])})
                ids.insert(at, st["part"])

    def _map_parts(self, page, system):
        self._known_parts(page, system)
        known = [st["part"] for st in system["staves"]]
        for st in system["staves"]:
            self.staff_part[page.k, st["id"]] = st["part"]
        roster = [p["id"] for p in self.parts]
        fixed = self._fixed_rows(page, system, roster)
        if fixed:
            ranked = pt.align(
                len(known),
                len(roster),
                lambda i, j: int(known[i] == roster[j]),
                set(),
                set(),
                fixed,
            )
            for i, j in enumerate(ranked[0][1]):
                anchor = page.k, system["staves"][i]["id"]
                self.staff_part[anchor] = roster[j]
                self.decisions[anchor] = "user" if i in fixed else "full"
        if [roster.index(p) for p in known] != sorted(roster.index(p) for p in known):
            self.flag("parts", f"page {page.k + 1} system {system['id']}: parts out of order")

    def _map_rows(self, page: Page, system: dict, start_clefs: dict) -> None:
        """Map full systems in order. For reductions rank ordered paths using the staff labels,
        brackets, clefs and keys. Flag close alternatives and fill the skipped parts with rests."""
        staves, n = system["staves"], len(self.parts)
        names = self._names(page, system)
        doubts = []
        disputed = set()
        fixed = self._fixed_rows(page, system, [p["id"] for p in self.parts])

        def told(i: int, j: int) -> int:  # what names and known part ids say
            st, pid = staves[i], self.parts[j]["id"]
            known = 0 if st["part"] is None else ((1 if st["part"] == pid else -1) * 1000 * n)
            return known + self._name_score(page.mapping_names.get(st["id"]), j)

        if len(staves) == n:
            match = list(range(n))
            disputed.update(i for i in range(n) if told(i, i) < 0)
            if disputed:
                doubts.append("a printed name or part id contradicts the part in order")
            certain = not doubts
        else:
            pairs = set(self._pairs(page, system))
            group = pt.group_evidence(system, self.template_groups, told)
            keys = [self._start_key(page, st) for st in staves]

            def score(i, j):
                pid = self.parts[j]["id"]
                clef = start_clefs[staves[i]["id"]]
                have = [c for c in (self.template_clefs[pid], self.printed_clef.get(pid)) if c]
                clef_score = (1 if clef in have else -1) if clef and have else 0
                key = self.last_keys.get(pid, self.template_keys[pid])
                key_score = (1 if key == keys[i] else -1) if None not in (key, keys[i]) else 0
                groups = group.get(i, [])
                group_score = (1 if all(j in g for g in groups) else -1) if groups else 0
                extra = pt.GROUP_WEIGHT * group_score + key_score if self.use_template_signs else 0
                return told(i, j) + 2 * clef_score + extra

            # A brace with just one detected name can be mistaken for a keyboard.
            # Keep its two staves together only if that admits the best name/ID evidence.
            if pairs:
                braced = pt.align(len(staves), n, told, pairs, self.template_pairs, fixed)
                free = pt.align(len(staves), n, told, set(), self.template_pairs, fixed)
                if braced and free and braced[0][0] < free[0][0]:
                    pairs = set()
                    doubts.append("a printed name or part id conflicts with its brace")
            ranked = pt.align(len(staves), n, score, pairs, self.template_pairs, fixed)
            if not ranked:
                pairs = set()
                ranked = pt.align(len(staves), n, score, pairs, self.template_pairs, fixed)
                doubts.append("its braces fit no part of two staves")
            match = ranked[0][1]
            close = len(ranked) == 2 and ranked[0][0] - ranked[1][0] <= pt.CLOSE_MARGIN
            if close:
                # Preserve the higher rows when moving music down has only marginal support.
                match = min(match, ranked[1][1])
                if ranked[0][0] == ranked[1][0]:
                    self.options[page.k, system["id"]] = [
                        [self.parts[j]["id"] for j in path] for _, path in ranked
                    ]
                weights = [
                    [
                        score(i, j) if i not in fixed or j in fixed[i] else -float("inf")
                        for j in range(n)
                    ]
                    for i in range(len(staves))
                ]
                disputed.update(
                    pt.disputed_slots(
                        weights, match, pairs, self.template_pairs, ranked[0][0] - pt.CLOSE_MARGIN
                    )
                )
                doubts.append("the observations fit 2 ways with equal or close scores")
            contradictions = {
                j
                for i, j in enumerate(match)
                if i not in fixed and (told(i, j) < 0 or score(i, j) < 0)
            }
            disputed.update(contradictions)
            if contradictions:
                doubts.append("a staff sign, printed name or part id contradicts the part")
            certain = not close and not doubts
            if len(staves) == 1 and n >= 3:
                doubts.append("one staff in a score of many is more likely a misread layout")
            if system is self.systems[0][1]:
                doubts.append("the score's first system shows only part of the roster")
        for i, j in enumerate(match):
            if i not in fixed and told(i, j) < 0:
                # The observed label contradicts this slot and calls the labelled
                # player's own slot into question, even with equal staff counts.
                disputed.update(k for k in range(n) if told(i, k) > 0)
        ids = [self.parts[j]["id"] for j in match]
        for i, (st, pid) in enumerate(zip(staves, ids, strict=True)):
            anchor = page.k, st["id"]
            self.staff_part[anchor] = pid
            self.decisions[anchor] = (
                "user"
                if i in fixed
                else "full"
                if len(staves) == n
                else "label"
                if told(i, match[i]) > 0
                else "clefs"
            )
        if certain:  # the only match the evidence allows, even on a doubtful system
            for i, j in enumerate(match):
                st = staves[i]
                pid = self.parts[j]["id"]
                # Learn a later key only from an independently identified staff: a full
                # system read in order, or a printed name. A key inherited from our own
                # guess would reinforce an error across pages.
                learn = len(staves) == n or told(i, j) > 0
                if learn and (key := self._start_key(page, st)) is not None:
                    self.last_keys[pid] = key
                if not self.mapping_names.get(pid):
                    self.mapping_names[pid] = page.mapping_names.get(st["id"])
                if names.get(st["id"]) and not self.parts[j]["name"]:
                    self.parts[j]["name"] = names[st["id"]]
        if doubts or len(staves) < n:
            first = min(
                (
                    self.cell_bar[(page.k, c)][0]
                    for st in staves
                    for c in page.idx.staff_cells.get(st["id"], [])
                ),
                default=None,
            )
            where = f"page {page.k + 1} system {system['id']}: {len(staves)} of {n} staves"
            if doubts:
                detail = f"{where}; {'; '.join(doubts)}; read as {', '.join(ids)}"
                self.flag("parts", detail, bar=first)
                for j in sorted(disputed):
                    self.flag(
                        "parts", "Staff assignment is uncertain here.", self.parts[j]["id"], first
                    )
            else:
                resting = [p["id"] for p in self.parts if p["id"] not in ids]
                by = (
                    "names and clefs"
                    if all(told(i, j) > 0 for i, j in enumerate(match))
                    else "staff signs and order"
                )
                detail = (
                    f"{where}, read as {', '.join(ids)} by their {by}; {', '.join(resting)} "
                    "filled with rests (resting, or a staff the page reader missed)"
                )
                self.flag("hidden staves", detail, bar=first)

    def _name_score(self, name: str | None, i: int) -> int:
        """Compare stated family, number and key. Missing fields carry no evidence."""
        ref = self.mapping_names.get(self.parts[i]["id"])
        label, other = instrument(name), instrument(ref)
        if label and other:
            return pt.NAME_WEIGHT if label.agrees_with(other) else -pt.NAME_WEIGHT
        a, b = name_key(name), name_key(ref)
        if not a or not b:
            return 0
        if a[0] != b[0]:
            return -pt.NAME_WEIGHT
        if a[1] is not None and b[1] is not None:
            return pt.NAME_WEIGHT if a[1] == b[1] else -pt.NAME_WEIGHT
        # A family name supports each member equally. Order or another sign picks the player.
        return pt.NAME_WEIGHT

    # ---- state changes and hidden staves ------------------------------------------------------
    def _fill_and_change(self) -> None:
        n_bars = len(self.numbers)
        printed_bars = sorted(self.bar_time)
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
            for b in range(n_bars):
                if (pid, b) in self.measures:
                    m = self.measures[(pid, b)]
                    m["signs"] = self.carried.get((pid, b), []) + m["signs"]
            mine = [self.measures[(pid, b)] for b in range(n_bars) if (pid, b) in self.measures]
            firsts = {}
            for m in mine:
                for _, kind, value in m["signs"]:
                    firsts.setdefault(kind, value)
            # A correction later in the score must not become the opening sign by lookahead.
            if self.sign_changes.by_cell:
                opening = self.measures.get((pid, 0), {}).get("signs", [])
                for kind in ("clef", "key"):
                    if (pid, kind) in self.sign_changes.affected and not any(
                        o == 0 and k == kind for o, k, _ in opening
                    ):
                        firsts[kind] = self.first_printed.get(
                            (pid, kind), TREBLE if kind == "clef" else {"fifths": 0}
                        )
            if "clef" not in firsts:
                self.flag("clef", f"part {pid} prints no clef; the treble clef is written", pid)
                firsts["clef"] = TREBLE
            state = {"clef": firsts["clef"], "key": firsts.get("key", {"fifths": 0})}
            current_time = None
            own_meter = False
            local_time = False
            for b in range(n_bars):
                filled = (pid, b) not in self.measures
                if filled:
                    self._fill(pid, b, times[b] or first_time)
                    if local_time:
                        ev = self.measures[pid, b]["events"][0]
                        ev.duration = Fraction(current_time["beats"], current_time["beat_type"])
                        ev.e["duration"] = str(ev.duration)
                m = self.measures[(pid, b)]
                changes = []
                if b == 0:
                    changes += [
                        (Fraction(0), "clef", state["clef"]),
                        (Fraction(0), "key", state["key"]),
                    ]
                # the part's own time signature; a bar its system hides follows the others
                own = self.part_time.get((pid, b))
                source = "other staves" if printed_bars and b >= printed_bars[0] else "unknown"
                times_here = []
                if own is not None:
                    own_meter = True
                    local_time = self.local_time_bars[pid, b]
                    source = "printed"
                    edited = self.edited_times.get((pid, b))
                    times_here = sorted(edited.items()) if edited else [own]
                elif (filled and not local_time) or current_time is None:
                    own_meter = False
                    times_here = [(self.time_onset.get(b, Fraction(0)), times[b] or first_time)]
                elif own_meter:
                    source = "carried"
                for at, value in times_here:
                    if value != current_time:
                        changes.append((at if current_time else Fraction(0), "time", value))
                        current_time = value
                self.meters[pid, b] = (current_time if source != "unknown" else None, source)
                for onset, kind, value in m["signs"]:
                    if kind != "time" and value != state[kind]:
                        state[kind] = value
                        changes.append((onset, kind, value))
                changes.sort(key=lambda c: (c[0], ("clef", "key", "time").index(c[1])))
                m["changes"] = changes

    def _fill(self, part: str, bar: int, time: dict) -> None:
        """A bar of a part its system does not show: a whole-bar rest."""
        ev = self._rest(part, bar, time)
        signs = self.carried.get((part, bar), [])
        self.measures[(part, bar)] = {"signs": signs, "events": [ev], "multirest": None}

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
                lefts = [sp for sp in spans if "left" in sp["open"]]
                cands = [
                    ((*_fit(a, note[sp["mark"]][1]), kind != sp["kind"], i), i, j)
                    for i, (a, kind) in enumerate(waiting)
                    for j, sp in enumerate(lefts)
                ]
                paired = self._assign(cands, waiting, page, st["id"])
                for i, j in paired:
                    (a, kind), sp = waiting[i], lefts[j]
                    if "right" in sp["open"]:
                        here.setdefault(part, []).append((a, kind))
                    else:
                        self._join_kind(a, note[sp["mark"]][1], kind, part)
                for j, sp in enumerate(lefts):
                    if j not in {j2 for _, j2 in paired}:
                        self.flag(
                            "curve",
                            f"page {page.k + 1}: curve {sp['mark']} continues "
                            "from no curve of the system before",
                            part,
                        )
                for i, (a, _) in enumerate(waiting):
                    if i not in {i2 for i2, _ in paired}:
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
                cands.append(((*_fit(a, b), abs(rel(csm, c, 3) - rel(sm, m, 0))), i, j))
        used_i, used_j, out = set(), set(), []
        for i, j in self._assign(cands, waiting, page, sm.staff["id"]):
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

    def _assign(self, cands: list, waiting: list, page: Page, staff: str) -> list:
        """Pairs (i, j) of curves that leave a system and curves that enter the next, best
        key first, each curve once. When another free pairing has the same key up to its last
        element (the tie-breaker), the choice is flagged."""
        cands.sort(key=lambda t: t[0])
        used_i, used_j, out = set(), set(), []
        for key, i, j in cands:
            if i in used_i or j in used_j:
                continue
            rivals = [
                (k2, i2, j2)
                for k2, i2, j2 in cands
                if (i2 == i) != (j2 == j)
                and i2 not in used_i
                and j2 not in used_j
                and k2[:-1] == key[:-1]
            ]
            if rivals and key[0] == 0:
                # A same-step match has both endpoints. Put the question on the
                # outgoing note, where the player can change the tie, even if it
                # starts on the preceding page.
                start = waiting[i][0]
                self.flag(
                    "tie",
                    f"page {page.k + 1} staff {staff}: a tie across the system break has "
                    "several plausible continuations; took the first",
                    start.ev.part,
                    start.ev.bar,
                )
            used_i.add(i)
            used_j.add(j)
            out.append((i, j))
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
        the stem), nearest by twice the horizontal distance to the notehead plus the height
        above or below the event; events as near as each other within half a staff space are
        ordered by the height of the notehead (in a chord, or against another voice's note)."""
        p = c["geometry"]["points"][0 if side == "left" else 3]
        s = sm.space
        out = []
        for nt in self.staff_heads.get((page.k, sm.staff["id"]), []):
            x0, y0, x1, y1 = nt.ev.box
            dx = max(x0 - p[0], p[0] - x1, 0)
            dy = max(y0 - p[1], p[1] - y1, 0)
            if dx < 1.5 * s and dy < 4 * s:
                # horizontal distance to the notehead counts double: an end over a stem tip
                # is far from the head in height, not in width
                hx = max(nt.head["box"][0] - p[0], p[0] - nt.head["box"][2], 0)
                out.append((int((2 * hx + dy) / (s / 2)), _head_dy(nt, p), nt))
        out.sort(key=lambda t: t[:2])
        return [t[2] for t in out]

    def _prefer_tie(self, page, sm, c, a, b):
        """Between two chords, the pair of their noteheads that the curve joins as a tie: of the
        pairs that pass the tie test, the one whose heads lie nearest its ends. Two pairs about
        as near (within half a staff space) are flagged."""
        if a is None or b is None:
            return a, b
        p0, p3 = c["geometry"]["points"][0], c["geometry"]["points"][3]
        pairs = []
        for x, y in itertools.product(a.ev.notes, b.ev.notes):
            if (
                x.head is not None
                and y.head is not None
                and self._is_tie(x, y, p0, p3, sm.space)[0]
            ):
                pairs.append((_head_dy(x, p0) + _head_dy(y, p3), x, y))
        if not pairs:
            return a, b
        pairs.sort(key=lambda t: t[0])
        if len(pairs) > 1 and pairs[1][0] - pairs[0][0] < sm.space / 2:
            self.flag(
                "tie",
                f"page {page.k + 1}: curve {c['id']} could tie "
                + " or ".join(f"{step_octave(x.d)}" for _, x, _ in pairs[:2])
                + " of the chord; took the nearer",
                a.ev.part,
                a.ev.bar,
            )
        return pairs[0][1], pairs[0][2]

    def _is_tie(self, a: Nt, b: Nt, p0, p3, space: float) -> tuple:
        """(is a tie, decided near a threshold). A curve is a tie when it joins two consecutive
        notes (not grace notes) of the same written step and hugs both noteheads: each end lies
        less than a staff space before and 1.5 after its notehead's facing side, less than 1.2
        staff spaces above or below the head's centre, and beside the head (right of the first,
        left of the second) or level with it (within 0.9 spaces). A slur over the same two
        notes attaches above or below them. On seven rendered training scores (663 ties and
        581 slurs between two notes of the same step) no slur passed the test and 8 ties
        failed it. A measure within 0.1 staff space of a threshold makes the decision close."""
        if a.d != b.d or a.ev.grace or b.ev.grace or a.tie_to or b.tied_from:
            return False, False
        if not self._consecutive(a, b):
            return False, False
        tie, close = True, False
        for nt, p, side in ((a, p0, "left"), (b, p3, "right")):
            x0, y0, x1, y1 = nt.head["box"]
            out = (p[0] - x1 if side == "left" else x0 - p[0]) / space  # > 0: beside the head
            dy = abs(p[1] - (y0 + y1) / 2) / space
            beside, level = out > -0.1, dy < 0.9
            tie = tie and -1 < out < 1.5 and dy < 1.2 and (beside or level)
            # the thresholds that decide this end
            near = [abs(out + 1), abs(out - 1.5)]
            near += [abs(dy - 1.2)] if beside else [abs(dy - 0.9)]
            if not level:
                near.append(abs(out + 0.1))
            close = close or min(near) < 0.1
        return tie, close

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
        tie, close = self._is_tie(a, b, p0, p3, space)
        if close and (a.ev.page, a.src) not in self.tie_choices:
            self.flag(
                "tie",
                f"note {a.src}: a curve near the line between tie and slur, taken as a "
                + ("tie" if tie else "slur"),
                part,
                a.ev.bar,
            )
        if tie:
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
                            if later.e["voice"] == ev.e["voice"]
                            and (later.bar, later.onset) >= (ev.bar, ev.end)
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

    def _explicit_ties(self):
        starts = [self.notes[k] for k, on in self.tie_choices.items() if on and k in self.notes]
        if not starts:
            return False
        voices = {}
        for ev in sorted(self.events, key=_place):
            voices.setdefault((ev.part, ev.e["voice"]), []).extend(ev.notes)
        for nt in sorted(starts, key=lambda n: _place(n.ev)):
            target = next(
                (
                    other
                    for other in voices[nt.ev.part, nt.ev.e["voice"]]
                    if other.ev is not nt.ev
                    and _place(other.ev) >= (nt.ev.bar, nt.ev.end)
                    and nt.d == other.d
                    and (
                        nt.alter == other.alter
                        or (
                            other.printed is None
                            and other.given_alter is None
                            and self._consecutive(nt, other)
                        )
                    )
                ),
                None,
            )
            if target is None:
                nt.tie_to = "unresolved"
                self.flag("tie", f"note {nt.src} is tied to nothing found", nt.ev.part, nt.ev.bar)
                continue
            if target.tied_from is not None:
                target.tied_from.tie_to = None
            nt.tie_to, target.tied_from = target, nt
            target.alter = nt.alter
            self.spans = [
                s
                for s in self.spans
                if not (s["kind"] == "slur" and s["start"] is nt and s["end"] is target)
            ]
        return True

    # ---- alterations --------------------------------------------------------------------------
    def _alterations(self) -> None:
        for p in self.parts:
            fifths = 0
            for b in range(len(self.numbers)):
                m = self.measures[(p["id"], b)]
                keys = [(c[0], c[2]["fifths"]) for c in m["changes"] if c[1] == "key"]
                fifths = next((f for o, f in keys if o == 0), fifths)
                acc = Bar(fifths)
                for onset, group in _written_order(m["events"]):
                    for o, f in keys:
                        if 0 < o <= onset and acc.fifths != f:
                            acc.fifths, acc.memory = f, {}
                    for nt in sorted(group, key=lambda nt: (nt.printed is None, nt.d)):
                        tied = nt.tied_from
                        if tied is not None and nt.printed is not None and nt.printed != tied.alter:
                            self._untie(tied, nt)
                            tied = None
                        if nt.given_alter is not None:
                            nt.alter = nt.given_alter
                            if nt.printed is not None:
                                acc.memory[nt.d] = nt.printed
                        else:
                            nt.alter = acc.alter(nt.d, nt.printed, tied and tied.alter)
                # a key signature printed after the last note holds from the next bar
                fifths = keys[-1][1] if keys else acc.fifths

    def _untie(self, a: Nt, b: Nt) -> None:
        """A tie whose second note prints an accidental the first note does not have joins
        two pitches: kept as a slur, flagged."""
        a.tie_to, b.tied_from = None, None
        self.spans.append({"kind": "slur", "part": a.ev.part, "start": a, "end": b})
        self.flag(
            "tie",
            f"note {b.src} prints an accidental that differs from the note tied to it; "
            "taken as a slur",
            a.ev.part,
            b.ev.bar,
        )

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
        numbers = _ending_numbers(text)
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
                new_page = self.systems[k - 1][0] is not page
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
    def _check_bars(self) -> None:
        """Flag what predicted events can hold and a bar cannot: events of one voice that
        overlap, and a bar longer than its time signature. Both are written as they are."""
        for p in self.parts:
            time = None
            for b in range(len(self.numbers)):
                m = self.measures[(p["id"], b)]
                time = next((v for _, k, v in m["changes"] if k == "time"), time)
                ends: dict = {}
                overlap = False
                for ev in sorted(m["events"], key=lambda ev: ev.onset):
                    if ev.grace:
                        continue
                    v = ev.e["voice"]
                    overlap = overlap or ev.onset < ends.get(v, 0)
                    ends[v] = max(ends.get(v, 0), ev.end)
                if overlap:
                    self.flag("voice", "events of one voice overlap", p["id"], b)
                length = Fraction(time["beats"], time["beat_type"]) if time else None
                longest = max(ends.values(), default=0)
                if length is not None and longest > length and not m["multirest"]:
                    self.flag(
                        "bar length",
                        f"the bar lasts {longest}, its time signature {length}",
                        p["id"],
                        b,
                    )

    def _output(self) -> dict:
        self._check_bars()
        n_bars = len(self.numbers)
        beams = self._beams()
        groups = self._score_parts()
        e_count = n_count = 0
        for b in range(n_bars):
            for p in (p for g in groups for p in g):
                m = self.measures[(p["id"], b)]
                evs = sorted(m["events"], key=lambda ev: (ev.onset, ev.e["voice"], not ev.grace))
                for ev in evs:
                    e_count += 1
                    ev.e["id"] = f"e{e_count}"
                    for nt in sorted(ev.notes, key=_pitch_order):
                        n_count += 1
                        nt.id = f"n{n_count}"
        # a part on two staves: voices of its second staff after those of its first
        offset = {
            g[1]["id"]: max(
                [4]
                + [
                    e.e["voice"]
                    for b in range(n_bars)
                    for e in self.measures[(g[0]["id"], b)]["events"]
                ]
            )
            for g in groups
            if len(g) == 2
        }
        paired = {p["id"] for g in groups if len(g) == 2 for p in g}
        measures = []
        for b in range(n_bars):
            for g in groups:
                events, changes, directions, rests = [], [], [], set()
                for staff, p in enumerate(g, 1):
                    m = self.measures[(p["id"], b)]
                    on = {"staff": staff} if len(g) == 2 else {}
                    for ev in m["events"]:
                        ev.e["notes"] = [_note(nt) for nt in sorted(ev.notes, key=_pitch_order)]
                        ev.e["beams"] = beams.get(ev.id, [])
                        ev.e["staff"] = staff
                        ev.e["voice"] += offset.get(p["id"], 0)
                        if ev.tremolo is not None:  # only on an event that carries the sign
                            ev.e["tremolo"] = dict(ev.tremolo)
                        if ev.notations:
                            ev.e["notations"] = list(ev.notations)
                        events.append(ev.e)
                    changes += [
                        ({"onset": str(o), "kind": k, "value": v}, on) for o, k, v in m["changes"]
                    ]
                    directions += [d | on for d in self.directions.get((p["id"], b), [])]
                    rests.add(m["multirest"])
                # a key or time both staves state is the part's (no staff); a clef is a staff's
                plain = [c for c, _ in changes]
                changes = [
                    c | ({} if c["kind"] != "clef" and plain.count(c) == 2 else on)
                    for k, (c, on) in enumerate(changes)
                    if c["kind"] == "clef" or plain.count(c) == 1 or plain.index(c) == k
                ]
                measures.append(
                    {
                        "part": g[0]["id"],
                        "bar": b,
                        "changes": sorted(
                            changes,
                            key=lambda c: (
                                Fraction(c["onset"]),
                                ("clef", "key", "time").index(c["kind"]),
                                c.get("staff", 1),
                            ),
                        ),
                        "events": sorted(
                            events,
                            key=lambda e: (Fraction(e["onset"]), e["voice"], not e["grace"]),
                        ),
                        "multirest": rests.pop() if len(rests) == 1 else None,
                        "directions": sorted(directions, key=lambda d: Fraction(d["onset"])),
                    }
                )
        spans = []
        for k, s in enumerate(self.spans, 1):
            on = s["kind"] != "slur" and s["part"] in paired
            spans.append(
                {
                    "id": f"s{k}",
                    "kind": s["kind"],
                    "part": self.score_part[s["part"]],
                    "start": _span_end(s["start"]),
                    "end": None if s["end"] is None else _span_end(s["end"]),
                }
                | ({"staff": self.score_staff[s["part"]]} if on else {})
            )
        for f in self.flags:
            f["part"] = self.score_part.get(f["part"], f["part"])
        bars = []
        for b in range(n_bars):
            extra = self.bars.get(b, {"repeat_start": False, "right": None, "break": None})
            bars.append({"index": b, "number": self.numbers[b], **extra})
        return {
            "format": "scorista-score",
            "version": score_version(measures),
            "score": self.score_id,
            "kind": "prediction",
            "producer": PRODUCER,
            "edited_by": [],
            "parts": [
                {"id": g[0]["id"], "name": g[0]["name"] or g[-1]["name"], "staves": len(g)}
                for g in groups
            ],
            "bars": bars,
            "measures": measures,
            "spans": spans,
            "endings": self.endings,
            "flags": self.flags,
        }

    def _score_parts(self) -> list:
        """The score's parts as lists of the rows they are made of: one row, or the two rows
        of a brace pair of the fullest system (a part on two staves)."""
        groups: list = []
        for j, p in enumerate(self.parts):
            if j - 1 in self.template_pairs:
                groups[-1].append(p)
            else:
                groups.append([p])
        for g in groups:
            for staff, p in enumerate(g, 1):
                self.score_part[p["id"]], self.score_staff[p["id"]] = g[0]["id"], staff
        return groups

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


def _listed(value) -> list:
    """A list field of an event, or nothing when it is absent or not a list."""
    return value if isinstance(value, list) else []


def _tremolo(t) -> dict | None:
    """An event's `tremolo` as score.json holds it, or None when it is not one: a type of
    TREMOLO_TYPES and a stroke count MusicXML writes. Whether the two notes of a fingered
    tremolo pair up is the writer's check (an edit can separate them later)."""
    if not isinstance(t, dict) or set(t) != {"type", "strokes"}:
        return None
    lo, hi = TREMOLO_STROKES
    if t["type"] not in TREMOLO_TYPES or not is_int(t["strokes"]) or not lo <= t["strokes"] <= hi:
        return None
    return {"type": t["type"], "strokes": t["strokes"]}


def _end_of(evs: list) -> Fraction:
    return max((ev.end for ev in evs), default=Fraction(0))


def _covered(page: Page, staves: list) -> set:
    """The bar indices the layout gives the cells of some staves (each bar of a multi-bar
    cell); only where every cell carries its index."""
    return {
        cell["bar"]["index"] + i
        for st in staves
        for cid in page.idx.staff_cells.get(st["id"], [])
        for cell in [page.idx.cells[cid]]
        for i in range(cell["bar"]["count"])
    }


TREBLE = {"sign": "G", "line": 2, "octave": 0}


def _new_part_id(ids: list, k: int | None = None) -> str:
    k = k or len(ids) + 1
    while f"P{k}" in ids:
        k += 1
    return f"P{k}"


def _ending_numbers(text: str) -> list:
    """The passes a volta bracket's printed text names, from 1: "1.", "1, 2.", "1-3" (a range
    with a hyphen or a dash)."""
    out = []
    for a, b in re.findall(r"(\d+)\.?(?:\s*[-\u2013\u2014]\s*(\d+))?", text):
        lo, hi = int(a), int(b or a)
        out += [n for n in range(lo, hi + 1) if n > 0 and n not in out]
    return out


def _written_order(events: list) -> list:
    """(onset, notes) groups of a bar in the order they are read: by onset; at one onset the
    grace notes first, one at a time from left to right, then the other notes together (an
    accidental printed at one onset holds for every voice there)."""
    order = sorted(
        enumerate(events),
        key=lambda t: (t[1].onset, not t[1].grace, t[1].x if t[1].x is not None else 0, t[0]),
    )
    groups: list = []
    for _, ev in order:
        if not ev.grace and groups and groups[-1][0] == (ev.onset, False):
            groups[-1][1].extend(ev.notes)
        else:
            groups.append([(ev.onset, ev.grace), list(ev.notes)])
    return [(key[0], notes) for key, notes in groups]


def _fit(a: Nt | None, b: Nt | None) -> tuple:
    """How well a curve leaving a system at note a continues to note b on the next: same
    written step, same voice, no clash of printed accidentals; 0 is better on each."""
    if a is None or b is None:
        return (1, 1, 1)
    clash = a.printed is not None and b.printed is not None and a.printed != b.printed
    return (int(a.d != b.d), int(a.ev.e["voice"] != b.ev.e["voice"]), int(clash))


def _head_dy(nt: Nt, p) -> float:
    return abs((nt.head["box"][1] + nt.head["box"][3]) / 2 - p[1])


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
