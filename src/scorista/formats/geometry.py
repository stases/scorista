"""Geometry shared by writers, readers and the validator of the stage files.

All coordinates are pixels of the page image, origin at the top left, x to the right and
y downwards. The rules here are the ones docs/formats.md states in words: the box derived
from a mark's geometry, a mark's anchor and canonical order, a staff's line at a given x,
the staff position measured from the lines, the borders and outline of a cell, and the
affine map of a cut.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

Point = tuple[float, float]


# ---- marks ----------------------------------------------------------------------------------
def _bezier_extrema(p0: float, p1: float, p2: float, p3: float) -> list[float]:
    """Parameter values in (0, 1) where one coordinate of a cubic Bezier has an extremum."""
    a = -p0 + 3 * p1 - 3 * p2 + p3
    b = 2 * (p0 - 2 * p1 + p2)
    c = p1 - p0
    if abs(a) < 1e-12:
        roots = [-c / b] if abs(b) > 1e-12 else []
    else:
        disc = b * b - 4 * a * c
        if disc < 0:
            return []
        r = math.sqrt(disc)
        roots = [(-b + r) / (2 * a), (-b - r) / (2 * a)]
    return [t for t in roots if 0 < t < 1]


def bezier_point(points, t: float) -> Point:
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = points
    u = 1 - t
    return (
        u**3 * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t**3 * x3,
        u**3 * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t**3 * y3,
    )


def stroke_outline(p, q, offset) -> list[Point]:
    """The ink of one straight stroke: the quadrilateral p + o, q + o, q - o, p - o, where o
    is the stroke's offset vector (half its width, from the centre line to one edge)."""
    ox, oy = offset
    return [
        (p[0] + ox, p[1] + oy),
        (q[0] + ox, q[1] + oy),
        (q[0] - ox, q[1] - oy),
        (p[0] - ox, p[1] - oy),
    ]


def derived_box(geometry: dict) -> list[float]:
    """The box [x0, y0, x1, y1] a mark's geometry implies (docs/formats.md, "Geometry")."""
    if geometry["kind"] == "segments":
        pts = [c for p, q in geometry["segments"] for c in stroke_outline(p, q, geometry["offset"])]
    else:
        ps, h = geometry["points"], geometry["width"] / 2
        ts = [0.0, 1.0]
        for axis in (0, 1):
            ts += _bezier_extrema(*(p[axis] for p in ps))
        centre = [bezier_point(ps, t) for t in ts]
        pts = [(x + dx, y + dy) for x, y in centre for dx in (-h, h) for dy in (-h, h)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return [min(xs), min(ys), max(xs), max(ys)]


def geometry_points(geometry: dict) -> list:
    if geometry["kind"] == "segments":
        return [p for seg in geometry["segments"] for p in seg]
    return [geometry["points"][0], geometry["points"][3]]


def anchor(mark: dict) -> Point:
    """The point that decides a mark's cell: the centre of its box for a mark without
    geometry, else the leftmost end point of its geometry (the topmost of equals)."""
    if mark["geometry"] is None:
        b = mark["box"]
        return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    return tuple(min(geometry_points(mark["geometry"]), key=lambda p: (p[0], p[1])))


def mark_order_key(mark: dict) -> tuple:
    """Canonical order of marks in symbols.json: by box, then class, then the mark's other
    public fields (everything but its id), so that equal boxes never keep a writer's order."""
    rest = json.dumps({k: v for k, v in mark.items() if k != "id"}, sort_keys=True)
    return (*mark["box"], mark["cls"], rest)


def text_order_key(block: dict) -> tuple:
    """Canonical order of text blocks in layout.json: top to bottom, then left to right."""
    b = block["box"]
    return (b[1], b[0], b[3], b[2])


# ---- staves ---------------------------------------------------------------------------------
def line_y(polyline, x: float) -> float:
    """y of a staff line at `x`, linear between samples and extended along the end segments."""
    pts = polyline
    if x <= pts[0][0]:
        a, b = pts[0], pts[1]
    elif x >= pts[-1][0]:
        a, b = pts[-2], pts[-1]
    else:
        i = next(i for i in range(1, len(pts)) if pts[i][0] >= x)
        a, b = pts[i - 1], pts[i]
    if b[0] == a[0]:
        return a[1]
    return a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])


def staff_space(staff: dict) -> float:
    """Mean distance between neighbouring lines over the staff's samples."""
    lines = staff["lines"]
    gaps = [(lines[4][i][1] - lines[0][i][1]) / 4 for i in range(len(lines[0]))]
    return sum(gaps) / len(gaps)


def staff_x_range(staff: dict) -> tuple[float, float]:
    return staff["lines"][0][0][0], staff["lines"][0][-1][0]


