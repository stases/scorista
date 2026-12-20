"""Proposals for one shown part-bar. A duplicate note can be corrected independently
of the bar length. The other proposals concern rhythm.

A rhythm proposal is offered only when the bar is one staff and one voice that nobody has corrected,
its meter is known, and exactly one of these readings fills it:

- notes read as half notes inside a beam whose outer notes are equal beamed values;
- a tuplet number 2 without bracket or beam in a simple meter (an orchestral "a 2", say),
  alone or together with one uncertain notehead read as filled instead of open or back;
- one uncertain notehead on a line read as filled instead of open, or back;
- a beamed group whose uncertain beam was counted one level too few or too many.

Anything else returns no proposal, and so does a bar that two readings would fill. Nothing here
changes the reading or the history: the window applies the returned operations as one command.
"""

from collections import Counter
from fractions import Fraction

from scorista.checks import LOW_SCORE, REVIEW_SCORES
from scorista.formats.schema import NOTE_TYPES, family
from scorista.service.project import ProjectError

from . import score as engine
from .evidence import single_copy
from .operations import OPS, TYPES

# fields of an edit that leave the rhythm and the ink as the model read them
BENIGN = {"pitch", "accidental", "articulations", "tie", "fermata"}
WEAK = {"weak_notehead", "weak_beam", "low_score"}
# a stemmed head without beam or flag: its class decides between these two values
HEAD_TYPE = {"notehead.black": "quarter", "notehead.half": "half"}
BEAMED = ("eighth", "16th", "32nd", "64th")
PLURAL = {
    "half": "half notes",
    "quarter": "quarter notes",
    "eighth": "eighths",
    "16th": "16ths",
    "32nd": "32nds",
    "64th": "64ths",
}
SINGULAR = {"half": "a half note", "quarter": "a quarter note"}
EDGES = {"double", "final", "repeat_start", "repeat_end", "repeat_both"}


def suggestions(view, cells):
    """One proposal {label, reason, ops} or an empty list when the evidence is ambiguous."""
    try:
        option = single_copy(view, cells) or _rhythm(view, cells)
    except (ProjectError, LookupError, StopIteration, TypeError, ValueError, ZeroDivisionError):
        return []
    if not option or not all(OPS[op["op"]](op, "suggestion", []) for op in option["ops"]):
        return []
    return [option]


def _rhythm(view, cells):
    bar = _bar(view, cells)
    if bar is None:
        return None
    together = _together(view, bar) if bar.tuplets else []
    found = list(together)
    if not bar.possible_pickup:
        local = _beamed_halves(bar) + _duplet(bar) + _head_swaps(bar) + _beam_levels(bar)
        for item in local:
            if not item or not any(p and p["ops"] == item["ops"] for p in together):
                found.append(item)
    return found[0] if len(found) == 1 else None


def _value(kind, dots, tuplet=None):
    if kind not in NOTE_TYPES:
        return None
    value = Fraction(2, 2 ** NOTE_TYPES.index(kind)) * (2 - Fraction(1, 2**dots))
    return value * Fraction(tuplet["normal"], tuplet["actual"]) if tuplet else value


class _Bar:
    """The facts of one single-voice bar that the rules read. Built once, never changed."""

    def __init__(self, info, reading, rows, total, expected, meter, possible_pickup):
        self.info = info
        pid, cid = info["page"], info["cell"]
        self.pid, self.reading, self.cid = pid, reading, cid
        self.possible_pickup = possible_pickup
        self.rows, self.total, self.expected, self.meter = rows, total, expected, meter
        self.marks = reading.marks
        findings = [
            f for f in (reading.files.get("flags") or {}).get("flags", []) if f.get("cell") == cid
        ]
        self.named = {m for f in findings for m in f.get("marks", [])}
        self.weak = {m for f in findings if f["kind"] in WEAK for m in f.get("marks", [])}
        self.tuplets = any(row["event"].get("tuplet") for row in rows)

    @property
    def time(self):
        return f"{self.meter['beats']}/{self.meter['beat_type']}"

    def doubtful(self, mark, limit):
        score = mark.get("score")
        return mark["id"] in self.weak or (score is not None and score <= limit)

    def fits(self, changes, total=None):
        """Whether the bar adds up once each (row, type) change is made."""
        total = self.total if total is None else total
        for row, kind in changes:
            total += _value(kind, row["dots"]) - row["duration"]
        return total == self.expected

    def proposal(self, label, reason, changes, delete=None):
        ops = [dict(op="mark.delete", page=self.pid, target=delete)] if delete else []
        for row, kind in changes:
            if row["key"] is None:
                return None  # a fitting reading that cannot be written: no proposal at all
            ops.append(
                dict(
                    op="event.duration",
                    page=self.pid,
                    target=row["key"],
                    value=dict(type=kind, dots=row["dots"]),
                )
            )
        return dict(label=label, reason=reason, ops=ops)


