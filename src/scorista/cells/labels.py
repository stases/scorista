"""Intersect page boxes with the actual affine footprint of a cut."""

from itertools import pairwise

import numpy as np

from scorista.formats import geometry as geo

IGNORE = "__ignore__"


def page_objects(symbols, idx):
    yield from symbols["marks"]
    for group in idx.groups.values():
        yield {"id": group["id"], "cls": group["kind"], "box": group["box"]}
    for block in idx.text_blocks.values():
        yield {"id": block["id"], "cls": "text." + block["role"], "box": block["box"]}
    for bar in idx.barlines.values():
        boxes = bar["stroke_boxes"] if "stroke_boxes" in bar else bar_boxes(bar, idx)
        for box in boxes:
            yield {"id": bar["id"], "cls": "barline", "box": box}


def bar_outlines(bar, idx):
    """One stroke outline per printed interval, following the v1 crossing polyline."""
    xs = [c["x"] for c in bar["crossings"]]
    ys = [geo.line_y(idx.staves[c["staff"]]["lines"][2], c["x"]) for c in bar["crossings"]]
    half = bar["width"] / 2
    for top, bottom in bar["ink"]:
        heights = np.array([top, *(y for y in ys if top < y < bottom), bottom])
        path = np.interp(heights, ys, xs)
        left = np.column_stack((path - half, heights))
        right = np.column_stack((path + half, heights))
        yield np.concatenate((left, right[::-1]))


def bounds(points):
    return [*points.min(axis=0).tolist(), *points.max(axis=0).tolist()]


def bar_boxes(bar, idx):
    return (bounds(points) for points in bar_outlines(bar, idx))


def _clip(poly, axis, bound, sign):
    """Clip a polygon to one axis-aligned half-plane."""
    out = []
    for a, b in pairwise([*poly, poly[0]]):
        da, db = (a[axis] - bound) * sign, (b[axis] - bound) * sign
        if da >= 0:
            out.append(a)
        if da * db < 0:
            t = da / (da - db)
            out.append(tuple(x + t * (y - x) for x, y in zip(a, b, strict=True)))
    return out


def _intersection(box, to_cut, width, height, *, clipped=None, mark_id=None):
    x0, y0, x1, y1 = box
    if x0 >= x1 or y0 >= y1:
        return None
    poly = [geo.apply(to_cut, p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    xs, ys = zip(*poly, strict=True)
    if max(xs) <= 0 or min(xs) >= width:
        return None
    if clipped is not None and (min(ys) < 0 or max(ys) > height):
        # Only the part over this piece's horizontal span can hit its vertical margin.
        slab = _clip(_clip(poly, 0, 0, 1), 0, width, -1)
        if any(y < -1e-9 or y > height + 1e-9 for _, y in slab):
            clipped.add(mark_id)
    if max(ys) <= 0 or min(ys) >= height:
        return None
    for axis, bound, sign in ((0, 0, 1), (0, width, -1), (1, 0, 1), (1, height, -1)):
        poly = _clip(poly, axis, bound, sign)
        if len(poly) < 3:
            return None
    # Triangle fan area, measured relative to a vertex for numerical stability.
    ox, oy = poly[0]
    area = (
        abs(sum((x - ox) * (v - oy) - (y - oy) * (u - ox) for (x, y), (u, v) in pairwise(poly[1:])))
        / 2
    )
    if not area:
        return None
    (a, b, _), (d, e, _) = to_cut
    total = (x1 - x0) * (y1 - y0) * abs(a * e - b * d)
    xs, ys = zip(*poly, strict=True)
    return [min(xs), min(ys), max(xs), max(ys)], area / total


def annotations(objects, cut, min_visible, *, vertically_clipped=None):
    to_cut = geo.invert(cut["to_page"])
    targets, ignore = [], []
    for obj in objects:
        owned = obj.get("staff") == cut["staff"] and (
            cut["kind"] == "strip" or obj.get("cell") in cut["cells"]
        )
        hit = _intersection(
            obj["box"],
            to_cut,
            cut["width"],
            cut["height"],
            clipped=vertically_clipped if owned else None,
            mark_id=obj["id"],
        )
        if hit is None:
            continue
        box, share = hit
        row = dict(id=obj["id"], cls=obj["cls"], box=box)
        if owned and (share + 1e-12 >= min_visible):
            targets.append({**row, "position": obj["position"]})
        else:
            ignore.append({**row, "source_cls": obj["cls"], "cls": IGNORE})
    return {"targets": targets, "ignore": ignore}
