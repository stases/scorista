"""Assembly of one page: every cell read (`cell.CellReader`), bar lengths decided across the
page, voices and onsets set per cell, ties and slurs attached, and events.json written.

The bar length of a cell comes from the time signature printed on this page for its part,
carried to the right and down the page; a column of cells that agree on another length (a
pickup bar) overrides it, and without a printed time signature the column decides alone.
Pitch is not computed here: notes carry their staff position and printed accidental, and the
score stage applies clef, key and the accidentals of the bar.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction

from scorista import __version__
from scorista.formats import geometry as geo
from scorista.formats.schema import CURVE_FAMILIES, STROKE_FAMILIES, family

from .cell import (
    ACCIDENTALS,
    AFTER_NOTE,
    TIE_START,
    TUPLET_NORMAL,
    CellReader,
    CellReading,
    Item,
    centre,
    mark_name,
    shape,
    type_name,
)

PRODUCER = {"kind": "rule", "name": "scorista.assemble", "version": __version__}
ALIGN_X = 0.3  # stems of two voices in one column
WHOLE = ("whole", "doublewhole")
MAX_READINGS = 64  # tuplet readings tried for a bar that does not add up
SHAPED = (*STROKE_FAMILIES, *CURVE_FAMILIES)  # families read from their geometry
TIE_NEAR = 1.0  # a tie's ends lie within this of their heads' centres (slurs clear them)
SLUR_X, SLUR_Y = 1.0, 4.5  # a slur end beside and above or below its note, in spaces


@dataclass
class PageReading:
    layout: dict
    symbols: dict
    readings: dict  # cell id -> CellReading
    lengths: dict  # cell id -> (bar length, whole-bar rest length, confirmed), see _bar_lengths
    spans: dict  # cell id -> list of span dicts (mark ids, items, heads)
    events: dict  # events.json


def assemble_page(layout: dict, symbols: dict) -> dict:
    """The events.json content of a page, read from its layout and marks."""
    return read_page(layout, symbols).events


def read_page(layout: dict, symbols: dict) -> PageReading:
    idx = geo.LayoutIndex(layout)
    staff_marks: dict = {}
    cell_marks: dict = {}
    shapeless = []  # strokes and curves without geometry: their ends are unknown
    for m in symbols["marks"]:
        if m["staff"] is None:
            continue
        cell = m["cell"] or _leading_cell(idx, m)
        if family(m["cls"]) in SHAPED and m["geometry"] is None:
            shapeless.append((cell, m))
            continue
        staff_marks.setdefault(m["staff"], []).append(m)
        if cell is not None:
            cell_marks.setdefault(cell, []).append(m)
    readings = {}
    for c in layout["cells"]:
        st = idx.staves[c["staff"]]
        reader = CellReader(
            st, c["id"], cell_marks.get(c["id"], []), staff_marks.get(c["staff"], [])
        )
        readings[c["id"]] = reader.read()
    for cell, m in shapeless:
        if cell in readings:
            why = f"Check the ends of this {mark_name(m['cls'])}."
            readings[cell].loose.append((m, why))
    _after_barline(idx, readings)
    lengths = _bar_lengths(layout, idx, readings)
    for c in layout["cells"]:
        r = readings[c["id"]]
        target, whole, confirmed = lengths[c["id"]]
        schedule(r, idx, c, whole)
        if confirmed and _end(r) != target * bars(c):
            _repair(r, idx, c, whole, target)
        if not r.items and bars(c) > 1:  # a multi-bar rest has no mark of its own
            r.doubts.append(
                (
                    "unknown",
                    [],
                    f"Check the multibar rest. This empty stretch was read as {bars(c)} bars.",
                )
            )
    spans = _curves(layout, idx, readings, staff_marks)
    events = _write(layout, symbols, idx, readings, spans, lengths)
    return PageReading(layout, symbols, readings, lengths, spans, events)


def _leading_cell(idx, m) -> str | None:
    """The cell a clef, key or time signature belongs to when it is printed in the leading
    region of a staff (before a repeat barline that opens the first cell): that first cell.
    Signs after the last barline stay without a cell (courtesy signs)."""
    if family(m["cls"]) not in ("clef", "accidental", "timesig"):
        return None
    cells = idx.staff_cells.get(m["staff"], [])
    if not cells or geo.anchor(m)[0] >= idx.cell_x_range(cells[0])[0]:
        return None
    return cells[0]


def bars(cell: dict) -> int:
    """How many bars a cell stands for: 1 unless the layout says more (a prediction may not
    know)."""
    return cell["bar"].get("count") or 1


def _after_barline(idx, readings) -> None:
    """A breath mark or caesura printed after the last note of a bar can lie past the
    barline: it belongs to the last note of the cell before."""
    for cells in idx.staff_cells.values():
        for prev, cid in zip(cells, cells[1:], strict=False):
            r = readings[cid]
            for m, why in list(r.loose):
                if m["cls"] not in AFTER_NOTE:
                    continue
                items = [it for it in readings[prev].items if not it.grace]
                if items:
                    max(items, key=lambda it: it.box[2]).articulations.append(
                        (AFTER_NOTE[m["cls"]], m)
                    )
                    r.loose.remove((m, why))


# ---- bar lengths -----------------------------------------------------------------------------
def _bar_lengths(layout, idx, readings) -> dict:
    """cell id -> (bar length to check against, length of a whole-bar rest, whether the
    length is confirmed enough to re-read tuplets by it). Lengths are None when the page
    does not show them. Under a time signature printed on this page for the part, the bar
    has its length, or a shorter one that the certain readings of the column's other staves
    agree on (a pickup); a column that agrees on more stays wrong. Without one, the bar has
    what the other staves of its column agree on when their reading is certain; else a
    shorter length all its staves agree on (a pickup); else the most common length of the
    page's bars before its first time signature (confirmed when clearly the most common)."""
    time_len: dict = {}
    current: dict = {}
    for system in layout["systems"]:
        for k, st in enumerate(system["staves"]):
            key = st["part"] or k
            for cid in idx.staff_cells[st["id"]]:
                for sg in readings[cid].signs:
                    if sg.kind == "time":
                        current[key] = Fraction(sg.value["beats"], sg.value["beat_type"])
                time_len[cid] = current.get(key)
    provisional = {}
    for c in layout["cells"]:
        r = readings[c["id"]]
        schedule(r, idx, c, None)
        if r.items and all(it.value is not None and not it.whole_bars for it in r.items):
            provisional[c["id"]] = _end(r)
    columns: dict = {}
    for c in layout["cells"]:
        columns.setdefault((idx.staff_system[c["staff"]], c["right"], c["left"]), []).append(
            c["id"]
        )
    # bars that no tuplet reading could change give the page's usual length and the column's
    certain = {cid: v for cid, v in provisional.items() if not any(_tuplet_choices(readings[cid]))}
    # before the page's first time signature: the most common length there, trusted when
    # clearly the most common
    modes = Counter(v for cid, v in certain.items() if time_len[cid] is None).most_common(2)
    page_mode = modes[0][0] if modes else None
    trusted = (
        bool(modes) and modes[0][1] >= 4 and (len(modes) == 1 or modes[0][1] >= 2 * modes[1][1])
    )
    out = {}
    for cells in columns.values():
        top = Counter(provisional[cid] for cid in cells if cid in provisional).most_common()
        unanimous = top[0][0] if len(top) == 1 and top[0][1] >= 2 else None
        sure = Counter(certain[cid] for cid in cells if cid in certain).most_common()
        column = sure[0][0] if sure and (len(sure) == 1 or sure[0][1] > sure[1][1]) else None
        for cid in cells:
            printed = time_len[cid]
            usual = printed or page_mode
            agreed = column is not None and (sure[0][1] >= 2 or column == usual)
            if printed is not None:
                # the printed meter holds; staves that agree on less make a short bar (a
                # pickup), staves that agree on more are wrong (flagged)
                short = agreed and column < printed
                target, confirmed = (column if short else printed), True
            elif agreed:
                target, confirmed = column, True  # the other staves of the bar agree
            elif unanimous is not None and usual is not None and unanimous < usual:
                target, confirmed = unanimous, False  # a short bar (a pickup)
            elif usual is not None:
                target, confirmed = usual, printed is not None or trusted
            else:
                target, confirmed = (top[0][0] if top else None), False
            out[cid] = (target, printed or usual or target, confirmed)
    return out


