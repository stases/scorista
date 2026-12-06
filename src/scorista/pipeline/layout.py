"""From the layout model's boxes to layout.json.

The layout model (`scorista.layout.predict`) gives boxes of systems, staves, bars, barline
strokes, brackets, braces and text by role. This module turns them into the page's grid:

- staves: every staff box (score >= STRUCTURE_SCORE, overlaps removed) gets its five lines
  fitted on the page's ink (`staves.fit_staff`); a box without a staff in it is not read and
  is flagged on its system; five-line staves without a box are found from their lines
  (`missed_staves`) and flagged;
- systems: neighbouring staves are of one system by the model's system boxes, checked
  against the line that joins a system's staves at its left edge, brackets and braces, and
  the barline positions (`form_systems`); what contradicts the model goes into the system's
  `flags`;
- barlines: candidates are the barline boxes and the edges of the bar boxes on each staff; a
  candidate is confirmed on a staff when a vertical stroke at most a staff space away covers
  the staff from its top to its bottom line (`strokes_at`); a column of the system is a
  barline when it is confirmed on at least half of the system's staves (on both staves of a
  two-staff system; the vote across the rows), and it then crosses every staff of the
  system. Its kind comes from its strokes and the repeat dots beside them. A line that joins
  the staves at the system's left edge is the system's "start" barline;
- cells: one per staff and bar (`derive_cells`). The stretch after a system's last barline is
  a cell (a bar that continues on the next system) when the bar boxes cover it on most of the
  system's staves, else a trailing region (courtesy signs), which is no cell;
- groups from bracket and brace boxes, text blocks with their roles and owners
  (`assign_text_owners`).
"""

from __future__ import annotations

import math
import statistics

import numpy as np

from scorista import __version__
from scorista.formats import geometry as geo
from scorista.formats.schema import LAYOUT, VERSION

from .staves import STRIP_SPACES, StaffFitError, comb, fit_staff, staff_space_of

STRUCTURE_SCORE = 0.5  # staves, systems, bars, groups, text
BARLINE_SCORE = 0.25  # barline strokes (confirmed on the pixels afterwards)
NMS_IOU = 0.5
STROKE_COVER = 0.8  # share of a column between top and bottom line that a barline inks
JOIN_COVER = 0.9  # share of the gap between two staves inked by a barline drawn through
CLUSTER_SPACES = 0.75  # candidates closer than this (staff spaces) are one column
SEARCH_SPACES = 1.0  # a candidate's stroke may be this far from it
GROUP_GAP_SPACES = 0.8  # strokes of one barline (double, final, repeat) are this close
FIRST_BAR_SPACES = 3.0  # the first bar (clef and more) is at least this long
MIN_BAR_SPACES = 1.5  # two barlines closer than this are one
TAIL_SPACES = 1.5  # a stretch after the last barline shorter than this is no bar
LEFT_SPACES = 2.0  # a line joining two staves is looked for this far left of their start
ALIGN_SPACES = 0.5  # barlines of two staves this close stand in one column
MISSED_STRIPS = 12  # strips across the page searched for a staff without a box
MISSED_COMB = 2.5  # comb score (of at most 5) of a strip that shows five lines
MISSED_SHARE = 0.6  # share of the strips that must show them at one height
DYNAMIC_MAX_SPACES = 3.0  # an expression text this wide or narrower is a dynamic
ROLE = {
    "text_title": "title",
    "text_composer": "composer",
    "text_tempo": "tempo",
    "text_instrument": "instrument_name",
    "text_lyric": "lyric",
    "text_bar_number": "bar_number",
    "text_other": "other",
}
PIPELINE = "scorista.pipeline"


def r2(v: float) -> float:
    return round(float(v), 2) or 0.0


