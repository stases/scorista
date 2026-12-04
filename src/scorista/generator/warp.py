"""Scan damage on a written page: the image through a damage recipe (`scorista.damage`), and
every coordinate of the stage files through the recipe's one geometric map.

Staff lines are mapped densely and sampled again at shared x positions (the format samples all
five lines at the same x); barline crossings move with their staff's middle line, ink
intervals with their ends; stroke end points and curve control points are mapped, and each
offset vector and curve width goes through the map's local linear part; glyph, text and group
boxes become the box of their mapped outline. Owning cells and notehead positions are then
recomputed by the format's rules (`geometry.anchor`, `geometry.measured_position`), and the
derived fields of the cell attribute rows with them. Positions of accidentals and clefs (the
line their glyph names) do not change.
"""

from __future__ import annotations

import copy
import hashlib
import math
from collections import Counter

import numpy as np

from scorista import damage, formats
from scorista.formats import geometry as geo
from scorista.formats.schema import family

from .stage import r2

SAMPLE_SPACES = 2  # staff spaces between the samples of a mapped staff line


class DamageError(ValueError):
    """Something of the page falls off the damaged page."""


def damage_seed(seed: int, preset: str, page: int) -> int:
    return int(hashlib.sha256(f"{seed}/{preset}/{page}".encode()).hexdigest()[:8], 16)