def _end(r: CellReading) -> Fraction | None:
    ends = [
        it.onset + it.value
        for it in r.items
        if not it.grace and it.onset is not None and it.value is not None
    ]
    return max(ends) if ends else None


def _repair(r, idx, cell, whole, target) -> None:
    """A bar that does not add up, read again with the other tuplet ratios its numbers allow
    (4 in the time of 6 rather than 3) and with groups of three equal beamed notes without a
    number read as triplets; the first reading that makes the bar add up exactly is kept."""
    digits, plain = _tuplet_choices(r)
    saved = [(it, it.tuplet) for it in r.items]
    choices = [TUPLET_NORMAL[n] for n, _ in digits]
    tries = math.prod(len(c) for c in choices) * (2 if plain else 1)
    if tries > MAX_READINGS:
        r.doubts.append(
            (
                "unknown",
                [m for _, items in digits for it in items for m in it.marks[:1]][:8],
                "Check the tuplets. The printed numbers allow too many rhythms to compare.",
            )
        )
        return
    for normals in itertools.product(*choices):
        for triplets in (False, True) if plain else (False,):
            if not triplets and normals == tuple(c[0] for c in choices):
                continue  # the reading already tried
            for (n, items), normal in zip(digits, normals, strict=True):
                for it in items:
                    it.tuplet = (n, normal)
            for g in plain if triplets else []:
                for it in g:
                    it.tuplet = (3, 2)
            schedule(r, idx, cell, whole)
            if _end(r) == target:
                what = []
                if triplets:
                    groups = "group" if len(plain) == 1 else "groups"
                    what.append(f"{len(plain)} unnumbered beamed {groups} as triplets")
                what += [
                    f"the tuplet marked {n} as {n} notes in the time of {v}"
                    for (n, _), v in zip(digits, normals, strict=True)
                    if v != TUPLET_NORMAL[n][0]
                ]
                r.doubts.append(
                    (
                        "repaired",
                        [it.marks[0] for g in plain for it in g][:8],
                        "To fill the bar, the reading treats " + " and ".join(what) + ".",
                    )
                )
                return
            for it, tup in saved:
                it.tuplet = tup
    schedule(r, idx, cell, whole)


