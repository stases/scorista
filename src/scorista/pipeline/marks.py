"""From the reader's detections to the marks of symbols.json.

The reader (`scorista.reader.predict`) gives each detection as a class, an upright box in page
pixels, a score and the index of the staff whose strip found it. A mark of symbols.json needs
more, which this module derives:

- class and position: a notehead class carries its staff position (`notehead.black_p+03` is
  `notehead.black` at +3); beyond the class range (`_above`, `_below`) the position is
  measured from the staff lines at the box centre. Clefs and accidentals get the position of
  the line or space they refer to, measured at the box centre and moved by the offset of
  their glyph's origin from the centre (`ORIGIN_OFFSET`, staff positions, medians over 123
  rendered training pages); a clef's position is rounded to a line (an even position).
- geometry of strokes and curves, measured on the ink inside the box (`geometry_from_box`):
  a stem is the vertical stroke through the columns its ink fills; a beam the straight line
  between the corners of its box on the diagonal its ink slants along (`_beam`); a curve a
  symmetric arc between the bottom (or top) corners of its box, bulging up or down as its
  ink shows. A ledger line is a horizontal stroke and a hairpin two strokes from its tip.
  Where the pixels show too little, beams are level. The box of the mark is the box the
  geometry implies.
- open sides (`open_sides`): a curve that starts left of every notehead of its staff comes
  from the system before ("left"); one that ends more than a staff space right of every
  notehead goes on to the next system ("right").
- notehead boxes narrowed to the columns their ink fills (`head_columns`);
- staff from the strip, cell from the anchor (docs/formats.md, Ownership), a fresh random id,
  `by` "model" and the score.
"""

from __future__ import annotations

import random

import numpy as np

from scorista.formats import geometry as geo
from scorista.formats.schema import CURVE_FAMILIES, STROKE_FAMILIES, family

from .layout import r2

# (truth position) - (position measured at the box centre), in staff positions; looked up by
# the class, then by the class without its last part (clef.g.change -> clef.g)
ORIGIN_OFFSET = {
    "accidental.flat": -1.11,
    "accidental.doubleflat": -1.11,
    "clef.g": -1.76,
    "clef.f": 1.32,
    "clef.f.change": 1.04,
}
BEAM_THICKNESS = 0.5  # staff spaces
HAIRPIN_HALF = 0.06  # staff spaces: half the thickness of a hairpin line
CURVE_WIDTH = 0.25  # staff spaces: thickness of a slur in its middle


def decode(name: str) -> tuple[str, int | None]:
    """(class, position from the class or None) of a reader class name."""
    if "_" not in name:
        return name, None
    base, suffix = name.split("_", 1)
    if suffix.startswith("p"):
        return base, int(suffix[1:])
    return base, None  # _above, _below: beyond the class range


def _offset(cls: str) -> float:
    while cls:
        if cls in ORIGIN_OFFSET:
            return ORIGIN_OFFSET[cls]
        cls = cls.rsplit(".", 1)[0] if "." in cls else ""
    return 0.0


def position_of(cls: str, staff: dict, box, given: int | None = None) -> int | None:
    """Staff position of a mark of class `cls` on `staff`; None for families without one."""
    fam = family(cls)
    if fam == "notehead":
        return given if given is not None else geo.measured_position(staff, box)
    if fam not in ("clef", "accidental"):
        return None
    raw = geo.raw_position(staff, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2) + _offset(cls)
    return 2 * round(raw / 2) if fam == "clef" else round(raw)


def _ink(ink: np.ndarray | None, x0, y0, x1, y1) -> float:
    if ink is None:
        return 0.0
    h, w = ink.shape
    a, b = max(0, int(x0)), min(w, int(np.ceil(x1)))
    c, d = max(0, int(y0)), min(h, int(np.ceil(y1)))
    return float(ink[c:d, a:b].mean()) if b > a and d > c else 0.0


def _runs(col: np.ndarray, top: int) -> list[tuple[float, int]]:
    """(centre y, length) of each run of ink in a column of pixels starting at row `top`."""
    on = np.concatenate([[0], col.astype(np.int8), [0]])
    d = np.diff(on)
    return [
        (top + (a + b) / 2, int(b - a))
        for a, b in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1), strict=True)
    ]


def _robust_poly(x, y, degree: int, tol: float):
    """Polynomial fit that drops points further than `tol` from it, in turn."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    keep = np.ones(len(x), bool)
    for _ in range(6):
        coef = np.polyfit(x[keep], y[keep], degree)
        new = np.abs(np.polyval(coef, x) - y) <= tol
        if new.sum() < degree + 3 or (new == keep).all():
            break
        keep = new
    return np.polyfit(x[keep], y[keep], degree), keep


def _rows(box, h: int) -> tuple[int, int]:
    return max(0, int(np.floor(box[1]))), min(h, int(np.ceil(box[3])))


def _stem(ink, box):
    """x and width of the stem's ink in its box: the columns inked over most of its height."""
    r0, r1 = _rows(box, ink.shape[0])
    cols = range(max(0, int(box[0])), min(ink.shape[1], int(np.ceil(box[2]))))
    full = [c for c in cols if r1 > r0 and ink[r0:r1, c].mean() >= 0.5]
    if not full:
        return None
    return (full[0] + full[-1] + 1) / 2, full[-1] + 1 - full[0]


