"""Comparison of two readings of the same music, one unit at a time, and `compare_events`.

A unit is what both sides agree to be the same stretch of music: one cell (one staff in one
bar) for events.json, one part in one bar for MusicXML (`scorista.eval.musicxml`). Inside a
unit both sides are lists of events in one plain form (`event`): kind, onset and duration as
exact fractions of a whole note, voice, staff, grace flag, notes and articulations. Ids,
voice numbers (up to a consistent renaming within the unit) and hidden events play no part.

Matching inside a unit, notes first:

1. A note is found when the other side has a note with the same sounding pitch (MIDI
   number), onset, duration and grace flag. These pairs are the true positives of the note
   precision, recall and F1. A found note whose spelling differs (E sharp against F) counts
   as `spelling`; one whose tie start or printed accidental differs counts as `tie` or
   `accidental display`.
2. Of the notes left over, pairs with the same onset, duration and grace flag are pitch
   errors: `octave` (same letter and alteration, another octave), `alter` (same letter and
   octave, another sharp, flat or natural), else `pitch` (another letter: the note sits on
   another line or space of the staff).
3. Then pairs with the same pitch, onset and grace flag: `duration`.
4. Then pairs with the same pitch, duration and grace flag, the nearest onset first: `onset`.
5. Then pairs with the same pitch, onset and duration: `grace`.
6. What is left is `missing note` (expected, not found) or `extra note` (found, not expected).

Rests are matched the same way on onset and duration: `duration`, `onset`, `missing rest`,
`extra rest`. Over all pairs of events, voices are mapped one to one by the most pairs; a
paired event in another voice than the mapped one counts once as `voice`. An expected chord
whose notes were found in two or more events, or a found event that joins notes of two or more
expected events, counts once as `chord`. Paired events with other articulations count once as
`articulation`. A unit is exact when nothing differs; it is exact on notes when every note is
found and nothing is extra (the true positives alone).

Events read from marks may give a staff position instead of a pitch; `compare_unit(...,
by_position=True)` then uses the position wherever the rules above say pitch, `pitch` means
another line or space, `octave` a position off by a multiple of seven, and `alter` and
`spelling` do not occur.
"""

from __future__ import annotations

import copy
from collections import Counter, defaultdict
from fractions import Fraction

SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
EVENT_FIELDS = {"id", "kind", "onset", "duration", "voice", "grace", "visible", "notes"}
EVENT_FIELDS |= {"articulations"}
NOTE_FIELDS = {"id", "step", "alter", "octave", "tie", "position", "accidental"}
UNKNOWN = "not given"  # a side that does not state printed accidentals
ACCIDENTALS = {
    "accidental.sharp": "sharp",
    "accidental.flat": "flat",
    "accidental.natural": "natural",
    "accidental.doublesharp": "double-sharp",
    "accidental.doubleflat": "flat-flat",
}
IGNORED_EVENTS = (
    "ids of events and notes",
    "voice numbers, up to a consistent renaming within a cell",
    "hidden events (`visible` false), which no reader can see",
    "the order of events and of the notes of a chord",
    "fields that events.json version 1 does not define (listed in `fields_not_compared`)",
)


def event(
    kind, onset, duration, voice, notes, *, staff=1, grace=False, articulations=(), sound=None
):
    """The plain form of an event; `notes` holds dicts with `step`, `alter`, `octave`, `tie`
    and `accidental` (the printed accidental, or None when not compared)."""
    return {
        "kind": kind,
        "onset": Fraction(onset),
        "duration": Fraction(duration),
        "voice": str(voice),
        "staff": staff,
        "grace": bool(grace),
        "notes": list(notes),
        "articulations": tuple(sorted(articulations)),
        "sound": sound,  # the heard duration where it differs from the notated one, else None
    }


def midi(n) -> int:
    return 12 * (n["octave"] + 1) + SEMITONES[n["step"]] + n["alter"]


def show_note(e, n) -> str:
    if n["step"] is None:
        name = f"pos{n['position']:+d}" if n.get("position") is not None else "?"
    else:
        alter = {-2: "bb", -1: "b", 0: "", 1: "#", 2: "x"}.get(n["alter"], f"({n['alter']})")
        name = f"{n['step']}{alter}{n['octave']}"
    grace = " grace" if e["grace"] else ""
    return f"{name} @{e['onset']} {e['duration']} v{e['voice']}{grace}"