def _tuplet_choices(r: CellReading):
    """Tuplet numbers whose ratio has another reading, and beamed groups of three (or six,
    ...) equal notes without a number; both empty when the bar's reading is certain."""
    digits = [(n, items) for n, _, items in r.tuplet_marks if len(TUPLET_NORMAL.get(n, ())) > 1]
    plain = [
        g
        for g in _beam_groups(r.items)
        if len(g) % 3 == 0
        and all(it.tuplet is None and it.dots == 0 and not it.fingered for it in g)
        and len({it.base for it in g}) == 1
    ]
    return digits, plain


def _beam_groups(items) -> list:
    """Items joined by shared beam strokes, each group left to right."""
    parent = {id(it): it for it in items}
    owner: dict = {}
    links = []
    for it in items:
        for _, b in it.beams:
            if b["id"] in owner:
                links.append((owner[b["id"]], it))
            else:
                owner[b["id"]] = it
    group = {id(it): {id(it)} for it in items}
    for a, b in links:
        merged = group[id(a)] | group[id(b)]
        for k in merged:
            group[k] = merged
    seen, out = set(), []
    for it in items:
        g = frozenset(group[id(it)])
        if len(g) > 1 and g not in seen:
            seen.add(g)
            out.append(sorted((parent[k] for k in g), key=lambda it: it.x))
    return out


