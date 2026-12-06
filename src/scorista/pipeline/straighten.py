"""Fit in a level frame when long staff strokes agree on a page rotation."""

import math

import numpy as np
from PIL import Image

from scorista.formats.geometry import text_order_key

from .layout import assign_text_owners, bottom, middle, top
from .line_tracks import tracked_staves
from .staves import staff_space_of


def angle(gray):
    """Clockwise tilt in degrees. Require several parallel, long strokes and a material tilt."""
    # At detector resolution long lines are still visible. Bounding the measurement
    # also keeps the cost independent of the DPI of an uploaded scan.
    if max(gray.size) > 2000:
        gray = gray.copy()
        gray.thumbnail((2000, 2000), Image.Resampling.LANCZOS)
    staves, space, _, _ = tracked_staves(np.asarray(gray))
    if not staves:
        return 0.0
    slopes = [np.median([line["lin"][0] for line in st["lines"]]) for st in staves]
    angles = np.degrees(np.arctan(slopes))
    tilt = float(np.median(angles))
    if np.mean(abs(angles - tilt) <= 0.2) < 0.6:
        return 0.0
    width = np.median([ln["x1"] - ln["x0"] for st in staves for ln in st["lines"]])
    drift = width * abs(math.tan(math.radians(tilt)))
    return tilt if 0.22 <= abs(tilt) <= 5 and drift >= 0.45 * space else 0.0


def inverse_map(degrees, size, fit_size):
    """Inverse of PIL's centre rotation with expand=True, in pixel-edge coordinates."""
    rad = math.radians(degrees)
    co, sn = math.cos(rad), math.sin(rad)
    w, h = size
    fw, fh = fit_size

    def point(x, y):
        dx, dy = x - fw / 2, y - fh / 2
        return (w / 2 + co * dx - sn * dy, h / 2 + sn * dx + co * dy)

    return point


def restore(layout, degrees, size, fit_size):
    """Map fitted layout geometry back to the original page's continuous pixel coordinates."""
    point = inverse_map(degrees, size, fit_size)
    w, h = size
    co = math.cos(math.radians(degrees))

    def box(obj):
        x0, y0, x1, y1 = obj["box"]
        corners = np.array([point(x, y) for x in (x0, x1) for y in (y0, y1)])
        bounds = np.clip(corners, [0, 0], [w, h])
        obj["box"] = np.r_[bounds.min(0), bounds.max(0)].round(2).tolist()
        x0, y0, x1, y1 = obj["box"]
        return x0 < x1 and y0 < y1

    for system in layout["systems"]:
        staves = {st["id"]: st for st in system["staves"]}
        for bar in system["barlines"]:
            xs, ys = [], []
            for crossing in bar["crossings"]:
                x = crossing["x"]
                y = middle(staves[crossing["staff"]], x)
                staff = staves[crossing["staff"]]
                xs.extend((x, x))
                ys.extend((top(staff, x), bottom(staff, x)))
                crossing["x"] = round(point(x, y)[0], 2)
            for span in bar["ink"]:
                for k, y in enumerate(span):
                    span[k] = round(float(np.clip(point(np.interp(y, ys, xs), y)[1], 0, h)), 2)
            bar["width"] = round(bar["width"] / co, 2)
        for staff in staves.values():
            lines = [np.array([point(x, y) for x, y in line]) for line in staff["lines"]]
            # Version 1 gives all five polylines the same endpoints. Use the
            # middle line, the same reference as a crossing. Intersecting the
            # five domains shortens the staff and can put an end bar off it.
            lo, hi = max(0, lines[2][0, 0]), min(w, lines[2][-1, 0])
            # Keep each interior vertex of every bent line when resampling.
            xs = np.unique(np.clip(np.concatenate([ln[:, 0] for ln in lines]), lo, hi).round(2))
            staff["lines"] = []
            for line in lines:
                # Extend each outer line along its end segment for the small
                # distance between its projected endpoint and the middle line.
                dx, dy = np.diff(line, axis=0).T
                ys = np.interp(xs, *line.T)
                ys += np.minimum(xs - line[0, 0], 0) * dy[0] / dx[0]
                ys += np.maximum(xs - line[-1, 0], 0) * dy[-1] / dx[-1]
                staff["lines"].append(np.column_stack((xs, np.clip(ys, 0, h).round(2))).tolist())
            staff["staff_space"] = round(staff_space_of(staff["lines"]), 2)
        system["groups"] = [group for group in system["groups"] if box(group)]
    layout["text_blocks"] = [block for block in layout["text_blocks"] if box(block)]
    layout["text_blocks"].sort(key=text_order_key)
    assign_text_owners(layout)