def _bar(view, cells):
    if len(cells) != 1:
        return None
    shown = cells[0]
    info = next(
        (c for c in view.cells if c["page"] == shown["page"] and c["cell"] == shown["cell"]),
        None,
    )
    if info is None or info["bars"] != 1:
        return None
    part, index, staff = info["part"], info["bar"], info["staff"]
    if len(view.bar_cells(part, index)) != 1:
        return None  # two staves, or a bar split across systems
    pid, cid = info["page"], info["cell"]
    r = view.reading(pid)
    entry = r.cells.get(cid)
    if not entry or not entry["events"]:
        return None
    events = sorted(entry["events"], key=lambda e: Fraction(e["onset"]))
    if any(
        e["grace"]
        or e.get("tremolo")
        or e.get("whole_bars")
        or not e.get("visible", True)
        or e["voice"] != events[0]["voice"]
        for e in events
    ):
        return None
    if not _untouched(view, r, pid, cid, events):
        return None
    clock = Fraction(0)
    for e in events:
        duration = Fraction(e["duration"])
        if Fraction(e["onset"]) != clock or duration <= 0:
            return None
        if _value(e.get("type"), e.get("dots", 0), e.get("tuplet")) != duration:
            return None  # a value the printed type does not give: not ours to judge
        clock += duration
    words, _ = engine.helpers().bar_duration(view.stitched(), part, index, staff)
    if words["expected"] is None or words["meter"] is None:
        return None
    expected = Fraction(words["expected"])
    if Fraction(words["total"]) != clock or clock == expected:
        return None
    if entry.get("length") is not None and Fraction(entry["length"]) != expected:
        return None  # the page reads this bar as shorter or longer than its meter
    possible_pickup = clock < expected and (
        index in (0, len(view.bars) - 1) or _section_edge(r, cid)
    )
    rows = []
    number = 0
    for n, e in enumerate(events, 1):
        number += e["kind"] == "note"
        links = r.links.get(e["id"], {})
        ids = [i for i in e.get("marks", links.get("marks", [])) if i in r.marks]
        heads = [
            r.marks.get(note.get("head") or r.links.get(note["id"], {}).get("head"))
            for note in e["notes"]
        ]
        rows.append(
            dict(
                n=n,
                number=number,
                event=e,
                key=r.event_keys.get(e["id"]),
                type=e["type"],
                dots=e.get("dots", 0),
                duration=Fraction(e["duration"]),
                heads=heads if heads and all(heads) else [],
                strokes=frozenset(i for i in ids if r.marks[i]["cls"] == "beam"),
                flagged=any(family(r.marks[i]["cls"]) == "flag" for i in ids),
                numbers=[r.marks[i] for i in ids if family(r.marks[i]["cls"]) == "tuplet"],
            )
        )
    return _Bar(info, r, rows, clock, expected, words["meter"], possible_pickup)


def _untouched(view, r, pid, cid, events):
    """Nobody changed this bar's rhythm, its notes or its ink (a pitch may have changed)."""
    for e in events:
        ids = [e["id"], *(n["id"] for n in e["notes"])]
        if any(i in r.created or r.fields.get(i, set()) - BENIGN for i in ids):
            return False
    if cid not in r.edited:
        return True
    # A removed event leaves no surviving id for the field checks above.
    # An intentional gap is no reason to lengthen a different note.
    original = next(row["events"] for row in r.origin["cells"] if row["cell"] == cid)
    if len(original) != len(events):
        return False
    before = [m for m in view.base[pid]["symbols"]["marks"] if m["cell"] == cid]
    now = {m["id"]: m for m in r.marks.values() if m["cell"] == cid}
    return len(before) == len(now) and all(now.get(m["id"]) == m for m in before)