def show_event(e) -> str:
    if e["kind"] == "rest":
        return f"rest @{e['onset']} {e['duration']} v{e['voice']}"
    return "+".join(show_note(e, n).split(" @")[0] for n in e["notes"]) + (
        f" @{e['onset']} {e['duration']} v{e['voice']}"
    )


class UnitResult:
    """Counts and differences of one unit. `differences` is a list of dicts with `kind`,
    `staff`, `expected` and `got` (readable text, empty when one side has nothing)."""

    def __init__(self):
        self.notes_expected = self.notes_got = self.notes_found = 0
        self.rests_expected = self.rests_got = self.rests_found = 0
        self.differences: list = []

    @property
    def exact(self) -> bool:
        return not self.differences

    @property
    def exact_notes(self) -> bool:
        return self.notes_found == self.notes_expected == self.notes_got

    def add(self, kind, staff, expected="", got=""):
        self.differences.append({"kind": kind, "staff": staff, "expected": expected, "got": got})


def compare_unit(expected: list, got: list, by_position: bool = False) -> UnitResult:
    """Match the events of one unit; see the module docstring. With `by_position` notes are
    matched on their staff position instead of their sound (events read from marks, before
    the clef and key give them a pitch)."""
    r = UnitResult()
    pitch = (lambda n: n["position"]) if by_position else midi

    def key_pitch(n):  # a note without a position matches nothing
        p = pitch(n)
        return p if p is not None else ("unplaced", id(n))

    exp_notes = [(i, n) for i, e in enumerate(expected) if e["kind"] == "note" for n in e["notes"]]
    got_notes = [(j, n) for j, e in enumerate(got) if e["kind"] == "note" for n in e["notes"]]
    r.notes_expected, r.notes_got = len(exp_notes), len(got_notes)
    pairs = []  # (expected event index, got event index)
    vmap = _voice_map(expected, got, key_pitch)

    def other_voice(x, y):
        e, f = expected[x[0]], got[y[0]]
        return vmap.get((e["staff"], e["voice"])) != (f["staff"], f["voice"])

    def ev(side, item):
        return (expected if side == 0 else got)[item[0]]

    left_e, left_g = list(range(len(exp_notes))), list(range(len(got_notes)))

    def match(key, order=None, report=None):
        groups = defaultdict(list)
        for k in left_g:
            groups[key(1, got_notes[k])].append(k)
        for a in list(left_e):
            cands = groups.get(key(0, exp_notes[a]))
            if not cands:
                continue
            ea, na = exp_notes[a][0], exp_notes[a][1]
            b = min(cands, key=lambda k: order(exp_notes[a], got_notes[k])) if order else cands[0]
            cands.remove(b)
            left_e.remove(a)
            left_g.remove(b)
            pairs.append((ea, got_notes[b][0]))
            if report:
                report(expected[ea], na, got[got_notes[b][0]], got_notes[b][1])

    def spelled(n):
        return (n["step"], n["alter"], n["octave"])

    def found(e, n, f, m):
        r.notes_found += 1
        a, b = show_note(e, n), show_note(f, m)
        if not by_position and spelled(n) != spelled(m):
            r.add("spelling", e["staff"], a, b)
        if n["tie"] != m["tie"]:
            r.add("tie", e["staff"], f"{a} tie {n['tie']}", f"{b} tie {m['tie']}")
        stops = n.get("tie_stop"), m.get("tie_stop")
        if None not in stops and stops[0] != stops[1]:
            r.add("tie", e["staff"], f"{a} tie stop {stops[0]}", f"{b} tie stop {stops[1]}")
        if n["accidental"] != m["accidental"] and UNKNOWN not in (n["accidental"], m["accidental"]):
            r.add(
                "accidental display", e["staff"], f"{a} {n['accidental']}", f"{b} {m['accidental']}"
            )

    def pitch_error(e, n, f, m):
        if by_position:
            a, b = n["position"], m["position"]
            kind = "octave" if None not in (a, b) and (a - b) % 7 == 0 else "pitch"
        elif (n["step"], n["alter"]) == (m["step"], m["alter"]):
            kind = "octave"
        elif (n["step"], n["octave"]) == (m["step"], m["octave"]):
            kind = "alter"
        else:
            kind = "pitch"
        r.add(kind, e["staff"], show_note(e, n), show_note(f, m))

    def other(kind):
        return lambda e, n, f, m: r.add(kind, e["staff"], show_note(e, n), show_note(f, m))

    def k_found(side, item):
        e = ev(side, item)
        return (key_pitch(item[1]), e["onset"], e["duration"], e["grace"])

    def same_spelling_first(x, y):
        return (spelled(x[1]) != spelled(y[1]), x[1]["tie"] != y[1]["tie"], other_voice(x, y))

    match(k_found, same_spelling_first, found)
    match(
        lambda s, it: (ev(s, it)["onset"], ev(s, it)["duration"], ev(s, it)["grace"]),
        lambda x, y: (_distance(pitch(x[1]), pitch(y[1])), other_voice(x, y)),
        pitch_error,
    )
    match(
        lambda s, it: (key_pitch(it[1]), ev(s, it)["onset"], ev(s, it)["grace"]),
        None,
        other("duration"),
    )
    match(
        lambda s, it: (key_pitch(it[1]), ev(s, it)["duration"], ev(s, it)["grace"]),
        lambda x, y: abs(expected[x[0]]["onset"] - got[y[0]]["onset"]),
        other("onset"),
    )
    match(
        lambda s, it: (key_pitch(it[1]), ev(s, it)["onset"], ev(s, it)["duration"]),
        None,
        other("grace"),
    )
    for a in left_e:
        e, n = expected[exp_notes[a][0]], exp_notes[a][1]
        r.add("missing note", e["staff"], show_note(e, n), "")
    for b in left_g:
        f, m = got[got_notes[b][0]], got_notes[b][1]
        r.add("extra note", f["staff"], "", show_note(f, m))

    _match_rests(expected, got, r, pairs, vmap)
    _events(expected, got, r, pairs)
    return r


