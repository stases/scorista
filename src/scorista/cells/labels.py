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
        # One box per printed interval, so gaps between staves stay unmasked.
        crossings = bar["crossings"]
        xs = [c["x"] for c in crossings]
        ys = [geo.line_y(idx.staves[c["staff"]]["lines"][2], c["x"]) for c in crossings]
        half = bar["width"] / 2
        for top, bottom in bar["ink"]:
            path = np.interp([top, bottom], ys, xs).tolist()
            path.extend(x for x, y in zip(xs, ys, strict=True) if top < y < bottom)
            yield {
                "id": bar["id"],
                "cls": "barline",
                "box": [min(path) - half, top, max(path) + half, bottom],
            }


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


def _intersection(box, to_cut, width, height):
    x0, y0, x1, y1 = box
    if x0 >= x1 or y0 >= y1:
        return None
    poly = [geo.apply(to_cut, p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    xs, ys = zip(*poly, strict=True)
    if max(xs) <= 0 or min(xs) >= width or max(ys) <= 0 or min(ys) >= height:
        return None
    horizontal = min(xs) < 0 or max(xs) > width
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
    return [min(xs), min(ys), max(xs), max(ys)], (area / total if horizontal else 1.0)


def annotations(objects, cut, min_visible):
    to_cut = geo.invert(cut["to_page"])
    targets, ignore = [], []
    for obj in objects:
        hit = _intersection(obj["box"], to_cut, cut["width"], cut["height"])
        if hit is None:
            continue
        box, share = hit
        row = dict(id=obj["id"], cls=obj["cls"], box=box)
        if (
            obj.get("staff") == cut["staff"]
            and obj.get("cell") in cut["cells"]
            and (share + 1e-12 >= min_visible)
        ):
            targets.append({**row, "position": obj["position"]})
        else:
            ignore.append({**row, "source_cls": obj["cls"], "cls": IGNORE})
    return {"targets": targets, "ignore": ignore}