def _section_edge(r, cid):
    cell = r.idx.cells[cid]
    kinds = {(r.idx.barlines.get(cell[side]) or {}).get("kind") for side in ("left", "right")}
    return bool(kinds & EDGES)


def _shape(row):
    classes = {h["cls"] for h in row["heads"]}
    return classes.pop() if len(classes) == 1 else None


def _groups(rows):
    """Notes joined by shared beam strokes, each group in bar order."""
    groups = []
    for row in rows:
        if not row["strokes"]:
            continue
        joined = [g for g in groups if any(row["strokes"] & other["strokes"] for other in g)]
        groups = [g for g in groups if all(g is not j for j in joined)]
        groups.append([x for g in joined for x in g] + [row])
    return [sorted(g, key=lambda row: row["n"]) for g in groups]


def _plain(row):
    e = row["event"]
    return e["kind"] == "note" and not row["flagged"] and not row["dots"] and not e.get("tuplet")


def _beam_of(group):
    """The beam strokes every note of the group shares, or None when they differ."""
    strokes = group[0]["strokes"]
    return strokes if len(group) > 1 and all(row["strokes"] == strokes for row in group) else None


def _notes(rows):
    ns = [row["number"] for row in rows]
    if len(ns) == 1:
        return f"note {ns[0]}"
    if len(ns) > 2 and ns == list(range(ns[0], ns[-1] + 1)):
        return f"notes {ns[0]}–{ns[-1]}"
    return "notes " + ", ".join(map(str, ns[:-1])) + f" and {ns[-1]}"


def _cap(text):
    return text[:1].upper() + text[1:]


# ---- the readings ---------------------------------------------------------------------------
def _beamed_halves(bar):
    """Open heads between filled ones on one beam: the beam gives the value, not the head."""
    if bar.tuplets:
        return []
    changes = []
    for group in _groups(bar.rows):
        if _beam_of(group) is None or not all(_plain(row) for row in group):
            continue
        refs = [row for row in group if _shape(row) == "notehead.black"]
        odd = [row for row in group if _shape(row) == "notehead.half" and row["type"] == "half"]
        kinds = {row["type"] for row in refs}
        if (
            not odd
            or len(refs) + len(odd) != len(group)
            or len(kinds) != 1
            or not kinds <= set(BEAMED)
            or group[0] not in refs
            or group[-1] not in refs
        ):
            continue
        (kind,) = kinds
        changes += [(row, kind) for row in odd]
    if not changes or not bar.fits(changes):
        return []
    rows = [row for row, _ in changes]
    kind = changes[0][1] if len({k for _, k in changes}) == 1 else None
    if kind is None:
        return [None]  # two beams of different values: too much to say in one line
    length = PLURAL[kind]
    label = f"{_cap(_notes(rows))} as {length}"
    if any(row["n"] != row["number"] for row in rows):
        label = f"Use {length} inside the beam"
    return [
        bar.proposal(
            label,
            f"The notes at both ends of the beam are {length}. "
            f"Giving the middle notes the same value fills {bar.time}.",
            changes,
        )
    ]


def _swaps(bar):
    """(row, other type) for each uncertain stemmed head without beam, flag or tuplet whose
    class alone made it a quarter or a half."""
    out = []
    for row in bar.rows:
        e = row["event"]
        if (
            e["kind"] != "note"
            or len(row["heads"]) != 1
            or row["strokes"]
            or row["flagged"]
            or e.get("tuplet")
            or not e.get("stem")
            or HEAD_TYPE.get(_shape(row)) != row["type"]
            or not bar.doubtful(row["heads"][0], REVIEW_SCORES["notehead"])
        ):
            continue
        out.append((row, "half" if row["type"] == "quarter" else "quarter"))
    return out