def iou(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def nms(boxes: list[dict], iou_min: float = NMS_IOU) -> list[dict]:
    kept: list[dict] = []
    for b in sorted(boxes, key=lambda b: -b["score"]):
        if all(iou(b["box"], k["box"]) < iou_min for k in kept):
            kept.append(b)
    return kept


def clip_box(box, width: int, height: int) -> list[float]:
    x0, y0, x1, y1 = box
    return [r2(max(0, x0)), r2(max(0, y0)), r2(min(width, x1)), r2(min(height, y1))]


# ---------------------------------------------------------------- staff helpers


def top(st, x):
    return geo.line_y(st["lines"][0], x)


def bottom(st, x):
    return geo.line_y(st["lines"][4], x)


def middle(st, x):
    return geo.line_y(st["lines"][2], x)


def x_range(st):
    return geo.staff_x_range(st)


def staff_dict(sid: str, lines, by: str, score) -> dict:
    return {
        "id": sid,
        "part": None,
        "lines": lines,
        "staff_space": r2(staff_space_of(lines)),
        "by": by,
        "score": score,
    }


# ---------------------------------------------------------------- barline strokes


def _coverage(ink: np.ndarray, cols: np.ndarray, y_top: np.ndarray, y_bot: np.ndarray):
    """Share of ink in each column between y_top and y_bot (per column)."""
    h = ink.shape[0]
    out = np.zeros(len(cols))
    for i, (c, a, b) in enumerate(zip(cols, y_top, y_bot, strict=True)):
        a, b = max(0, round(a)), min(h, round(b) + 1)
        if 0 <= c < ink.shape[1] and b > a:
            out[i] = ink[a:b, c].mean()
    return out


def strokes_at(ink: np.ndarray, st: dict, x: float, reach: float) -> list[tuple[int, int]]:
    """Vertical strokes [c0, c1) within `reach` px of x that cover the staff from its top to
    its bottom line (at least STROKE_COVER of each column), left to right."""
    cols = np.arange(math.floor(x - reach), math.ceil(x + reach) + 1)
    cov = _coverage(ink, cols, top(st, x) + 0 * cols, bottom(st, x) + 0 * cols)
    on = np.concatenate([[False], cov >= STROKE_COVER, [False]]).astype(np.int8)
    starts = np.flatnonzero(np.diff(on) == 1)
    ends = np.flatnonzero(np.diff(on) == -1)
    return [(int(cols[a]), int(cols[b - 1]) + 1) for a, b in zip(starts, ends, strict=True)]


def stroke_group(ink: np.ndarray, st: dict, x: float) -> list[tuple[int, int]] | None:
    """The strokes of the barline nearest x on one staff: the stroke nearest x within a
    staff space and its neighbours less than GROUP_GAP_SPACES apart; None when none."""
    s = st["staff_space"]
    found = strokes_at(ink, st, x, (SEARCH_SPACES + 2 * GROUP_GAP_SPACES) * s)
    near = [k for k in found if abs((k[0] + k[1]) / 2 - x) <= SEARCH_SPACES * s]
    if not near:
        return None
    i = found.index(min(near, key=lambda k: abs((k[0] + k[1]) / 2 - x)))
    lo = hi = i
    while lo > 0 and found[lo][0] - found[lo - 1][1] < GROUP_GAP_SPACES * s:
        lo -= 1
    while hi < len(found) - 1 and found[hi + 1][0] - found[hi][1] < GROUP_GAP_SPACES * s:
        hi += 1
    return found[lo : hi + 1]


def _dots(ink: np.ndarray, st: dict, xa: float, xb: float) -> bool:
    """Repeat dots between page x xa and xb: ink in both spaces next to the middle line."""
    s = st["staff_space"]
    half = max(1, round(0.2 * s))
    best = 0.0
    for x in range(round(xa), round(xb) + 1):
        if not half <= x < ink.shape[1] - half:
            continue
        fills = []
        for k in (1, 2):  # spaces between lines 1-2 and 2-3 (0 = top line)
            y = round((geo.line_y(st["lines"][k], x) + geo.line_y(st["lines"][k + 1], x)) / 2)
            fills.append(ink[y - half : y + half + 1, x - half : x + half + 1].mean())
        best = max(best, min(fills))
    return best >= 0.6


def barline_kind(ink: np.ndarray, st: dict, group: list[tuple[int, int]]) -> str:
    s = st["staff_space"]
    widths = [b - a for a, b in group]
    left = _dots(ink, st, group[0][0] - 1.3 * s, group[0][0] - 0.3 * s)
    right = _dots(ink, st, group[-1][1] + 0.3 * s, group[-1][1] + 1.3 * s)
    if left and right:
        return "repeat_both"
    if right:
        return "repeat_start"
    if left:
        return "repeat_end"
    if len(group) == 1:
        return "single"
    if len(group) == 2 and widths[1] >= 1.8 * widths[0]:
        return "final"
    return "double"


# ---------------------------------------------------------------- systems and barlines


def _start_line(ink: np.ndarray, staves: list[dict]) -> dict | None:
    """The line that joins a system's staves at its left edge, if printed."""
    if len(staves) < 2:
        return None
    s = statistics.median(st["staff_space"] for st in staves)
    x0 = min(x_range(st)[0] for st in staves)
    cols = np.arange(math.floor(x0 - 0.5 * s), math.ceil(x0 + 0.5 * s) + 1)
    first, last = staves[0], staves[-1]
    t, b = top(first, x0), bottom(last, x0)
    cov = _coverage(ink, cols, t + 0 * cols, b + 0 * cols)
    # a column inked beyond both outer lines belongs to a bracket or brace (the start line
    # ends at them; a bracket's hook passes above or below it, not both)
    above = _coverage(ink, cols, t - 0.45 * s + 0 * cols, t - 0.15 * s + 0 * cols)
    below = _coverage(ink, cols, b + 0.15 * s + 0 * cols, b + 0.45 * s + 0 * cols)
    line = (cov >= STROKE_COVER) & (np.minimum(above, below) < 0.5)
    on = np.concatenate([[False], line, [False]]).astype(np.int8)
    runs = zip(np.flatnonzero(np.diff(on) == 1), np.flatnonzero(np.diff(on) == -1), strict=True)
    # a stroke where the staff lines begin, not one left of them
    runs = [r for r in runs if cols[r[1] - 1] + 1 >= x0 - 1]
    if not runs:
        return None
    a, b = min(runs, key=lambda r: abs((cols[r[0]] + cols[r[1] - 1] + 1) / 2 - x0))
    xa, xb = float(cols[a]), float(cols[b - 1]) + 1
    x = (xa + xb) / 2
    return {
        "kind": "start",
        "crossings": [{"staff": st["id"], "x": r2(x)} for st in staves],
        "ink": [[r2(top(first, x)), r2(bottom(last, x))]],
        "width": r2(xb - xa),
        "by": "rule",
        "score": None,
    }


def _candidates(staves: list[dict], boxes: list[dict]) -> list[tuple[float, float, bool]]:
    """(x, score, from a barline box) of every barline candidate of a system."""
    out = []
    for st in staves:
        xa, xb = x_range(st)
        xm = (xa + xb) / 2
        t, b = top(st, xm), bottom(st, xm)
        for d in boxes:
            x0, y0, x1, y1 = d["box"]
            overlap = min(y1, b) - max(y0, t)
            if d["cls"] == "barline" and d["score"] >= BARLINE_SCORE and overlap >= 0.5 * (b - t):
                out.append(((x0 + x1) / 2, d["score"], True))
            elif d["cls"] == "bar" and d["score"] >= STRUCTURE_SCORE and t <= (y0 + y1) / 2 <= b:
                out += [(x0, d["score"], False), (x1, d["score"], False)]
    return sorted(out)


def _clusters(cands, gap: float):
    groups: list[list] = []
    for c in cands:
        if groups and c[0] - groups[-1][-1][0] <= gap:
            groups[-1].append(c)
        else:
            groups.append([c])
    return groups


def _joined(ink: np.ndarray, upper: dict, lower: dict, cols: list[int]) -> bool:
    """Whether a barline inks the gap between two staves at one of the columns."""
    for c in cols:
        a, b = bottom(upper, c), top(lower, c)
        if b > a and _coverage(ink, np.array([c]), np.array([a]), np.array([b]))[0] >= JOIN_COVER:
            return True
    return False


def find_barlines(ink: np.ndarray, staves: list[dict], boxes: list[dict]) -> list[dict]:
    """Barlines of one system, left to right, without ids."""
    s = statistics.median(st["staff_space"] for st in staves)
    out = []
    start = _start_line(ink, staves)
    if start is not None:
        out.append(start)
    # confirmed on at least half of the staves; on both of a two-staff system
    need = len(staves) if len(staves) <= 2 else math.ceil(len(staves) / 2)
    for cluster in _clusters(_candidates(staves, boxes), CLUSTER_SPACES * s):
        cx = statistics.median(c[0] for c in cluster)
        groups = {}
        for st in staves:
            xa, xb = x_range(st)
            if xa + FIRST_BAR_SPACES * st["staff_space"] < cx <= xb + 0.5 * st["staff_space"]:
                g = stroke_group(ink, st, cx)
                if g is not None:
                    groups[st["id"]] = g
        if len(groups) < need:
            continue
        mids = {sid: (g[0][0] + g[-1][1]) / 2 for sid, g in groups.items()}
        ys = {st["id"]: middle(st, mids.get(st["id"], cx)) for st in staves}
        if len(mids) >= 2:
            yy = np.array([ys[k] for k in mids])
            slope, icpt = np.polyfit(yy, np.array(list(mids.values())), 1)
        else:
            slope, icpt = 0.0, next(iter(mids.values()))
        crossings = []
        for st in staves:
            x = mids.get(st["id"], slope * ys[st["id"]] + icpt)
            xa, xb = x_range(st)
            if xa < x <= xb + st["staff_space"]:
                crossings.append((st, x))
        if not crossings:
            continue
        ink_spans: list[list[float]] = []
        prev = None
        for st, x in crossings:
            t, b = top(st, x), bottom(st, x)
            g = groups.get(st["id"])
            cols = [round(x)] if g is None else [c for a, z in g for c in range(a, z)]
            if prev is not None and _joined(ink, prev, st, cols):
                ink_spans[-1][1] = b
            else:
                ink_spans.append([t, b])
            prev = st
        ref = next(st for st in staves if st["id"] in groups)  # the top confirmed staff
        out.append(
            {
                "kind": barline_kind(ink, ref, groups[ref["id"]]),
                "crossings": [{"staff": st["id"], "x": r2(x)} for st, x in crossings],
                "ink": [[r2(a), r2(b)] for a, b in ink_spans],
                "width": r2(max(g[-1][1] - g[0][0] for g in groups.values())),
                "by": "model",
                "score": round(max(c[1] for c in cluster), 4),
            }
        )
    # left to right on every staff, a bar at least MIN_BAR_SPACES long and the first one at
    # least FIRST_BAR_SPACES (a bracket or brace beside the start line is no barline)
    kept: list[dict] = []
    space = {st["id"]: st["staff_space"] for st in staves}
    for b in out:
        last = {c["staff"]: c["x"] for k in kept for c in k["crossings"]}
        if b["kind"] == "start" or all(
            c["x"] > last.get(c["staff"], -math.inf) + MIN_BAR_SPACES * space[c["staff"]]
            for c in b["crossings"]
        ):
            kept.append(b)
    return kept


def tails(staves: list[dict], barlines: list[dict], boxes: list[dict]) -> set[str]:
    """Staves of a system whose stretch after the last barline is a bar (a cell): the bar
    boxes cover it on most of the system's staves (a vote), and it is long enough."""
    long, votes = [], 0
    for st in staves:
        xs = [
            c["x"]
            for b in barlines
            if b["kind"] != "start"
            for c in b["crossings"]
            if c["staff"] == st["id"]
        ]
        xa, xb = x_range(st)
        last = max(xs) if xs else None
        if last is None:
            long.append(st["id"])
            votes += 1
            continue
        if xb - last < TAIL_SPACES * st["staff_space"]:
            continue
        long.append(st["id"])
        t, b = top(st, xb), bottom(st, xb)
        covered = 0.0
        for d in boxes:
            x0, y0, x1, y1 = d["box"]
            if d["cls"] == "bar" and d["score"] >= STRUCTURE_SCORE and t <= (y0 + y1) / 2 <= b:
                covered += max(0.0, min(x1, xb) - max(x0, last))
        votes += covered >= 0.5 * (xb - last)
    if votes * 2 >= len(staves):
        return set(long)
    # staves without any barline always form one cell
    return {
        st["id"]
        for st in staves
        if not any(
            c["staff"] == st["id"] for b in barlines if b["kind"] != "start" for c in b["crossings"]
        )
    }


# ---------------------------------------------------------------- cells


def opening_repeats(layout: dict, before: list[dict]) -> set[tuple[str, str]]:
    """(staff, barline) of the repeat signs that open a cell without closing one: a barline
    of kind `repeat_start` in `layout` that, in the cells `before` an edit, is the left border
    of a cell of that staff and the right border of none (printed after a stretch of clef, key
    or time signature that belongs to no cell; docs/formats.md, Cell)."""
    kinds = {b["id"]: b["kind"] for s in layout["systems"] for b in s["barlines"]}
    rights = {(c["staff"], c["right"]) for c in before}
    return {
        (c["staff"], c["left"])
        for c in before
        if kinds.get(c["left"]) == "repeat_start" and (c["staff"], c["left"]) not in rights
    }


def derive_cells(
    layout: dict,
    tail: set[str],
    old_cells: list[dict] | None = None,
    before: list[dict] | None = None,
) -> list[dict]:
    """The cells of a layout from its staves and barlines (docs/formats.md, Cell): per staff,
    one cell between each pair of neighbouring borders, and one after the last barline for the
    staves in `tail`. A repeat sign that opened a cell without closing one in the cells
    `before` the edit (default `old_cells`) still does: the cell before it ends at the border
    before it and the stretch between belongs to no cell (`opening_repeats`). A cell keeps the
    id and bar of an old cell with the same staff and borders; new cells get fresh ids."""
    opening = opening_repeats(layout, before if before is not None else old_cells or [])
    old = {(c["staff"], c["left"], c["right"]): c for c in old_cells or []}
    used = all_ids(layout) - {c["id"] for c in old_cells or []}
    taken = {c["id"] for c in old.values()}
    cells, counter = [], 0
    for system in layout["systems"]:
        for st in system["staves"]:
            crossing = [
                b for b in system["barlines"] if any(c["staff"] == st["id"] for c in b["crossings"])
            ]
            left = crossing[0]["id"] if crossing and crossing[0]["kind"] == "start" else None
            borders = [b["id"] for b in crossing if b["kind"] != "start"]
            pairs = []
            for b in borders:
                if (st["id"], b) not in opening:
                    pairs.append((left, b))
                left = b
            if st["id"] in tail or not pairs:
                pairs.append((left, None))
            for lft, rgt in pairs:
                prev = old.get((st["id"], lft, rgt))
                if prev is not None:
                    cells.append({**prev})
                    continue
                counter += 1
                while f"c{counter}" in used or f"c{counter}" in taken:
                    counter += 1
                cid = f"c{counter}"
                used.add(cid)
                cells.append(
                    {
                        "id": cid,
                        "staff": st["id"],
                        "left": lft,
                        "right": rgt,
                        "bar": {"number": None, "index": None, "count": 1},
                    }
                )
    return cells


def tail_staves(layout: dict) -> set[str]:
    """Staves whose last cell has no right barline (a bar continuing on the next system)."""
    last = {}
    for c in layout["cells"]:
        last[c["staff"]] = c
    return {sid for sid, c in last.items() if c["right"] is None}


def all_ids(layout: dict) -> set[str]:
    ids = set()
    for s in layout["systems"]:
        ids.add(s["id"])
        ids.update(st["id"] for st in s["staves"])
        ids.update(b["id"] for b in s["barlines"])
        ids.update(g["id"] for g in s["groups"])
    ids.update(c["id"] for c in layout["cells"])
    ids.update(t["id"] for t in layout["text_blocks"])
    return ids


# ---------------------------------------------------------------- text and groups


def _staff_distance(st: dict, x: float, y: float) -> float:
    xa, xb = x_range(st)
    xc = min(max(x, xa), xb)
    return max(top(st, xc) - y, y - bottom(st, xc), 0.0)


def assign_text_owners(layout: dict) -> None:
    """Set the owner of every text block from its role and box (docs/formats.md, Text block):
    title, composer and other text to the page; an instrument name to the nearest staff; a bar
    number to the nearest system; tempo to the top staff of the nearest system; dynamics,
    directions and lyrics to the nearest staff (the upper one of two equally near); those four
    to the cell under the box's centre on that staff, else to the staff."""
    idx = geo.LayoutIndex(layout)
    staves = [st for s in layout["systems"] for st in s["staves"]]
    for t in layout["text_blocks"]:
        x = (t["box"][0] + t["box"][2]) / 2
        y = (t["box"][1] + t["box"][3]) / 2
        role = t["role"]
        if role in ("title", "composer", "other") or not staves:
            t["owner"] = None
            continue
        if role == "bar_number":
            sys_ = min(
                layout["systems"],
                key=lambda s: min(_staff_distance(st, x, y) for st in s["staves"]),
            )
            t["owner"] = sys_["id"]
            continue
        if role == "tempo":
            sys_ = min(
                layout["systems"],
                key=lambda s: min(_staff_distance(st, x, y) for st in s["staves"]),
            )
            st = sys_["staves"][0]
        else:
            st = min(staves, key=lambda st: (round(_staff_distance(st, x, y), 1), top(st, x)))
        if role == "instrument_name":
            t["owner"] = st["id"]
            continue
        t["owner"] = idx.cell_at(st["id"], x) or st["id"]


def text_blocks(boxes: list[dict], space: float, width: int, height: int) -> list[dict]:
    out = []
    for d in nms(
        [b for b in boxes if b["cls"].startswith("text_") and b["score"] >= STRUCTURE_SCORE]
    ):
        box = clip_box(d["box"], width, height)
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        if d["cls"] == "text_expression":
            role = "dynamic" if box[2] - box[0] <= DYNAMIC_MAX_SPACES * space else "direction"
        else:
            role = ROLE[d["cls"]]
        out.append(
            {
                "id": "",
                "box": box,
                "role": role,
                "owner": None,
                "by": "model",
                "score": round(d["score"], 4),
            }
        )
    out.sort(key=geo.text_order_key)
    for k, t in enumerate(out, start=1):
        t["id"] = f"t{k}"
    return out


def groups_of(boxes: list[dict], systems: list[dict], width: int, height: int) -> None:
    """Brackets and braces into the groups of the system whose staves they span."""
    for d in nms(
        [b for b in boxes if b["cls"] in ("bracket", "brace") and b["score"] >= STRUCTURE_SCORE]
    ):
        x0, y0, x1, y1 = d["box"]
        best = None
        for s in systems:
            inside = [
                i
                for i, st in enumerate(s["staves"])
                if y0 - 0.5 * st["staff_space"]
                <= middle(st, x_range(st)[0])
                <= y1 + 0.5 * st["staff_space"]
            ]
            if inside and (best is None or len(inside) > len(best[1])):
                best = (s, inside)
        if best is None:
            continue
        s, inside = best
        run = s["staves"][inside[0] : inside[-1] + 1]
        s["groups"].append(
            {
                "id": "",
                "kind": d["cls"],
                "staves": [st["id"] for st in run],
                "box": clip_box(d["box"], width, height),
                "by": "model",
                "score": round(d["score"], 4),
            }
        )


# ---------------------------------------------------------------- staves into systems


def missed_staves(ink: np.ndarray, staves: list[dict]) -> list[dict]:
    """Five-line staves the layout model gave no staff box (`by` "rule"): searched in the
    gaps between the staves found, and above and below them, where the rows of at least
    `MISSED_SHARE` of the strips across the staves' width show five evenly spaced lines at
    one height (a comb, as `staves.fit_staff` fits them); each is then fitted like a model's
    staff. Ledger lines, beams and text do not run across the page in five lines. A gap is
    searched again after a staff is found in it (two neighbouring staves may be missing)."""
    found: list[dict] = []
    while new := _missed_once(ink, staves + found):
        found += new
    return found


def _missed_once(ink: np.ndarray, staves: list[dict]) -> list[dict]:
    """At most one missed staff per gap (`missed_staves`)."""
    if not staves:
        return []
    s = statistics.median(st["staff_space"] for st in staves)
    xa = statistics.median(x_range(st)[0] for st in staves)
    xb = statistics.median(x_range(st)[1] for st in staves)
    w = max(4, round(STRIP_SPACES * s))
    cols = np.linspace(xa + FIRST_BAR_SPACES * s, xb - w - s, MISSED_STRIPS).round().astype(int)
    order = sorted(staves, key=lambda st: middle(st, (xa + xb) / 2))
    edges = [0.0]
    for st in order:
        edges += [top(st, (xa + xb) / 2) - s, bottom(st, (xa + xb) / 2) + s]
    edges.append(float(ink.shape[0]))
    out = []
    for a, b in zip(edges[0::2], edges[1::2], strict=True):
        a, b = max(0, math.floor(a)), min(ink.shape[0], math.ceil(b))
        if b - a < 6 * s or xb - xa < 16 * s:
            continue
        rows = ink[a:b].astype(np.float32)
        tops_ = np.arange(0.0, b - a - 4.4 * s, 0.5)
        spaces = s * np.linspace(0.9, 1.1, 9)
        # per top, the strips that show five lines there (within half a staff space)
        reach = max(1, round(s))  # half a staff space in steps of 0.5 px
        votes = np.zeros(len(tops_))
        for c in cols:
            good = comb(rows[:, c : c + w].mean(1), tops_, spaces).max(1) >= MISSED_COMB
            near = np.convolve(good, np.ones(2 * reach + 1), "same") > 0
            votes += near
        if not len(votes) or votes.max() < MISSED_SHARE * len(cols):
            continue
        best = np.flatnonzero(votes == votes.max())
        run = best[: 1 + int(np.argmax(np.diff(best, append=best[-1] + 2) > 1))]  # the first
        y0 = a + float(tops_[run[len(run) // 2]])
        try:
            lines = fit_staff(ink, (xa, y0, xb, y0 + 4 * s), s)
        except StaffFitError:
            continue
        st = staff_dict("", lines, "rule", None)
        xm = (xa + xb) / 2
        if x_range(st)[1] - x_range(st)[0] >= 0.5 * (xb - xa) and not any(
            abs(middle(o, xm) - middle(st, xm)) < 2 * s for o in staves
        ):
            out.append(st)
    return out


def note_lost_staves(systems: list[dict], found: list[dict], unread: list) -> None:
    """Flag, on their systems, the staves found without a staff box (`missed_staves`) and the
    staff boxes in which no five-line staff was found (a one-line percussion staff, a staff
    too faint to fit): those are not read, and must not be lost without a word. A box goes
    to the system whose staves' vertical span holds its centre, else to the nearest."""
    new = {id(st) for st in found}
    for sy in systems:
        n = sum(id(st) in new for st in sy["staves"])
        if n:
            sy["flags"].append(
                f"{n} staff(s) found from their lines; the layout model gave them no staff box"
            )
            sy["by"], sy["score"] = "rule", None
    for box in unread:
        y = (box[1] + box[3]) / 2

        def far(sy, y=y):
            xs = [sum(x_range(st)) / 2 for st in sy["staves"]]
            t = min(top(st, x) for st, x in zip(sy["staves"], xs, strict=True))
            b = max(bottom(st, x) for st, x in zip(sy["staves"], xs, strict=True))
            return max(t - y, y - b, 0.0)

        if systems:
            sy = min(systems, key=far)
            sy["flags"].append(
                f"a staff box at y {round(box[1])}-{round(box[3])} holds no five-line staff "
                "(a one-line staff?); it is not read"
            )
            sy["by"], sy["score"] = "rule", None


def same_ends(ink: np.ndarray, staves: list[dict]) -> None:
    """Give the staves of one system the same ends: a staff whose lines were fitted more than a
    staff space short of the system's (the median of its staves' ends; the lines of a scan
    can fade or break near the margin) is fitted again over the system's x range, so that
    every barline of the system crosses it and all its staves share one grid of bars."""
    if len(staves) < 2:
        return
    xa = statistics.median(x_range(st)[0] for st in staves)
    xb = statistics.median(x_range(st)[1] for st in staves)
    for st in staves:
        a, b = x_range(st)
        s = st["staff_space"]
        if a <= xa + s and b >= xb - s:
            continue
        box = (a, top(st, a), b, bottom(st, b))
        try:
            st["lines"] = fit_staff(ink, box, s, x_range=(min(a, xa), max(b, xb)))
        except StaffFitError:
            continue
        st["staff_space"] = r2(staff_space_of(st["lines"]))


def _system_boxes_of(st: dict, system_boxes: list[dict]) -> set[int]:
    """The system boxes that hold a staff: its middle line within a staff space of the box,
    and more than half its width inside."""
    xa, xb = x_range(st)
    y, s = middle(st, (xa + xb) / 2), st["staff_space"]
    return {
        k
        for k, b in enumerate(system_boxes)
        if b["box"][1] - s <= y <= b["box"][3] + s
        and min(b["box"][2], xb) - max(b["box"][0], xa) > 0.5 * (xb - xa)
    }


def _joined_at_left(ink: np.ndarray, upper: dict, lower: dict) -> bool:
    """Whether a vertical line at the two staves' common left edge inks the gap between them:
    the system's start line, or a bracket just left of it. Staves whose lines begin more than
    a staff space apart are not of one system."""
    s = (upper["staff_space"] + lower["staff_space"]) / 2
    xu, xl = x_range(upper)[0], x_range(lower)[0]
    if abs(xu - xl) > s:
        return False
    x0 = (xu + xl) / 2
    a, b = bottom(upper, x0), top(lower, x0)
    if b <= a:
        return False
    cols = np.arange(math.floor(x0 - LEFT_SPACES * s), math.ceil(x0 + 0.5 * s) + 1)
    return bool((_coverage(ink, cols, a + 0 * cols, b + 0 * cols) >= STROKE_COVER).any())


def _in_group(boxes: list[dict], upper: dict, lower: dict) -> bool:
    """Whether a bracket or brace box spans the middle lines of both staves."""
    ya, yb = middle(upper, x_range(upper)[0]), middle(lower, x_range(lower)[0])
    s = min(upper["staff_space"], lower["staff_space"])
    return any(
        d["cls"] in ("bracket", "brace")
        and d["score"] >= STRUCTURE_SCORE
        and d["box"][1] - 0.5 * s <= ya
        and yb <= d["box"][3] + 0.5 * s
        for d in boxes
    )


def bar_xs(ink: np.ndarray, st: dict, boxes: list[dict]) -> list[float]:
    """x of the barlines confirmed on one staff alone, after its first bar and before its
    end (a system's last barline is at the same x on every system of a justified page)."""
    s = st["staff_space"]
    xa, xb = x_range(st)
    out = []
    for cluster in _clusters(_candidates([st], boxes), CLUSTER_SPACES * s):
        cx = statistics.median(c[0] for c in cluster)
        if xa + FIRST_BAR_SPACES * s < cx < xb - TAIL_SPACES * s:
            g = stroke_group(ink, st, cx)
            if g is not None:
                out.append((g[0][0] + g[-1][1]) / 2)
    return out


def bars_aligned(xs_a: list[float], xs_b: list[float], space: float) -> bool | None:
    """Whether two staves' barlines stand at the same x (staves of one system), do not (staves
    of two systems), or None when either has fewer than two or the share is in between."""
    if min(len(xs_a), len(xs_b)) < 2:
        return None
    hits = sum(any(abs(a - b) <= ALIGN_SPACES * space for b in xs_b) for a in xs_a)
    share = hits / max(len(xs_a), len(xs_b))
    if share >= 0.6:
        return True
    if share <= 0.3:
        return False
    return None


def same_system(box: int, line: bool, group: bool, aligned: bool | None) -> tuple[bool, str]:
    """Whether two neighbouring staves are of one system, and what contradicts it ("" when
    nothing does). `box`: 1 when one of the layout model's system boxes holds both, -1 when
    each is in a box but none holds both, 0 when one is in none; `line`: a line joins them at
    their left edge; `group`: a bracket or brace spans both; `aligned`: `bars_aligned`."""
    if line or group:
        if box == -1:
            return True, "the layout model split a system that a line or bracket joins"
        return True, ""
    if box == 1:
        if aligned is False:
            return False, (
                "the layout model joined staves that no line joins and whose barlines do not "
                "align; split"
            )
        return True, ""
    if box == -1:  # barlines of two systems can align by chance (a justified page)
        return False, ""
    if aligned:
        return True, "staves joined only by their barlines, which align"
    return False, ""


def form_systems(ink: np.ndarray, staves: list[dict], boxes: list[dict]) -> list[dict]:
    """The page's staves (with lines) grouped into systems, top to bottom: {staves, by, score,
    flags}. Neighbouring staves are of one system by `same_system`: the layout model's system
    boxes first, checked against the line that joins a system's staves at its left edge (or a
    bracket or brace) and against the barlines, which stand at the same x on every staff of a
    system. A system is the model's (`by` "model", its box's score) when one of its boxes
    holds exactly its staves and nothing contradicts it; otherwise it is the rules' (`by`
    "rule", score None), and `flags` says what was doubtful."""
    system_boxes = nms([b for b in boxes if b["cls"] == "system" and b["score"] >= STRUCTURE_SCORE])
    order = sorted(staves, key=lambda st: middle(st, sum(x_range(st)) / 2))
    held = [_system_boxes_of(st, system_boxes) for st in order]
    xs = [bar_xs(ink, st, boxes) for st in order]
    runs: list[list[int]] = []
    flags: list[list[str]] = []
    for i, st in enumerate(order):
        same, doubt = False, ""
        if i:
            up = order[i - 1]
            box = 0 if not (held[i - 1] and held[i]) else (1 if held[i - 1] & held[i] else -1)
            same, doubt = same_system(
                box,
                _joined_at_left(ink, up, st),
                _in_group(boxes, up, st),
                bars_aligned(xs[i - 1], xs[i], (up["staff_space"] + st["staff_space"]) / 2),
            )
        if same:
            runs[-1].append(i)
        else:
            runs.append([i])
            flags.append([])
        if doubt:  # on both systems when it is a break
            flags[-1].append(doubt)
            if not same:
                flags[-2].append(doubt)
    out = []
    for run, why in zip(runs, flags, strict=True):
        inside = set.intersection(*(held[i] for i in run))
        others = set().union(*(held[j] for j in range(len(order)) if j not in run))
        exact = sorted(inside - others)
        if not inside:
            why.append("no system box of the layout model holds these staves")
        if exact and not why:
            score = round(system_boxes[exact[0]]["score"], 4)
            out.append({"staves": [order[i] for i in run], "by": "model", "score": score})
        else:
            out.append({"staves": [order[i] for i in run], "by": "rule", "score": None})
        out[-1]["flags"] = why
    return out


# ---------------------------------------------------------------- the whole layout


def build_layout(
    ink: np.ndarray, boxes: list[dict], page_id: str, producer: dict, space: float
) -> dict:
    """layout.json of a page from the layout model's boxes and the page's ink mask."""
    height, width = ink.shape
    staves, unread = [], []
    for d in nms([b for b in boxes if b["cls"] == "staff" and b["score"] >= STRUCTURE_SCORE]):
        try:
            lines = fit_staff(ink, d["box"], space)
        except StaffFitError:
            unread.append(d["box"])
            continue
        st = staff_dict("", lines, "model", round(d["score"], 4))
        # two boxes on one staff: keep the better one
        xm = sum(x_range(st)) / 2
        if any(abs(middle(o, xm) - middle(st, xm)) < 2 * st["staff_space"] for o in staves):
            continue
        staves.append(st)
    found = missed_staves(ink, staves)
    systems = form_systems(ink, staves + found, boxes)
    note_lost_staves(systems, found, unread)
    for s in systems:
        same_ends(ink, s["staves"])

    counters = {"sy": 0, "st": 0, "b": 0, "g": 0}

    def new(prefix):
        counters[prefix] += 1
        return f"{prefix}{counters[prefix]}"

    out_systems, tail = [], set()
    for s in systems:
        for st in s["staves"]:
            st["id"] = new("st")
        barlines = find_barlines(ink, s["staves"], boxes)
        for b in barlines:
            b["id"] = new("b")
        tail |= tails(s["staves"], barlines, boxes)
        out_systems.append(
            {
                "id": new("sy"),
                "staves": s["staves"],
                "barlines": [
                    {"id": b["id"], **{k: v for k, v in b.items() if k != "id"}} for b in barlines
                ],
                "groups": [],
                "by": s["by"],
                "score": s["score"],
                **({"flags": s["flags"]} if s["flags"] else {}),
            }
        )
    groups_of(boxes, out_systems, width, height)
    for s in out_systems:
        for g in s["groups"]:
            g["id"] = new("g")
    rule_made = any(
        o["by"] == "rule" for s in out_systems for o in [s, *s["staves"], *s["barlines"]]
    )
    layout = {
        "format": LAYOUT,
        "version": VERSION,
        "page": page_id,
        "kind": "prediction",
        "producer": producer,
        "edited_by": [{"kind": "rule", "name": PIPELINE}] if rule_made else [],
        "systems": out_systems,
        "cells": [],
        "text_blocks": text_blocks(boxes, space, width, height),
    }
    layout["cells"] = derive_cells(layout, tail)
    assign_text_owners(layout)
    return layout


def producer(name: str) -> dict:
    return {"kind": "model", "name": PIPELINE, "version": f"{__version__} {name}"}