def _distance(a, b) -> int:
    """How far apart two pitches (or positions) are; an unknown one is far from all."""
    return abs(a - b) if a is not None and b is not None else 1000


def _event_keys(events, pitch):
    keys = defaultdict(set)
    for i, e in enumerate(events):
        if e["kind"] == "rest":
            keys[("rest", e["onset"], e["duration"])].add(i)
        for n in e["notes"]:
            keys[(pitch(n), e["onset"], e["duration"], e["grace"])].add(i)
    return keys


def _one_to_one(votes: Counter) -> dict:
    vmap, used = {}, set()
    for (a, b), _ in sorted(votes.items(), key=lambda kv: (-kv[1], kv[0])):
        if a not in vmap and b not in used:
            vmap[a] = b
            used.add(b)
    return vmap


def _voice_map(expected, got, pitch) -> dict:
    """(staff, voice) of the expected events -> (staff, voice) of the found ones, voted by the
    events whose notes or rest occur exactly once on each side."""
    ke, kg = _event_keys(expected, pitch), _event_keys(got, pitch)
    pairs = {
        (next(iter(ke[k])), next(iter(kg[k])))
        for k in ke.keys() & kg.keys()
        if len(ke[k]) == len(kg[k]) == 1
    }
    return _one_to_one(
        Counter(
            ((expected[i]["staff"], expected[i]["voice"]), (got[j]["staff"], got[j]["voice"]))
            for i, j in pairs
            if expected[i]["staff"] == got[j]["staff"]  # voices are renamed within a staff
        )
    )


def _match_rests(expected, got, r, pairs, vmap):
    def other_voice(i, j):
        e, f = expected[i], got[j]
        return vmap.get((e["staff"], e["voice"])) != (f["staff"], f["voice"])

    left_e = [i for i, e in enumerate(expected) if e["kind"] == "rest"]
    left_g = [j for j, e in enumerate(got) if e["kind"] == "rest"]
    r.rests_expected, r.rests_got = len(left_e), len(left_g)
    for key, kind in (
        (lambda e: (e["onset"], e["duration"]), None),
        (lambda e: e["onset"], "duration"),
        (lambda e: e["duration"], "onset"),
    ):
        for i in list(left_e):
            cands = [j for j in left_g if key(got[j]) == key(expected[i])]
            if not cands:
                continue
            j = min(cands, key=lambda j: other_voice(i, j))
            left_e.remove(i)
            left_g.remove(j)
            pairs.append((i, j))
            if kind is None:
                r.rests_found += 1
            else:
                r.add(kind, expected[i]["staff"], show_event(expected[i]), show_event(got[j]))
    for i in left_e:
        r.add("missing rest", expected[i]["staff"], show_event(expected[i]), "")
    for j in left_g:
        r.add("extra rest", got[j]["staff"], "", show_event(got[j]))