def _beam(ink, box, space: float):
    """(left y, right y, half thickness) of a slanted beam, or None for a level one (or when
    the pixels show too little): its slant is that of the straight line through the centres
    of the beam-thick runs of ink in the box's columns (stems at its ends left out), its ends
    are the box's corners on that diagonal, moved inwards by half the measured thickness.
    (Ends taken from the fitted line itself were nearer the true ends but read fewer bars
    right: scripts/pipeline_check/geometry.py.)"""
    x0, x1 = box[0], box[2]
    w = x1 - x0
    r0, r1 = _rows(box, ink.shape[0])
    xs, ys, lens = [], [], []
    for c in range(int(np.ceil(x0 + 0.08 * w)), int(np.floor(x1 - 0.08 * w))):
        if not 0 <= c < ink.shape[1]:
            continue
        for yc, n in _runs(ink[r0:r1, c], r0):
            if 0.25 * space <= n <= 0.9 * space:
                xs.append(c + 0.5)
                ys.append(yc)
                lens.append(n)
    if len(xs) < 4:
        return None
    (slope, _), keep = _robust_poly(xs, ys, 1, 0.2 * space)
    y0, y1 = box[1], box[3]
    t = min(float(np.median(np.asarray(lens)[keep])) / 2, (y1 - y0) / 2)
    if abs(slope * w) <= 0.15 * space:
        return None
    return (y0 + t, y1 - t, t) if slope > 0 else (y1 - t, y0 + t, t)


def geometry_from_box(cls: str, box, staff: dict, ink: np.ndarray | None = None):
    """(geometry, box) of a mark of class `cls` detected in `box` on `staff`; geometry is None
    for a glyph. With `ink` (the page's ink mask) stems, beams and the bulge of curves are
    measured on the pixels inside the box (`_stem`, `_beam`); without it, or where the pixels
    show too little, they follow a rule on the box alone."""
    fam = family(cls)
    space = staff["staff_space"]
    x0, y0, x1, y1 = (float(v) for v in box)
    w, h = max(x1 - x0, 0.02), max(y1 - y0, 0.02)
    xc, yc = (x0 + x1) / 2, (y0 + y1) / 2
    if fam in STROKE_FAMILIES:
        if fam == "stem":
            found = _stem(ink, box) if ink is not None else None
            sx, sw = found if found else (xc, w)
            geom = {"kind": "segments", "segments": [[[sx, y0], [sx, y1]]], "offset": [sw / 2, 0]}
        elif fam == "ledger" or (fam == "beam" and h <= BEAM_THICKNESS * space * 1.2):
            geom = {"kind": "segments", "segments": [[[x0, yc], [x1, yc]]], "offset": [0, h / 2]}
        elif fam == "beam":
            found = _beam(ink, box, space) if ink is not None else None
            if found:
                a, b, t = found
            else:
                a = b = yc
                t = h / 2
            geom = {"kind": "segments", "segments": [[[x0, a], [x1, b]]], "offset": [0, t]}
        else:  # hairpin
            t = min(HAIRPIN_HALF * space, h / 4)
            if cls.endswith(".dim"):
                segs = [[[x0, y0 + t], [x1, yc]], [[x0, y1 - t], [x1, yc]]]
            else:
                segs = [[[x0, yc], [x1, y0 + t]], [[x0, yc], [x1, y1 - t]]]
            geom = {"kind": "segments", "segments": segs, "offset": [0, t]}
    elif fam in CURVE_FAMILIES:
        cw = min(CURVE_WIDTH * space, h / 2, w / 2)
        up = _ink(ink, xc - w / 6, y0, xc + w / 6, yc) >= _ink(ink, xc - w / 6, yc, xc + w / 6, y1)
        end, apex = (y1 - cw / 2, y0 + cw / 2) if up else (y0 + cw / 2, y1 - cw / 2)
        c = (apex - 0.25 * end) / 0.75
        p0, p3 = x0 + cw / 2, x1 - cw / 2
        geom = {
            "kind": "curve",
            "points": [[p0, end], [p0 + (p3 - p0) / 4, c], [p3 - (p3 - p0) / 4, c], [p3, end]],
            "width": cw,
        }
    else:
        return None, [r2(v) for v in box]
    geom = _rounded(geom)
    return geom, [r2(v) for v in geo.derived_box(geom)]