class Warp:
    def __init__(self, geometry: damage.Geometry):
        self.g = geometry

    def points(self, pts) -> list:
        return [tuple(p) for p in self.g.map_points(np.asarray(pts, dtype=float)).tolist()]

    def point(self, p) -> tuple:
        return self.points([p])[0]

    def jacobian(self, p) -> np.ndarray:
        x, y = p
        a, b, c, d = self.points([(x + 0.5, y), (x - 0.5, y), (x, y + 0.5), (x, y - 0.5)])
        return np.array([[a[0] - b[0], c[0] - d[0]], [a[1] - b[1], c[1] - d[1]]])

    def box(self, box) -> list:
        x0, y0, x1, y1 = box
        out = self.g.map_box([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
        if out is None:
            raise DamageError(f"box {[round(v) for v in box]} falls off the damaged page")
        return [r2(v) for v in out]

    def staff(self, st: dict) -> None:
        lines = st["lines"]
        xs0 = [p[0] for p in lines[0]]
        step = SAMPLE_SPACES * st["staff_space"]
        dense = sorted(
            {*xs0, *np.arange(xs0[0], xs0[-1], step).tolist()}
        )  # the samples and points between them
        mapped = [self.points([(x, geo.line_y(line, x)) for x in dense]) for line in lines]
        lo = max(m[0][0] for m in mapped)
        hi = min(m[-1][0] for m in mapped)
        middle = self.points([(x, geo.line_y(lines[2], x)) for x in dense])
        grid = sorted({r2(min(max(p[0], lo), hi)) for p in middle})
        st["lines"] = [[[x, r2(geo.line_y(m, x))] for x in grid] for m in mapped]
        st["staff_space"] = r2(geo.staff_space(st))

    def segments(self, g: dict) -> dict:
        segs, offsets = [], []
        for p, q in g["segments"]:
            a, b = sorted([self.point(p), self.point(q)])
            segs.append([[r2(a[0]), r2(a[1])], [r2(b[0]), r2(b[1])]])
            mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
            offsets.append(self.jacobian(mid) @ np.asarray(g["offset"], dtype=float))
        o = np.mean(offsets, axis=0)
        return {"kind": "segments", "segments": segs, "offset": [r2(o[0]), r2(o[1])]}

    def curve(self, g: dict) -> dict:
        pts = self.points(g["points"])
        if pts[0] > pts[3]:
            pts = pts[::-1]
        scale = math.sqrt(abs(np.linalg.det(self.jacobian(geo.bezier_point(g["points"], 0.5)))))
        return {
            "kind": "curve",
            "points": [[r2(x), r2(y)] for x, y in pts],
            "width": r2(g["width"] * scale),
        }


def sample(files: dict, image, preset: str, seed: int) -> damage.Recipe:
    """The damage recipe of a page, sampled from `seed` for the page's size and staff space."""
    layout = files["scorista-layout"]
    spaces = [st["staff_space"] for s in layout["systems"] for st in s["staves"]]
    return damage.sample_recipe(preset, image.size, float(np.median(spaces)), seed)


def apply(files: dict, page: dict, image, recipe, seed: int, counts: Counter, preset: str):
    """The damaged copy of a written page: (files, page.json, image). `files` maps format names
    to the clean page's stage files and is not changed; `counts` gets named exceptions. The
    recipe is applied with `seed`; the recipe and the seed replay it."""
    files = copy.deepcopy(files)
    layout = files["scorista-layout"]
    out = damage.apply_recipe(image, recipe, seed)
    w = Warp(recipe.geometry)

    for system in layout["systems"]:
        middles = {}
        for st in system["staves"]:
            middles[st["id"]] = st["lines"][2]
        for b in system["barlines"]:
            x = b["crossings"][0]["x"]
            for c in b["crossings"]:
                c["x"] = r2(w.point((c["x"], geo.line_y(middles[c["staff"]], c["x"])))[0])
            if b["ink"]:
                b["width"] = r2(b["width"] * abs(w.jacobian((x, b["ink"][0][0]))[0][0]))
            b["ink"] = [[r2(w.point((x, y0))[1]), r2(w.point((x, y1))[1])] for y0, y1 in b["ink"]]
        for st in system["staves"]:
            w.staff(st)
        for g in system["groups"]:
            g["box"] = w.box(g["box"])
    for t in layout["text_blocks"]:
        t["box"] = w.box(t["box"])
    layout["text_blocks"].sort(key=geo.text_order_key)
    idx = formats.LayoutIndex(layout)
    for t in layout["text_blocks"]:  # a text owned by a cell or by its staff follows its centre
        own = t["owner"]
        staff = idx.cells[own]["staff"] if own in idx.cells else own if own in idx.staves else None
        if staff is not None and t["role"] not in ("instrument_name",):
            t["owner"] = idx.cell_at(staff, (t["box"][0] + t["box"][2]) / 2) or staff

    symbols = files["scorista-symbols"]
    for m in symbols["marks"]:
        g = m["geometry"]
        if g is None:
            m["box"] = w.box(m["box"])
        else:
            m["geometry"] = w.segments(g) if g["kind"] == "segments" else w.curve(g)
            m["box"] = [r2(v) for v in geo.derived_box(m["geometry"])]
        if m["staff"] is not None:
            m["cell"] = idx.cell_at(m["staff"], geo.anchor(m)[0])
            if family(m["cls"]) == "notehead":
                pos = geo.measured_position(idx.staves[m["staff"]], m["box"])
                if pos != m["position"]:
                    counts["notehead position moved by the damage map"] += 1
                m["position"] = pos
    formats.sort_marks(symbols)

    truth = files["scorista-truth"]
    for cid, row in truth["cells"].items():
        own = [m for m in symbols["marks"] if m["cell"] == cid]
        heads = [m["position"] for m in own if family(m["cls"]) == "notehead"]
        row["classes"] = dict(sorted(Counter(m["cls"] for m in own).items()))
        row["noteheads"] = len(heads)
        row["position_min"] = min(heads, default=None)
        row["position_max"] = max(heads, default=None)
        row["ledger_lines_max"] = max([max(0, (abs(p) - 4) // 2) for p in heads], default=0)

    page = {**page, "width": out.width, "height": out.height}
    page["render"] = {
        **page["render"],
        "damage": {"preset": preset, "seed": seed, "recipe": recipe.to_dict()},
    }
    return files, page, out