def _events(expected, got, r, pairs):
    """Voice, chord and articulation differences over the paired events."""
    by_exp, by_got = defaultdict(Counter), defaultdict(Counter)
    for i, j in pairs:
        by_exp[i][j] += 1
        by_got[j][i] += 1
    main = {i: c.most_common(1)[0][0] for i, c in by_exp.items()}  # expected -> got event
    for i, c in sorted(by_exp.items()):
        if len(c) > 1:
            parts = " | ".join(show_event(got[j]) for j in sorted(c))
            r.add("chord", expected[i]["staff"], show_event(expected[i]), f"split: {parts}")
    for j, c in sorted(by_got.items()):
        if len(c) > 1:
            parts = " | ".join(show_event(expected[i]) for i in sorted(c))
            r.add("chord", got[j]["staff"], f"separate: {parts}", show_event(got[j]))
    votes = Counter(
        ((expected[i]["staff"], expected[i]["voice"]), (got[j]["staff"], got[j]["voice"]))
        for i, j in main.items()
        if expected[i]["staff"] == got[j]["staff"]
    )
    vmap = _one_to_one(votes)
    for i, j in sorted(main.items()):
        e, f = expected[i], got[j]
        if e["staff"] != f["staff"]:
            r.add("staff", e["staff"], show_event(e), f"{show_event(f)} on staff {f['staff']}")
        elif vmap.get((e["staff"], e["voice"])) != (f["staff"], f["voice"]):
            r.add("voice", e["staff"], show_event(e), show_event(f))
        if e["sound"] != f["sound"]:
            r.add(
                "sounding duration",
                e["staff"],
                f"{show_event(e)} heard {e['sound'] or e['duration']}",
                f"{show_event(f)} heard {f['sound'] or f['duration']}",
            )
        if e["articulations"] != f["articulations"]:
            r.add(
                "articulation",
                e["staff"],
                f"{show_event(e)} {list(e['articulations'])}",
                f"{show_event(f)} {list(f['articulations'])}",
            )


def prf(found: int, expected: int, got: int) -> dict:
    p = found / got if got else (1.0 if not expected else 0.0)
    rc = found / expected if expected else (1.0 if not got else 0.0)
    f1 = 2 * p * rc / (p + rc) if p + rc else 0.0
    return {
        "expected": expected,
        "got": got,
        "found": found,
        "precision": p,
        "recall": rc,
        "f1": f1,
    }


# ---- events.json ---------------------------------------------------------------------------


def events_of_cell(cell: dict, unknown: set) -> list:
    """The visible events of one cell of events.json in plain form; fields this module does
    not compare are added to `unknown`."""
    unknown.update(f"cell.{k}" for k in set(cell) - {"cell", "events"})
    out = []
    for e in cell["events"]:
        unknown.update(f"event.{k}" for k in set(e) - EVENT_FIELDS)
        for n in e["notes"]:
            unknown.update(f"note.{k}" for k in set(n) - NOTE_FIELDS)
        if not e["visible"]:
            continue
        notes = [
            {k: n[k] for k in ("step", "alter", "octave", "tie")}
            | {"position": n.get("position"), "accidental": n.get("accidental", UNKNOWN)}
            for n in e["notes"]
        ]
        out.append(
            event(
                e["kind"],
                e["onset"],
                e["duration"],
                e["voice"],
                notes,
                grace=e["grace"],
                articulations=_components(e["articulations"]),
            )
        )
    return out