# ---- voices and onsets -----------------------------------------------------------------------
def _together(a: Item, b: Item, s: float) -> bool:
    """Two items printed in one column: overlapping heads or rest, or stems on one line."""
    ax0, _, ax1, _ = a.box
    bx0, _, bx1, _ = b.box
    if min(ax1, bx1) - max(ax0, bx0) > 0.15 * s:
        return True
    return (
        a.stem is not None
        and b.stem is not None
        and abs(a.stem.x - b.stem.x) <= ALIGN_X * s
        and a.stem_dir != b.stem_dir
    )


def schedule(r: CellReading, idx, cell: dict, whole: Fraction | None) -> None:
    """Voices and onsets of a cell's items. One voice unless two items share a column; then
    stems up are voice 1 and stems down voice 2, rests by their height, and an item of voice 2
    printed while voice 1 is silent joins voice 1. Onsets run through the columns left to
    right. A voice that holds a single whole rest is a whole-bar rest and lasts `whole` (the
    time signature's length when known)."""
    st = idx.staves[cell["staff"]]
    s = st["staff_space"]
    r.timing = []
    main = sorted((it for it in r.items if not it.grace), key=lambda it: it.x)
    for it in main:
        it.voice, it.onset, it.whole_bars = 1, None, None
    pairs = [(a, b) for i, a in enumerate(main) for b in main[i + 1 :] if _together(a, b, s)]
    if pairs:
        _split_voices(main, pairs, st)
    for v in sorted({it.voice for it in main}):
        mine = [it for it in main if it.voice == v]
        if (
            len(mine) == 1
            and mine[0].kind == "rest"
            and shape(mine[0].rest["cls"]) in WHOLE
            and not mine[0].dots  # a dotted whole rest is a value of its own
        ):
            mine[0].whole_bars = bars(cell)
            if whole is not None:
                mine[0].base = whole * bars(cell)
    # columns left to right; a column starts when every voice in it is free, and after the
    # column before (a voice that skips time has an unprinted space there)
    clock: dict = {}
    ends: list = []
    prev = None
    for col in _columns(main, pairs):
        on = max(clock.get(it.voice, Fraction(0)) for it in col)
        if prev is not None and on <= prev:
            later = [e for e in ends if e > prev]
            if later:
                on = min(later)
            else:
                r.timing.append(
                    (
                        "ambiguous",
                        col[0].marks[:1],
                        "Notes printed in different places start together. Check the rhythm.",
                    )
                )
        for it in col:
            if clock.get(it.voice, Fraction(0)) > on:
                r.timing.append(
                    (
                        "ambiguous",
                        it.marks[:1],
                        f"Two notes in voice {it.voice} overlap. Check their timing.",
                    )
                )
            it.onset = max(on, clock.get(it.voice, Fraction(0)))
            clock[it.voice] = it.onset + (it.value or 0)
            ends.append(clock[it.voice])
        prev = on
    if pairs:  # a voice-2 item while voice 1 is silent belongs to voice 1
        ones = [it for it in main if it.voice == 1]
        for it in main:
            if it.voice != 1 and not any(_overlap(it, o) for o in ones):
                it.voice = 1
                ones.append(it)
    end = max(ends, default=Fraction(0))
    for g in (it for it in r.items if it.grace):
        nxt = [it for it in main if it.x >= g.box[2] - 0.2 * s]
        if nxt:
            target = min(nxt, key=lambda it: (it.x, abs(centre_y(it) - centre_y(g))))
            g.voice, g.onset = target.voice, target.onset
        else:
            g.voice, g.onset = 1, end


def _columns(main, pairs) -> list:
    """Items printed together (joined through `pairs`), as columns ordered left to right."""
    col = {id(it): [it] for it in main}
    for a, b in pairs:
        if col[id(a)] is not col[id(b)]:
            merged = col[id(a)] + col[id(b)]
            for it in merged:
                col[id(it)] = merged
    out, seen = [], set()
    for it in main:
        if id(col[id(it)]) not in seen:
            seen.add(id(col[id(it)]))
            out.append(sorted(col[id(it)], key=lambda it: (it.voice, it.x)))
    return sorted(out, key=lambda c: min(it.x for it in c))


