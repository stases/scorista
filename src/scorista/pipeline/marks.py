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
- geometry of strokes and curves, from the box and the ink inside it (`geometry_from_box`): a
  stem is a vertical stroke through the box's middle; a ledger line a horizontal one; a beam
  a stroke from corner to corner, rising or falling as its ink shows, as thick as a beam; a
  hairpin two strokes from its tip; a curve a symmetric arc bulging up or down as its ink
  shows. The box of the mark is the box the geometry implies (equal to the detection's box
  to 0.01 px).
- staff from the strip, cell from the anchor (docs/formats.md, Ownership), a fresh random id,
  `by` "model" and the score.

What the reader cannot see is not invented: `open` is empty (the reader does not report a
curve cut by a system break), and the slant of a beam is only told apart from its ink.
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


def _rising(ink, box) -> bool | None:
    """Whether the ink in a box runs from bottom left to top right (None: no telling)."""
    x0, y0, x1, y1 = box
    qw, qh = (x1 - x0) / 4, (y1 - y0) / 2
    up = _ink(ink, x0, y1 - qh, x0 + qw, y1) + _ink(ink, x1 - qw, y0, x1, y0 + qh)
    down = _ink(ink, x0, y0, x0 + qw, y0 + qh) + _ink(ink, x1 - qw, y1 - qh, x1, y1)
    if abs(up - down) < 0.1:
        return None
    return up > down


def geometry_from_box(cls: str, box, space: float, ink: np.ndarray | None = None):
    """(geometry, box) of a mark of class `cls` detected in `box`; geometry is None for a
    glyph. `ink` (the page's ink mask) decides the slant of beams and the bulge of curves."""
    fam = family(cls)
    x0, y0, x1, y1 = (float(v) for v in box)
    w, h = max(x1 - x0, 0.02), max(y1 - y0, 0.02)
    xc, yc = (x0 + x1) / 2, (y0 + y1) / 2
    if fam in STROKE_FAMILIES:
        if fam == "stem":
            geom = {"kind": "segments", "segments": [[[xc, y0], [xc, y1]]], "offset": [w / 2, 0]}
        elif fam == "ledger" or (fam == "beam" and h <= BEAM_THICKNESS * space * 1.2):
            geom = {"kind": "segments", "segments": [[[x0, yc], [x1, yc]]], "offset": [0, h / 2]}
        elif fam == "beam":
            t = BEAM_THICKNESS * space / 2
            rise = _rising(ink, box)
            a, b = (y1 - t, y0 + t) if rise else (y0 + t, y1 - t)
            if rise is None:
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
        geometry, box = geometry_from_box(cls, box, staff["staff_space"], ink)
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
        out.append(
            make_mark(
                cls,
                d["box"],
                idx.staves[staff_ids[d["staff"]]],
                idx,
                position=position,
                score=round(float(d["score"]), 4),
                ink=ink,
                mark_id=fresh_id(used, rng),
            )
        )
    return out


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