def check_events(obj) -> list:
    """What makes `obj` unreadable as the events of a page for `compare_events` (shape and
    types only; a full check is `scorista.formats`). Empty when it can be compared."""
    if not isinstance(obj, dict) or not isinstance(obj.get("cells"), list):
        return ["not an events object with a list of cells"]
    out = []
    for c in obj["cells"]:
        if not isinstance(c, dict) or not isinstance(c.get("cell"), str):
            out.append(f"a cell without an id: {str(c)[:60]}")
            continue
        for e in c.get("events") if isinstance(c.get("events"), list) else [None]:
            out += [f"cell {c['cell']}: {p}" for p in _event_problems(e)]
    return out


def _event_problems(e) -> list:
    if not isinstance(e, dict):
        return [f"an event that is not an object: {str(e)[:60]}"]
    out = []
    try:
        if e["kind"] not in ("note", "rest") or Fraction(e["duration"]) <= 0:
            out.append(f"event {e.get('id')}: kind {e['kind']!r}, duration {e['duration']!r}")
        Fraction(e["onset"])
        int(e["voice"])
        if not all(isinstance(e[k], bool) for k in ("grace", "visible")):
            out.append(f"event {e.get('id')}: grace or visible not true or false")
        if not isinstance(e["articulations"], list) or not isinstance(e["notes"], list):
            out.append(f"event {e.get('id')}: notes or articulations not a list")
            return out
        for n in e["notes"]:
            if n["step"] is not None and n["step"] not in SEMITONES:
                out.append(f"event {e.get('id')}: step {n['step']!r}")
            if n["step"] is not None:
                int(n["octave"]) + Fraction(n["alter"])
            if not isinstance(n["tie"], bool):
                out.append(f"event {e.get('id')}: tie not true or false")
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as err:
        out.append(f"event {e.get('id')}: {type(err).__name__}: {err}")
    return out


def with_marks(events: dict, symbols: dict, truth: dict) -> dict:
    """Ground-truth events as their marks show them, from truth.json: per note the staff
    position of its notehead (`position_from_pitch`) and the printed accidental linked to it
    (`accidental`: a MusicXML name, or None); per event only the articulations whose glyphs
    are on the page (`DRAWN`; the renderer draws none for some, such as
    `other-articulation`). The expected side of `compare_events` for events read from marks.
    A note without a notehead mark gets position None. Returns (events, the number of
    articulations dropped)."""
    marks = {m["id"]: m for m in symbols["marks"]}
    position, accidental, linked = {}, {}, defaultdict(set)
    for mid, row in truth["marks"].items():
        cls = marks[mid]["cls"].removesuffix(".small")
        for target in row["events"]:
            linked[target].add(cls)
            if cls.startswith("notehead."):
                position[target] = row["position_from_pitch"]
            elif cls.startswith("accidental."):
                accidental[target] = ACCIDENTALS.get(cls, cls)
    in_cell = defaultdict(set)  # breath marks and caesuras are linked to no event
    for m in symbols["marks"]:
        in_cell[m["cell"]].add(m["cls"].removesuffix(".small"))
    out, dropped = copy.deepcopy(events), 0
    for cell in out["cells"]:
        for e in cell["events"]:
            seen = linked[e["id"]] | in_cell[cell["cell"]] & UNLINKED
            wanted = _components(e["articulations"])
            kept = [a for a in wanted if a in DRAWN and seen & set(DRAWN[a])]
            dropped += len(wanted) - len(kept)
            e["articulations"] = kept
            for n in e["notes"]:
                n["position"] = position.get(n["id"])
                n["accidental"] = accidental.get(n["id"])
    return out, dropped


# MusicXML articulation name -> the mark classes that draw it (vocabulary glyph-1); a name
# drawn with several glyphs is compared glyph by glyph (COMPONENTS)
DRAWN = {
    "staccato": ("artic.staccato",),
    "accent": ("artic.accent",),
    "tenuto": ("artic.tenuto",),
    "staccatissimo": ("artic.wedge.above", "artic.wedge.below"),
    "strong-accent": ("artic.marcato.above",),
    "soft-accent": ("artic.softaccent",),
    "harmonic": ("artic.harmonic",),
    "open-string": ("artic.open",),
    "down-bow": ("artic.bow.down",),
    "up-bow": ("artic.bow.up",),
    "breath-mark": ("breath.comma",),
    "caesura": ("caesura",),
}
COMPONENTS = {"detached-legato": ("staccato", "tenuto")}
UNLINKED = {"breath.comma", "caesura"}