def _head_swaps(bar):
    """One uncertain head on a line, filled where it is open or open where it is filled."""
    if bar.tuplets:
        return []
    out = []
    for row, kind in _swaps(bar):
        position = row["event"]["notes"][0].get("position")
        if position is None or position % 2 or not bar.fits([(row, kind)]):
            continue
        out.append(
            bar.proposal(
                f"{_cap(_notes([row]))} as {SINGULAR[kind]}",
                f"The line through this notehead makes its shape hard to read. "
                f"Using {SINGULAR[kind]} fills {bar.time}.",
                [(row, kind)],
            )
        )
    return out


def _duplet(bar):
    """A 2 over two notes that no bracket or beam joins, in a simple meter: a stray digit."""
    tupled = [row for row in bar.rows if row["event"].get("tuplet")]
    if len(tupled) != 2 or any(
        row["event"]["tuplet"] != {"actual": 2, "normal": 3} for row in tupled
    ):
        return []
    a, b = tupled
    if a["event"]["kind"] != "note" or b["event"]["kind"] != "note":
        return []
    beats = bar.meter["beats"]
    if b["n"] != a["n"] + 1 or (beats > 3 and beats % 3 == 0):
        return []  # compound meters are where duplets belong
    numbers = {m["id"]: m for row in tupled for m in row["numbers"]}
    if len(numbers) != 1 or any(len(row["numbers"]) != 1 for row in tupled):
        return []  # a bracket, or more than the one digit
    (digit,) = numbers.values()
    if digit["cls"] != "tuplet.2" or a["strokes"] & b["strokes"]:
        return []  # notes beamed together under a 2 are a duplet as drawn
    equal = (a["type"], a["dots"]) == (b["type"], b["dots"])
    score = digit.get("score")
    if equal and digit["id"] not in bar.named and not (score is not None and score < LOW_SCORE):
        return []  # two equal notes under a plain 2: nothing says it is stray
    for group in _groups(bar.rows):
        if len(group) % 3 == 0 and len({(row["type"], row["dots"]) for row in group}) == 1:
            return []  # the page reader may read this group as a triplet once the 2 is gone
    total = bar.total - (a["duration"] + b["duration"]) / 3
    pair = _notes([a, b])
    stray = f"The 2 over {pair} has no bracket or beam"
    if total == bar.expected:
        return [
            bar.proposal(
                "Remove the stray 2",
                f"{stray}. Without it the bar fills {bar.time}.",
                [],
                delete=digit["id"],
            )
        ]
    out = []
    for row, kind in _swaps(bar):
        if not bar.fits([(row, kind)], total):
            continue
        note = _notes([row])
        out.append(
            bar.proposal(
                f"Remove the stray 2, {note} as {SINGULAR[kind]}",
                f"{stray}. The shape of {note} is unclear. Together these changes fill {bar.time}.",
                [(row, kind)],
                delete=digit["id"],
            )
        )
    return out


def _peer_rhythms(view, bar, digit):
    """Count complete rhythms under aligned 2s on other staves, ignoring their 2:3 factors.

    The printed 2 can still be seen on a staff the player has already corrected.
    Take its position from the original marks and the music from the current reading.
    """
    info = bar.info
    space = bar.reading.idx.staves[info["staff_id"]]["staff_space"]

    def center(m):
        return (m["box"][0] + m["box"][2]) / 2

    aligned = {
        m["cell"]
        for m in view.base[bar.pid]["symbols"]["marks"]
        if m["cls"] == "tuplet.2" and abs(center(m) - center(digit)) <= space
    }
    counts = Counter()
    peers = set()
    for c in view.cells:
        if (
            c["page"] != bar.pid
            or c["system_id"] != info["system_id"]
            or c["staff_id"] == info["staff_id"]
            or c["cell"] not in aligned
            or c["bar"] != info["bar"]
            or c["bars"] != 1
        ):
            continue
        other = bar.reading.cells[c["cell"]]["events"]
        if len(other) != len(bar.rows) or len({e["voice"] for e in other}) != 1:
            continue
        if any(
            e["grace"]
            or e["kind"] != "note"
            or e.get("tremolo")
            or not e.get("visible", True)
            or e.get("type") not in NOTE_TYPES
            or e.get("tuplet") not in (None, {"actual": 2, "normal": 3})
            for e in other
        ):
            continue
        _, _, meter = engine.signs(view.stitched(), c["part"], c["bar"], c["staff"])
        if meter != bar.meter:
            continue
        peers.add(c["staff_id"])
        pattern = tuple(
            (e["type"], e.get("dots", 0)) for e in sorted(other, key=lambda e: Fraction(e["onset"]))
        )
        if sum(_value(*p) for p in pattern) == bar.expected:
            counts[pattern] += 1
    return counts if len(peers) >= 2 else {}