def _overlap(a: Item, b: Item) -> bool:
    return a.onset < b.onset + (b.value or 0) and b.onset < a.onset + (a.value or 0)


def centre_y(it: Item) -> float:
    b = it.box
    return (b[1] + b[3]) / 2


def _split_voices(main, pairs, staff) -> None:
    for it in main:
        if it.kind == "note" and it.stem is not None:
            it.voice = 1 if it.stem_dir == "up" else 2
    partners: dict = {}
    for a, b in pairs:
        partners.setdefault(id(a), []).append(b)
        partners.setdefault(id(b), []).append(a)
    for it in main:
        if it.kind == "note" and it.stem is not None:
            continue
        others = partners.get(id(it), [])
        y = centre_y(it)
        if others:
            o = min(others, key=lambda o: abs(o.x - it.x))
            it.voice = 1 if y < centre_y(o) else 2
        elif it.kind == "rest":
            pos = geo.raw_position(staff, *centre(it.rest))
            it.voice = 2 if pos < -1.5 else 1


# ---- ties and slurs --------------------------------------------------------------------------
def _curves(layout, idx, readings, staff_marks) -> dict:
    """Per cell owning a curve: one span per curve with its start and end head (or None) and
    whether it is a tie."""
    out: dict = {}
    heads_of: dict = {}
    items_of: dict = {}
    for c in layout["cells"]:
        for it in readings[c["id"]].items:
            items_of.setdefault(c["staff"], []).append(it)
            for h in it.heads:
                heads_of.setdefault(c["staff"], []).append((h, it))
    for staff_id, ms in staff_marks.items():
        s = idx.staves[staff_id]["staff_space"]
        heads = heads_of.get(staff_id, [])
        for m in ms:
            if m["cls"] != "curve":
                continue
            p0, p3 = m["geometry"]["points"][0], m["geometry"]["points"][3]
            start = end = None
            tie_start = tie_end = False
            if "left" not in m["open"]:
                start, tie_start = _curve_end(heads, p0, s, "start")
            if "right" not in m["open"]:
                end, tie_end = _curve_end(heads, p3, s, "end")
            if start and end:
                same = start[0]["position"] == end[0]["position"] and start[1] is not end[1]
                # between two close notes a tie is drawn from head centre to head centre: a
                # short, flat curve (measured: ties 0.70-0.78 spaces high and under 3.6
                # long, slurs drawn so mostly over 0.8 high and 3 long)
                short = m["box"][3] - m["box"][1] <= 0.8 * s and p3[0] - p0[0] <= 3 * s
                # on scans the reader's box makes a tie run from above one head to above the
                # next: a curve that ends close to both heads (within `TIE_NEAR` of each
                # centre, as no slur clears its notes) and joins two notes next to each other,
                # neither marked portato (staccato or tenuto under a slur), is a tie
                close = (
                    abs(p0[1] - centre(start[0])[1]) <= TIE_NEAR * s
                    and abs(p3[1] - centre(end[0])[1]) <= TIE_NEAR * s
                    and _adjacent(start[1], end[1], items_of.get(staff_id, []))
                    and not {"staccato", "tenuto"}
                    & {n for it in (start[1], end[1]) for n, _ in it.articulations}
                )
                tie = same and (tie_start and tie_end or short or close)
            else:
                tie = tie_start if start else tie_end
            span = {"mark": m, "tie": tie, "start": start, "end": end}
            out.setdefault(m["cell"], []).append(span)
    return out


def _adjacent(a: Item, b: Item, items: list) -> bool:
    """`b` is the next note after `a` on their staff: printed to its right with no other
    note of a voice of theirs between them."""
    if b.x <= a.x:
        return False
    between = [
        it
        for it in items
        if it.kind == "note"
        and not it.grace
        and a.box[2] < it.x < b.x
        and it.voice in (a.voice, b.voice)
    ]
    return not between