def raw_position(staff: dict, x: float, y: float) -> float:
    """Staff position of the point (x, y), unrounded: between two lines it is interpolated
    between those two lines at x; above the top line or below the bottom line it is
    extrapolated with the outermost gap on that side."""
    ys = [line_y(line, x) for line in staff["lines"]]  # top to bottom: positions 4, 2, 0, -2, -4
    k = 0 if y < ys[0] else 3 if y >= ys[4] else next(i for i in range(4) if ys[i] <= y < ys[i + 1])
    return 4 - 2 * k - 2 * (y - ys[k]) / (ys[k + 1] - ys[k])


def measured_position(staff: dict, box) -> int:
    """Staff position of a mark at the centre of its box, rounded half to even."""
    return round(raw_position(staff, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2))


# ---- layout index ---------------------------------------------------------------------------
@dataclass
class LayoutIndex:
    """Lookups over a layout dict: objects by id and the order of cells per staff."""

    layout: dict
    systems: dict = field(default_factory=dict)  # id -> system
    staves: dict = field(default_factory=dict)  # id -> staff
    staff_system: dict = field(default_factory=dict)  # staff id -> system id
    barlines: dict = field(default_factory=dict)  # id -> barline
    barline_system: dict = field(default_factory=dict)
    groups: dict = field(default_factory=dict)
    cells: dict = field(default_factory=dict)  # id -> cell
    staff_cells: dict = field(default_factory=dict)  # staff id -> [cell ids, file order]
    text_blocks: dict = field(default_factory=dict)

    def __post_init__(self):
        for system in self.layout["systems"]:
            self.systems[system["id"]] = system
            for st in system["staves"]:
                self.staves[st["id"]] = st
                self.staff_system[st["id"]] = system["id"]
            for b in system["barlines"]:
                self.barlines[b["id"]] = b
                self.barline_system[b["id"]] = system["id"]
            for g in system["groups"]:
                self.groups[g["id"]] = g
        for c in self.layout["cells"]:
            self.cells[c["id"]] = c
            self.staff_cells.setdefault(c["staff"], []).append(c["id"])
        for t in self.layout["text_blocks"]:
            self.text_blocks[t["id"]] = t

    def crossing_x(self, barline_id: str, staff_id: str) -> float | None:
        for c in self.barlines[barline_id]["crossings"]:
            if c["staff"] == staff_id:
                return c["x"]
        return None

    def cell_x_range(self, cell_id: str) -> tuple[float, float]:
        """x of a cell's left and right border on its staff: the crossing of its barlines,
        or the start or end of the staff's lines where a border has no barline."""
        cell = self.cells[cell_id]
        x0, x1 = staff_x_range(self.staves[cell["staff"]])
        if cell["left"] is not None:
            x0 = self.crossing_x(cell["left"], cell["staff"])
        if cell["right"] is not None:
            x1 = self.crossing_x(cell["right"], cell["staff"])
        return x0, x1

    def cell_at(self, staff_id: str, x: float) -> str | None:
        """The cell of `staff_id` whose [left, right) border range holds `x`, if any."""
        for cid in self.staff_cells.get(staff_id, []):
            x0, x1 = self.cell_x_range(cid)
            if x0 <= x < x1:
                return cid
        return None

    def cell_region(self, cell_id: str) -> list[Point]:
        """Outline of a cell on the page: its top and bottom line between its borders, with
        every line sample inside, so that a bowed staff stays inside the outline."""
        cell = self.cells[cell_id]
        lines = self.staves[cell["staff"]]["lines"]
        x0, x1 = self.cell_x_range(cell_id)
        out = []
        for k in (0, 4):
            xs = [x0] + [p[0] for p in lines[k] if x0 < p[0] < x1] + [x1]
            out += [(x, line_y(lines[k], x)) for x in xs]
        return out


# ---- cuts -----------------------------------------------------------------------------------
def apply(m, p) -> Point:
    """Apply a 2x3 affine matrix [[a, b, c], [d, e, f]] to a point."""
    return (m[0][0] * p[0] + m[0][1] * p[1] + m[0][2], m[1][0] * p[0] + m[1][1] * p[1] + m[1][2])


def invert(m) -> list[list[float]]:
    """Inverse of a 2x3 affine matrix; raises ZeroDivisionError when it is singular."""
    (a, b, c), (d, e, f) = m
    det = a * e - b * d
    if det == 0 or not math.isfinite(1 / det):
        raise ZeroDivisionError("singular affine matrix")
    ia, ib, id_, ie = e / det, -b / det, -d / det, a / det
    return [[ia, ib, -(ia * c + ib * f)], [id_, ie, -(id_ * c + ie * f)]]