def _one_step(row, other):
    """One different head on a line, or one beam level on a beamed, filled head."""
    if len(row["heads"]) != 1 or row["flagged"] or not row["event"].get("stem"):
        return False
    if row["strokes"]:
        return (
            _shape(row) == "notehead.black"
            and row["type"] in BEAMED
            and other in BEAMED
            and abs(BEAMED.index(other) - BEAMED.index(row["type"])) == 1
        )
    position = row["event"]["notes"][0].get("position")
    return (
        position is not None
        and position % 2 == 0
        and HEAD_TYPE.get(_shape(row)) == row["type"]
        and {row["type"], other} == {"quarter", "half"}
    )


def _together(view, bar):
    """An ensemble direction read as a duplet. Keep real brackets and shared beams.

    One staff with the same full rhythm can confirm a 2 assigned to just one note.
    It takes two agreeing staves to propose a change to a note or to a possible pickup.
    """
    beats = bar.meter["beats"]
    if beats > 3 and beats % 3 == 0 or any(r["event"]["kind"] != "note" for r in bar.rows):
        return []
    group = [r for r in bar.rows if r["event"].get("tuplet")]
    if len(group) not in (1, 2) or any(
        r["event"]["tuplet"] != {"actual": 2, "normal": 3} for r in group
    ):
        return []
    if len(group) == 2:
        a, b = group
        if (
            b["n"] != a["n"] + 1
            or a["strokes"] & b["strokes"]
            or (a["type"], a["dots"]) == (b["type"], b["dots"])
            or any(len(r["numbers"]) != 1 for r in group)
        ):
            return []
    digits = {m["id"]: m for r in group for m in r["numbers"] if m["cls"] == "tuplet.2"}
    if len(digits) != 1:
        return []
    digit = next(iter(digits.values()))
    out = []
    for pattern, votes in _peer_rhythms(view, bar, digit).items():
        if any(r["dots"] != dots for r, (_, dots) in zip(bar.rows, pattern, strict=True)):
            continue
        changes = [
            (r, kind) for r, (kind, _) in zip(bar.rows, pattern, strict=True) if r["type"] != kind
        ]
        if len(changes) > 1 or (changes or bar.possible_pickup) and votes < 2:
            continue
        label = "Ignore the 2 for rhythm"
        if changes:
            row, kind = changes[0]
            if row in group or not _one_step(row, kind):
                continue
            label += f", {_notes([row])} as " + SINGULAR.get(kind, f"a {kind} note")
        others = "one other staff" if votes == 1 else f"{votes} other staves"
        out.append(
            bar.proposal(
                label,
                f"The 2 may mean both players together. "
                f"This rhythm fills {bar.time} and matches {others}.",
                changes,
                delete=digit["id"],
            )
        )
    return out


def _beam_levels(bar):
    """Equal filled notes on one uncertain beam, one beam level more or fewer."""
    if bar.tuplets:
        return []
    out = []
    for group in _groups(bar.rows):
        strokes = _beam_of(group)
        kinds = {row["type"] for row in group}
        if (
            strokes is None
            or not all(_plain(row) and _shape(row) == "notehead.black" for row in group)
            or len(kinds) != 1
            or not kinds <= set(BEAMED)
        ):
            continue
        limit = REVIEW_SCORES["beam"]
        weak = [bar.marks[i] for i in sorted(strokes) if bar.doubtful(bar.marks[i], limit)]
        if not weak:
            continue
        (kind,) = kinds
        i = TYPES.index(kind)
        for other in (TYPES[i - 1], *TYPES[i + 1 : i + 2]):  # one beam fewer, one more
            changes = [(row, other) for row in group]
            if other in BEAMED and bar.fits(changes):
                out.append(
                    bar.proposal(
                        f"{_cap(_notes(group))} as {PLURAL[other]}",
                        f"The beam count is unclear. Using {PLURAL[other]} fills {bar.time}.",
                        changes,
                    )
                )
    return out