def _components(names) -> list:
    return sorted(c for a in names for c in COMPONENTS.get(a, (a,)))


def compare_events(expected: dict, got: dict, by_position: bool | None = None) -> dict:
    """Compare two events.json contents of the same page, cell by cell (cells by id).

    Notes are matched on staff position when `by_position` is true, or when it is None and some
    found note has no pitch (step null: events read from marks before the clef and key are
    applied); else on sound as in `compare_musicxml`. On position the expected events must
    carry positions (`with_marks`); `pitch` then means another line or space, `octave` a
    position off by a multiple of seven. Printed accidentals are compared where both sides
    state them.

    Returns a report: `cells` (expected, got, exact, exact share, exact on notes), `notes`
    (precision, recall, F1 over notes, see `compare_unit`), `rests`, `differences` (count per
    kind), `per_cell` (cell id -> exact, exact on notes, counts per kind), `mismatches` (every
    difference with its cell), `matched_on` (`"pitch"` or `"position"`), `fields_not_compared`
    and `ignored`. A cell present on one side only counts as `missing cell` or `extra cell`,
    and its notes as missing or extra."""
    unknown: set = set()
    exp = {c["cell"]: events_of_cell(c, unknown) for c in expected["cells"]}
    gt = {c["cell"]: events_of_cell(c, unknown) for c in got["cells"]}
    if by_position is None:
        by_position = any(n["step"] is None for es in gt.values() for e in es for n in e["notes"])
    problems, unscorable = [], 0
    if by_position:
        unplaced = sum(n["position"] is None for es in exp.values() for e in es for n in e["notes"])
        if unplaced == sum(len(e["notes"]) for es in exp.values() for e in es) and unplaced:
            raise ValueError(
                "the found events have no pitches and the expected ones no staff "
                "positions: give the expected side through with_marks"
            )
        if unplaced:  # no notehead to place them: left out of the comparison, and said
            unscorable = unplaced
            problems.append(f"{unplaced} expected notes without a staff position, not scored")
            for cell, es in exp.items():
                for e in es:
                    e["notes"] = [n for n in e["notes"] if n["position"] is not None]
                exp[cell] = [e for e in es if e["kind"] == "rest" or e["notes"]]
    totals = UnitResult()
    per_cell, mismatches = {}, []
    exact = exact_notes = 0
    order = list(exp) + [c for c in gt if c not in exp]
    for cell in order:
        res = compare_unit(exp.get(cell, []), gt.get(cell, []), by_position)
        if cell not in gt:
            res.add("missing cell", 1, f"{len(exp[cell])} events", "")
        elif cell not in exp:
            res.add("extra cell", 1, "", f"{len(gt[cell])} events")
        for k in ("notes_expected", "notes_got", "notes_found"):
            setattr(totals, k, getattr(totals, k) + getattr(res, k))
        for k in ("rests_expected", "rests_got", "rests_found"):
            setattr(totals, k, getattr(totals, k) + getattr(res, k))
        if cell in exp:
            exact += res.exact
            exact_notes += res.exact_notes
        per_cell[cell] = {
            "exact": res.exact,
            "exact_notes": res.exact_notes,
            "differences": dict(Counter(d["kind"] for d in res.differences)),
        }
        mismatches += [
            {"cell": cell, **{k: v for k, v in d.items() if k != "staff"}} for d in res.differences
        ]
    n = len(exp)
    return {
        "cells": {
            "expected": n,
            "got": len(gt),
            "exact": exact,
            "exact_share": exact / n if n else 1.0,
            "exact_notes": exact_notes,
            "exact_notes_share": exact_notes / n if n else 1.0,
        },
        "notes": prf(totals.notes_found, totals.notes_expected, totals.notes_got),
        "rests": prf(totals.rests_found, totals.rests_expected, totals.rests_got),
        "differences": dict(Counter(m["kind"] for m in mismatches)),
        "per_cell": per_cell,
        "mismatches": mismatches,
        "matched_on": "position" if by_position else "pitch",
        "unscorable": unscorable,
        "problems": problems,
        "fields_not_compared": sorted(unknown),
        "ignored": list(IGNORED_EVENTS),
    }
