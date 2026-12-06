"""What the stitcher reads from the marks of a page (symbols.json) besides the events: clefs,
key and time signatures, the number of a multi-bar rest, octave lines, volta brackets,
hairpins and beam strokes. Events point at their marks through `marks` (docs/formats.md,
section 10); a mark no event points at is a sign of the staff, not part of a note.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..formats import geometry as geo
from ..formats.schema import family
from .pitch import StitchError, clef_of_mark

TIME_SYMBOLS = {"common": (4, 4), "cut": (2, 2)}
# families the stitcher reads; every other family is drawn but carries nothing the score
# model of this version keeps (fermatas, ornaments, tremolos, tuplet numbers and brackets...)
SIGN_FAMILIES = ("clef", "accidental", "timesig")


def centre(m: dict) -> tuple[float, float]:
    b = m["box"]
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


@dataclass
class StaffMarks:
    """The marks of one staff, left to right, with the staff's geometry."""

    staff: dict
    marks: list = field(default_factory=list)
    problems: list = field(default_factory=list)  # marks not read, for the caller to flag

    def y(self, line: int, x: float) -> float:
        return geo.line_y(self.staff["lines"][line], x)

    @property
    def space(self) -> float:
        return self.staff["staff_space"]

    def above(self, m: dict) -> bool:
        """The mark's centre lies above the middle line."""
        x, y = centre(m)
        return y < self.y(2, x)

    def inside(self, m: dict) -> bool:
        x, y = centre(m)
        return self.y(0, x) <= y <= self.y(4, x)


def by_staff(layout: dict, symbols: dict, problems: list | None = None) -> dict:
    """staff id -> StaffMarks, marks sorted by the left edge of their box. A mark that names
    a staff the layout does not have is left out and reported in `problems`."""
    out = {st["id"]: StaffMarks(st) for s in layout["systems"] for st in s["staves"]}
    for m in symbols["marks"]:
        if m["staff"] is None:
            continue
        if m["staff"] not in out:
            if problems is not None:
                problems.append(f"mark {m['id']} names staff {m['staff']}, not in the layout")
            continue
        out[m["staff"]].marks.append(m)
    for sm in out.values():
        sm.marks.sort(key=lambda m: (m["box"][0], m["box"][1]))
    return out


def signs(sm: StaffMarks, marks: list, linked: set) -> list:
    """The clefs, key signature and time signature among `marks` (one cell of the staff, and
    for the first cell of a system also the marks of the staff's leading region), as
    (x, kind, value, mark ids) with score.json change values. Accidentals linked to a note
    are not signs; the other accidentals with a position form the key signature (naturals
    that cancel the key before are dropped). What cannot be read (sharps and flats in one
    signature, an unknown clef, a time signature that is not two numbers) is left out and
    reported in `sm.problems`; an unread key signature stays as a sign with value None, so
    that the key before is known to hold."""
    out = []
    key = [
        m
        for m in marks
        if family(m["cls"]) == "accidental" and m["id"] not in linked and m["position"] is not None
    ]
    if key:
        shapes = {m["cls"].split(".")[1] for m in key}
        if shapes - {"sharp", "flat", "natural"} or {"sharp", "flat"} <= shapes:
            sm.problems.append(
                f"key signature of {sorted(shapes)} on staff {sm.staff['id']} at x "
                f"{key[0]['box'][0]:.0f}: not read, the key before holds"
            )
            out.append((key[0]["box"][0], "key", None, [m["id"] for m in key]))  # unread
        else:
            n = sum(1 for m in key if m["cls"].split(".")[1] != "natural")
            fifths = n if "sharp" in shapes else -n
            out.append((key[0]["box"][0], "key", {"fifths": fifths}, [m["id"] for m in key]))
    for m in marks:
        if family(m["cls"]) == "clef":
            try:
                value = clef_of_mark(m["cls"], m["position"])
            except StitchError as e:
                sm.problems.append(f"{e}; not read")
                continue
            out.append((m["box"][0], "clef", value, [m["id"]]))
    digits = [m for m in marks if family(m["cls"]) == "timesig" and sm.inside(m)]
    for column in _columns(digits):
        value = _time(sm, column)
        if value is not None:
            out.append((column[0]["box"][0], "time", value, [m["id"] for m in column]))
    return sorted(out, key=lambda s: s[0])


def multirest_count(sm: StaffMarks, marks: list) -> int | None:
    """The number printed above a multi-bar rest: digits above the staff's top line."""
    digits = [
        m for m in marks if family(m["cls"]) == "timesig" and centre(m)[1] < sm.y(0, centre(m)[0])
    ]
    if not digits:
        return None
    text = "".join(m["cls"].split(".")[1] for m in sorted(digits, key=lambda m: m["box"][0]))
    if not text.isdigit():
        sm.problems.append(f"multi-bar rest number {text!r} on staff {sm.staff['id']}; not read")
        return None
    return int(text)


def _columns(digits: list) -> list:
    """Time-signature digits grouped into columns that overlap horizontally."""
    cols: list = []
    for m in sorted(digits, key=lambda m: m["box"][0]):
        if cols and m["box"][0] <= max(d["box"][2] for d in cols[-1]):
            cols[-1].append(m)
        else:
            cols.append([m])
    return cols


