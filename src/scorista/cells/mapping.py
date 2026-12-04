"""Move clean stage data into an in-memory view of a geometrically damaged page."""

from copy import deepcopy
from itertools import pairwise
from math import ceil

import numpy as np

from scorista import formats
from scorista.formats import geometry as geo

from .labels import bar_outlines, bounds


def _sample_path(vertices, step, *, closed=False):
    vertices = np.asarray(vertices, dtype=float)
    if closed:
        vertices = np.vstack((vertices, vertices[0]))
    parts = [
        np.linspace(p, q, max(1, ceil(np.linalg.norm(q - p) / step)), endpoint=False)
        for p, q in pairwise(vertices)
    ]
    return np.vstack([*parts, vertices[-1:]])


def _box_outline(box):
    x0, y0, x1, y1 = box
    return _sample_path([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], 1, closed=True)


def _move_staff(staff, move):
    left, right = geo.staff_x_range(staff)
    length_spaces = (right - left) / staff["staff_space"]
    intervals = max(1, ceil(length_spaces / 2), round(length_spaces / 1.5))
    source_x = np.linspace(left, right, intervals + 1)
    lines = []
    for line in staff["lines"]:
        y = np.interp(source_x, *np.asarray(line).T)
        lines.append(move(np.column_stack((source_x, y))))
    if any((np.diff(line[:, 0]) <= 0).any() for line in lines):
        raise ValueError(f"mapped staff {staff['id']} folds back in x")
    xs = lines[2][:, 0]
    # v1 requires common x positions. Extend the end segments over the small
    # stagger between the five rotated endpoints, retaining the middle line extent.
    projected = []
    for line in lines:
        ys = np.interp(xs, *line.T)
        for i, outside in ((0, xs < line[0, 0]), (-2, xs > line[-1, 0])):
            dx, dy = line[i + 1] - line[i]
            ys[outside] = line[i, 1] + (xs[outside] - line[i, 0]) * dy / dx
        projected.append(np.column_stack((xs, ys)).tolist())
    staff["lines"] = projected
    staff["staff_space"] = geo.staff_space(staff)


def _move_bar(bar, idx, move):
    # A v1 ink interval only stores two y coordinates. Retain the bounds of
    # its actual mapped stroke too, including the ends beyond the outer crossings.
    boxes = [
        bounds(move(_sample_path(outline, 1, closed=True))) for outline in bar_outlines(bar, idx)
    ]
    widths = []
    for crossing in bar["crossings"]:
        x = crossing["x"]
        y = geo.line_y(idx.staves[crossing["staff"]]["lines"][2], x)
        half = bar["width"] / 2
        centre, left, right = move(np.array([[x, y], [x - half, y], [x + half, y]]))
        crossing["x"] = float(centre[0])
        widths.append(abs(right[0] - left[0]))
    bar.update(width=float(np.mean(widths)), ink=[[b[1], b[3]] for b in boxes], stroke_boxes=boxes)


def _move_mark(mark, move):
    geom = mark["geometry"]
    if geom is None:
        mark["box"] = bounds(move(_box_outline(mark["box"])))
        return

    if geom["kind"] == "segments":
        segments = np.asarray(geom["segments"])
        offset = np.asarray(geom["offset"])
        outlines = [
            _sample_path(geo.stroke_outline(p, q, offset), 1, closed=True) for p, q in segments
        ]
        centre = segments.mean(axis=(0, 1))
        lo, hi = move(np.array([centre - offset, centre + offset]))
        geom["offset"] = ((hi - lo) / 2).tolist()
        geom["segments"] = move(segments.reshape(-1, 2)).reshape(segments.shape).tolist()
        mark["box"] = bounds(move(np.vstack(outlines)))
    else:
        # The v1 curve envelope is its cubic centreline expanded by half its width.
        points = np.asarray(geom["points"])
        length = np.linalg.norm(np.diff(points, axis=0), axis=1).sum()
        t = np.linspace(0, 1, max(1, ceil(length)) + 1)[:, None]
        u = 1 - t
        curve = (
            u**3 * points[0]
            + 3 * u**2 * t * points[1]
            + 3 * u * t**2 * points[2]
            + t**3 * points[3]
        )
        half = geom["width"] / 2
        envelope = np.vstack([curve + (dx, dy) for dx in (-half, half) for dy in (-half, half)])
        mark["box"] = bounds(move(envelope))
        mid = np.array(geo.bezier_point(points, 0.5))
        lo, hi = move(np.array([mid - (0, half), mid + (0, half)]))
        geom.update(points=move(points).tolist(), width=float(np.linalg.norm(hi - lo)))


def map_stage_data(layout, symbols, map_points):
    """Return layout and symbols for a loader view. Keep the clean inputs and ownership intact.

    map_points pushes an N by 2 array of page-edge coordinates into image coordinates.
    These in-memory views retain bar stroke bounds and off-canvas ink. Under a nonlinear
    map, segment endpoints and cubic controls approximate the moved shape. The detector
    boxes are measured independently from densely sampled outlines.
    """
    idx = formats.LayoutIndex(layout)
    layout, symbols = deepcopy(layout), deepcopy(symbols)
    for system in layout["systems"]:
        for staff in system["staves"]:
            _move_staff(staff, map_points)
        for bar in system["barlines"]:
            _move_bar(bar, idx, map_points)
        for group in system["groups"]:
            group["box"] = bounds(map_points(_box_outline(group["box"])))
    for block in layout["text_blocks"]:
        block["box"] = bounds(map_points(_box_outline(block["box"])))
    for mark in symbols["marks"]:
        _move_mark(mark, map_points)
    return layout, symbols