def _curve_end(heads, p, s, side):
    """The head a curve end attaches to, and whether it sits where a tie does (at the side of
    the head, at its height); a slur end attaches to the nearest note or its stem tip."""
    best_tie, best = None, None
    for h, it in heads:
        x0, y0, x1, y1 = h["box"]
        cy = (y0 + y1) / 2
        dx = p[0] - x1 if side == "start" else x0 - p[0]
        if side == "start" and dx > 0.9 * s:  # a tie may start after the head's dots
            dots = [d["box"][2] for d in it.dot_marks if abs(centre(d)[1] - cy) <= 0.8 * s]
            dx = p[0] - max(dots) if dots else dx
        if -0.25 * s <= dx <= 0.9 * s and abs(p[1] - cy) <= TIE_START * s:
            d = abs(dx) + abs(p[1] - cy)
            if best_tie is None or d < best_tie[0]:
                best_tie = (d, h, it)
        bx0, by0, bx1, by1 = it.box
        if it.stem is not None:
            by0, by1 = min(by0, it.stem.top), max(by1, it.stem.bottom)
        dx, dy = max(bx0 - p[0], 0, p[0] - bx1), max(by0 - p[1], 0, p[1] - by1)
        d = 2 * dx + dy  # a slur clears what is printed over its notes: far above, not aside
        if (
            dx <= SLUR_X * s
            and dy <= SLUR_Y * s
            and (best is None or (d, abs(cy - p[1])) < best[0])
        ):
            best = ((d, abs(cy - p[1])), h, it)
    if best_tie is not None:
        return (best_tie[1], best_tie[2]), True
    if best is not None:
        h = min(best[2].heads, key=lambda h: abs(centre(h)[1] - p[1]))
        return (h, best[2]), False
    return None, False


# ---- writing ---------------------------------------------------------------------------------
def _write(layout, symbols, idx, readings, spans, lengths) -> dict:
    taken = {m["id"] for m in symbols["marks"]}
    taken |= {c["id"] for c in layout["cells"]} | {t["id"] for t in layout["text_blocks"]}
    for sy in layout["systems"]:
        taken.add(sy["id"])
        taken |= {o["id"] for k in ("staves", "barlines", "groups") for o in sy[k]}
    counter = Counter()

    def new_id(prefix):
        while True:
            counter[prefix] += 1
            i = f"{prefix}{counter[prefix]}"
            if i not in taken:
                taken.add(i)
                return i

    note_id = {}
    beam_items = _beam_index(layout, idx, readings)
    tie_heads = {
        sp["start"][0]["id"]
        for ss in spans.values()
        for sp in ss
        if sp["tie"] and sp["start"] is not None
    }
    cells = []
    for c in layout["cells"]:
        r = readings[c["id"]]
        rows = []
        items = sorted(
            r.items,
            key=lambda it: (
                it.onset if it.onset is not None else Fraction(0),
                it.voice,
                not it.grace,
                it.x,
            ),
        )
        for it in items:
            eid = new_id("e")
            notes = []
            for h in sorted(it.heads, key=lambda h: h["position"]):
                nid = new_id("n")
                note_id[h["id"]] = nid
                acc = it.accidentals.get(h["id"])
                notes.append(
                    {
                        "id": nid,
                        "step": None,
                        "alter": None,
                        "octave": None,
                        "tie": h["id"] in tie_heads,
                        "position": h["position"],
                        "accidental": ACCIDENTALS.get(shape(acc["cls"])) if acc else None,
                        "head": h["id"],
                    }
                )
            value = it.value
            rows.append(
                {
                    "id": eid,
                    "kind": it.kind,
                    "onset": str(it.onset if it.onset is not None else 0),
                    "duration": str(value if value else Fraction(1, 4)),
                    "voice": it.voice,
                    "grace": it.grace,
                    "visible": True,
                    "notes": notes,
                    "articulations": list(dict.fromkeys(n for n, _ in it.articulations)),
                    "type": None if it.whole_bars else type_name(it.base),
                    "dots": it.dots,
                    "tuplet": None
                    if it.tuplet is None
                    else {"actual": it.tuplet[0], "normal": it.tuplet[1]},
                    "whole_bars": it.whole_bars,
                    "stem": it.stem_dir,
                    "beams": _beams(it, beam_items),
                    "tremolo": it.tremolo,
                    "notations": list(dict.fromkeys(n for n, _ in it.notations)),
                    "marks": it.marks,
                }
            )
            if not value:
                r.doubts.append(
                    (
                        "unknown",
                        it.marks[:1],
                        "Check the duration here. The note or rest was given a quarter-note value.",
                    )
                )
        if not r.items and bars(c) > 1:
            rows.append(_multirest(new_id("e"), c, lengths[c["id"]][1]))
        length = lengths[c["id"]][0]
        cells.append(
            {
                "cell": c["id"],
                "length": None if length is None else str(length),
                "events": rows,
                "signs": [],
                "spans": [],
            }
        )
    by_cell = {c["cell"]: c for c in cells}
    for c in layout["cells"]:
        r = readings[c["id"]]
        entry = by_cell[c["id"]]
        for sg in r.signs:
            onset = _sign_onset(sg, r)
            entry["signs"].append(
                {"kind": sg.kind, "onset": str(onset), "value": sg.value, "marks": sg.marks}
            )
        for sp in spans.get(c["id"], []):
            entry["spans"].append(
                {
                    "mark": sp["mark"]["id"],
                    "kind": "tie" if sp["tie"] else "slur",
                    "start": note_id.get(sp["start"][0]["id"]) if sp["start"] else None,
                    "end": note_id.get(sp["end"][0]["id"]) if sp["end"] else None,
                    "open": sp["mark"]["open"],
                }
            )
    return {
        "format": "scorista-events",
        "version": 1,
        "page": layout["page"],
        "kind": "prediction",
        "producer": PRODUCER,
        "edited_by": [],
        "cells": cells,
    }