def _rounded(geom: dict) -> dict:
    if geom["kind"] == "segments":
        off = [r2(v) for v in geom["offset"]]
        if off == [0.0, 0.0]:
            off = [0.01, 0.0] if geom["offset"][0] else [0.0, 0.01]
        return {
            "kind": "segments",
            "segments": [[[r2(x), r2(y)] for x, y in seg] for seg in geom["segments"]],
            "offset": off,
        }
    return {
        "kind": "curve",
        "points": [[r2(x), r2(y)] for x, y in geom["points"]],
        "width": max(0.01, r2(geom["width"])),
    }


def fresh_id(used: set[str], rng: random.Random) -> str:
    while True:
        mid = f"m{rng.getrandbits(32):08x}"
        if mid not in used:
            used.add(mid)
            return mid


def make_mark(
    cls: str,
    box,
    staff: dict,
    idx: geo.LayoutIndex,
    *,
    position=None,
    score=None,
    by="model",
    ink=None,
    geometry=None,
    mark_id: str,
) -> dict:
    """One mark of symbols.json, its geometry, box, position and cell derived as above."""
    if geometry is None:
        geometry, box = geometry_from_box(cls, box, staff, ink)
    else:
        box = [r2(v) for v in geo.derived_box(geometry)]
    mark = {
        "id": mark_id,
        "cls": cls,
        "box": box,
        "geometry": geometry,
        "open": [],
        "staff": staff["id"],
        "cell": None,
        "position": position_of(cls, staff, box, position),
        "by": by,
        "score": score,
    }
    mark["cell"] = idx.cell_at(staff["id"], geo.anchor(mark)[0])
    return mark


def marks_from_detections(
    dets: list[dict], staff_ids: list[str], layout: dict, ink, used: set[str], rng: random.Random
) -> list[dict]:
    """Marks from reader detections ({cls, box, score, staff (index into staff_ids)})."""
    idx = geo.LayoutIndex(layout)
    out = []
    for d in dets:
        cls, position = decode(d["cls"])
        box = d["box"]
        if family(cls) == "notehead" and ink is not None:
            box = head_columns(ink, box)
        out.append(
            make_mark(
                cls,
                box,
                idx.staves[staff_ids[d["staff"]]],
                idx,
                position=position,
                score=round(float(d["score"]), 4),
                ink=ink,
                mark_id=fresh_id(used, rng),
            )
        )
    open_sides(out, idx)
    return out


def head_columns(ink: np.ndarray, box) -> list[float]:
    """A notehead's box narrowed to the columns its ink fills (more than half way from the
    least inked column, staff lines only, to the most): on scans the reader's boxes are
    wider than the head (it learnt boxes grown by the ink of scan damage), and a stem at the
    head's edge must touch the box's edge."""
    r0, r1 = _rows(box, ink.shape[0])
    c0, c1 = max(0, int(box[0])), min(ink.shape[1], int(np.ceil(box[2])))
    if r1 <= r0 or c1 <= c0:
        return list(box)
    profile = ink[r0:r1, c0:c1].mean(0)
    low, high = float(profile.min()), float(profile.max())
    if high - low < 0.2:
        return list(box)
    cols = np.flatnonzero(profile >= (low + high) / 2)
    if len(cols) < 2:
        return list(box)
    x0, x1 = max(box[0], c0 + cols[0]), min(box[2], c0 + cols[-1] + 1)
    return [float(x0), box[1], float(x1), box[3]]


def open_sides(marks: list[dict], idx: geo.LayoutIndex) -> None:
    """Set `open` of the curves among `marks` that run on past the end of their system: one
    starting left of every notehead of its staff, or ending more than a staff space right of
    every one (staves without noteheads among `marks` are left alone)."""
    heads: dict = {}
    for m in marks:
        if family(m["cls"]) == "notehead":
            lo, hi = heads.get(m["staff"], (m["box"][0], m["box"][2]))
            heads[m["staff"]] = (min(lo, m["box"][0]), max(hi, m["box"][2]))
    for m in marks:
        if family(m["cls"]) not in CURVE_FAMILIES or m["staff"] not in heads:
            continue
        lo, hi = heads[m["staff"]]
        s = idx.staves[m["staff"]]["staff_space"]
        p0, p3 = m["geometry"]["points"][0], m["geometry"]["points"][3]
        m["open"] = [side for side, ok in (("left", p0[0] < lo), ("right", p3[0] > hi + s)) if ok]


def relink(layout: dict, marks: list[dict]) -> list[dict]:
    """Marks with their cells recomputed for `layout`; marks of staves it no longer has are
    left out."""
    idx = geo.LayoutIndex(layout)
    out = []
    for m in marks:
        if m["staff"] not in idx.staves:
            continue
        out.append({**m, "cell": idx.cell_at(m["staff"], geo.anchor(m)[0])})
    return out