def _time(sm: StaffMarks, column: list) -> dict | None:
    shapes = [m["cls"].split(".")[1] for m in column]
    if len(column) == 1 and shapes[0] in TIME_SYMBOLS:
        beats, beat_type = TIME_SYMBOLS[shapes[0]]
        return {"beats": beats, "beat_type": beat_type, "symbol": shapes[0]}
    top = "".join(
        m["cls"].split(".")[1] for m in sorted(column, key=lambda m: m["box"][0]) if sm.above(m)
    )
    bottom = "".join(
        m["cls"].split(".")[1] for m in sorted(column, key=lambda m: m["box"][0]) if not sm.above(m)
    )
    if not (top.isdigit() and bottom.isdigit()) or int(top) < 1 or int(bottom) < 1:
        sm.problems.append(f"time signature {top!r}/{bottom!r} on staff {sm.staff['id']}; not read")
        return None
    return {"beats": int(top), "beat_type": int(bottom)}


@dataclass
class Line:
    """A drawn span on one staff: a hairpin, an octave line or a volta bracket fragment."""

    kind: str  # "cresc", "dim", "8va", "8vb", "ending"
    staff: str
    x0: float
    x1: float
    open_left: bool
    open_right: bool
    label: str | None = None  # an ending's printed number


def hairpins(sm: StaffMarks) -> list:
    out = []
    for m in sm.marks:
        if family(m["cls"]) != "hairpin":
            continue
        kind = {"hairpin.cresc": "cresc", "hairpin.dim": "dim"}.get(m["cls"])
        if kind is None:
            sm.problems.append(f"hairpin class {m['cls']}; not read")
            continue
        out.append(
            Line(
                kind,
                sm.staff["id"],
                m["box"][0],
                m["box"][2],
                "left" in m["open"],
                "right" in m["open"],
            )
        )
    return out


def octave_lines(sm: StaffMarks) -> list:
    """Octave lines: an "8" (in parentheses where the line continues from the system before)
    followed by its dashed line, which ends in a hook unless it continues on the next system.
    Above the staff an 8va (sounds an octave higher than written), below an 8vb."""
    marks = [m for m in sm.marks if family(m["cls"]) == "octave"]
    out = []
    for k, m in enumerate(marks):
        if m["cls"] == "octave.8":
            line = next((x for x in marks[k + 1 :] if x["cls"] == "octave.line"), None)
            if line is None:
                sm.problems.append(f"octave mark {m['id']} on staff {sm.staff['id']} has no line")
                continue
            continued = k > 0 and marks[k - 1]["cls"] == "octave.paren.left"
            hook = line["box"][3] - line["box"][1] > sm.space / 2
            kind = "8va" if centre(m)[1] < sm.y(0, centre(m)[0]) else "8vb"
            out.append(Line(kind, sm.staff["id"], m["box"][0], line["box"][2], continued, not hook))
        elif m["cls"] not in ("octave.line", "octave.paren.left", "octave.paren.right"):
            sm.problems.append(f"octave class {m['cls']} is not handled; not read")
    return out


def endings(sm: StaffMarks, blocks: list) -> list:
    """Volta brackets drawn over this staff, with the number printed under the left end of
    each (text blocks of role `other`, given as (box, string)); a bracket that continues from
    the system before prints its number in parentheses or none."""
    out = []
    for m in sm.marks:
        if m["cls"] != "ending.bracket":
            continue
        x0, y0, x1, _ = m["box"]
        label = next(
            (
                s
                for box, s in blocks
                if x0 - sm.space <= box[0] <= x0 + 3 * sm.space
                and y0 - sm.space <= box[1] <= y0 + 2 * sm.space
            ),
            None,
        )
        continued = label is None or label.startswith("(")
        out.append(Line("ending", sm.staff["id"], x0, x1, continued, False, label))
    return out


def beam_values(events: list, marks: dict) -> dict:
    """MusicXML beam values per event id for the events of one staff on one system, from the
    beam strokes each event points at. Two neighbours of a beam group are joined at as many
    levels as there are strokes over both; a stroke over one event is a hook, forward when it
    lies right of the event."""
    strokes: dict = {}
    for ev in events:
        for mid in ev.marks:
            if marks[mid]["cls"] == "beam":
                strokes.setdefault(mid, []).append(ev)
    parent = {ev.id: ev.id for ev in events}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for evs in strokes.values():
        for ev in evs[1:]:
            parent[root(ev.id)] = root(evs[0].id)
    groups: dict = {}
    for ev in events:
        if any(marks[m]["cls"] == "beam" for m in ev.marks):
            groups.setdefault(root(ev.id), []).append(ev)
    out = {}
    for group in groups.values():
        group.sort(key=lambda ev: (ev.bar, ev.onset, ev.x if ev.x is not None else 0))
        joins = [
            sum(1 for evs in strokes.values() if a in evs and b in evs)
            for a, b in zip(group, group[1:], strict=False)
        ]
        for i, ev in enumerate(group):
            left = joins[i - 1] if i > 0 else 0
            right = joins[i] if i < len(joins) else 0
            values = []
            for level in range(1, max(left, right) + 1):
                if level <= left and level <= right:
                    values.append("continue")
                else:
                    values.append("end" if level <= left else "begin")
            hooks = [m for m, evs in strokes.items() if evs == [ev]]
            for m in sorted(hooks, key=lambda m: marks[m]["box"][1]):
                ahead = ev.stem_x is not None and centre(marks[m])[0] > ev.stem_x
                values.append("forward hook" if ahead else "backward hook")
            out[ev.id] = [{"level": k + 1, "value": v} for k, v in enumerate(values)]
    return out
