"""Geometry shared by writers, readers and the validator of the stage files.

All coordinates are pixels of the page image, origin at the top left, x to the right and
y downwards. The rules here are the ones docs/formats.md states in words: the box derived
from a mark's geometry, a mark's anchor, a staff's line at a given x, the staff position
measured from the lines, the borders of a cell, and the affine map of a cut.
"""

from __future__ import annotations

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


def _segment_corners(p, q, w: float) -> list[Point]:
    """Corners of a stroke of width `w` around the segment p-q. A stroke closer to
    horizontal has vertical ends and its width measured vertically (a beam, a ledger
    line); otherwise its ends are horizontal and its width measured horizontally (a stem)."""
    h = w / 2
    if abs(q[0] - p[0]) >= abs(q[1] - p[1]):
        return [(p[0], p[1] - h), (p[0], p[1] + h), (q[0], q[1] - h), (q[0], q[1] + h)]
    return [(p[0] - h, p[1]), (p[0] + h, p[1]), (q[0] - h, q[1]), (q[0] + h, q[1])]


def derived_box(geometry: dict) -> list[float]:
    """The box [x0, y0, x1, y1] a mark's geometry implies (docs/formats.md, "Geometry")."""
    w = geometry["width"]
    if geometry["kind"] == "segments":
        pts = [c for p, q in geometry["segments"] for c in _segment_corners(p, q, w)]
    else:
        ps = geometry["points"]
        ts = [0.0, 1.0]
        for axis in (0, 1):
            ts += _bezier_extrema(*(p[axis] for p in ps))
        centre = [bezier_point(ps, t) for t in ts]
        pts = [
            (x + dx, y + dy) for x, y in centre for dx in (-w / 2, w / 2) for dy in (-w / 2, w / 2)
        ]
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
    """Canonical order of marks in symbols.json: by box, then class."""
    return (*mark["box"], mark["cls"])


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


def measured_position(staff: dict, box) -> int:
    """Staff position of a mark measured from the lines at the centre of its box: half
    staff spaces above the bottom line, rounded half to even, minus 4."""
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    top, bottom = line_y(staff["lines"][0], x), line_y(staff["lines"][4], x)
    return round((bottom - y) / ((bottom - top) / 8)) - 4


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
        """Corners of a cell on the page: its borders from the top to the bottom line."""
        cell = self.cells[cell_id]
        lines = self.staves[cell["staff"]]["lines"]
        x0, x1 = self.cell_x_range(cell_id)
        return [(x, line_y(lines[k], x)) for x in (x0, x1) for k in (0, 4)]


# ---- cuts -----------------------------------------------------------------------------------
def apply(m, p) -> Point:
    """Apply a 2x3 affine matrix [[a, b, c], [d, e, f]] to a point."""
    return (m[0][0] * p[0] + m[0][1] * p[1] + m[0][2], m[1][0] * p[0] + m[1][1] * p[1] + m[1][2])


def invert(m) -> list[list[float]]:
    """Inverse of a 2x3 affine matrix; raises ZeroDivisionError when it is singular."""
    (a, b, c), (d, e, f) = m
    det = a * e - b * d
    if abs(det) < 1e-12:
        raise ZeroDivisionError("singular affine matrix")
    ia, ib, id_, ie = e / det, -b / det, -d / det, a / det
    return [[ia, ib, -(ia * c + ib * f)], [id_, ie, -(id_ * c + ie * f)]]