def _sign_onset(sg, r) -> Fraction:
    later = [it for it in r.items if not it.grace and it.x >= sg.x and it.onset is not None]
    if not later:
        return _end(r) or Fraction(0)
    return min(later, key=lambda it: it.x).onset


def _multirest(eid, cell, bar: Fraction | None) -> dict:
    """A rest over a cell that stands for several bars: the bar's length (the page's time
    signature or usual bar, a whole note when the page shows none) times their number."""
    return {
        "id": eid,
        "kind": "rest",
        "onset": "0",
        "duration": str((bar or Fraction(1)) * bars(cell)),
        "voice": 1,
        "grace": False,
        "visible": True,
        "notes": [],
        "articulations": [],
        "type": None,
        "dots": 0,
        "tuplet": None,
        "whole_bars": bars(cell),
        "stem": None,
        "beams": [],
        "tremolo": None,
        "notations": [],
        "marks": [],
    }


def _beam_index(layout, idx, readings) -> dict:
    """beam mark id -> stem x of every item it touches, left to right."""
    out: dict = {}
    for c in layout["cells"]:
        for it in readings[c["id"]].items:
            for _, b in it.beams:
                out.setdefault(b["id"], []).append(it.stem.x)
    return {k: sorted(v) for k, v in out.items()}


def _beams(it: Item, beam_items) -> list:
    """MusicXML beam values per level: begin, continue, end, forward hook, backward hook."""
    out = []
    for level in sorted({lv for lv, _ in it.beams}):
        strokes = [b for lv, b in it.beams if lv == level]
        xs = sorted({x for b in strokes for x in beam_items[b["id"]]})
        x = it.stem.x
        if len(xs) == 1:
            ((p, q),) = strokes[0]["geometry"]["segments"]
            value = "forward hook" if (p[0] + q[0]) / 2 > x else "backward hook"
        elif x == xs[0]:
            value = "begin"
        elif x == xs[-1]:
            value = "end"
        else:
            value = "continue"
        out.append({"level": level, "value": value})
    return out
