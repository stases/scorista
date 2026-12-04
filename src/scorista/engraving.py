"""Engraving weight: how heavily the renderer draws, as old engraved editions do.

Verovio draws thin lines by default (staff lines 0.075 staff spaces, stems 0.1). `sample`
draws a set of stroke thicknesses within `RANGES` (in staff spaces); `vrv_options` turns them
into Verovio options (Verovio counts them in its `unit`, half a staff space, and caps staff
lines at 0.15 spaces). `apply_svg` then edits the drawn SVG for what Verovio has no option
for: staff lines heavier than its cap (their stroke width is set directly) and beams thicker
than its fixed 0.5 spaces (a stroke with round joins around each beam polygon). `svglabels`
reads stroke widths from the SVG, so the labels stay exact. `pagesettings` samples an
engraving with every page and applies both.

The real scans have heavy staff lines but thin slurs, ties and stems (docs/scan-look.md), so
the renderer carries the staff-line weight and the damage only a little spread.
"""

from __future__ import annotations

import random

import numpy as np
from lxml import etree

SVG = "{http://www.w3.org/2000/svg}"
# Staff spaces. Fitted to the real validation scans (docs/scan-look.md) together with the
# damage presets, which add a few hundredths of a space to every stroke. Slurs and ties are
# about as thick as staff lines in the middle there and taper to a third at their ends.
RANGES = {
    "staff_line": (0.17, 0.24),
    "stem": (0.14, 0.20),
    "barline": (0.20, 0.32),
    "ledger_line": (0.15, 0.24),
    "ledger_extension": (0.54, 0.75),
    "slur_mid": (0.20, 0.28),
    "slur_end": (0.025, 0.05),
    "tie_mid": (0.18, 0.26),
    "tie_end": (0.025, 0.05),
    "hairpin": (0.06, 0.10),
    "beam_extra": (0.02, 0.10),
}
VEROVIO_STAFF_LINE_MAX = 0.15  # staffLineWidth 0.3 units
_OPTIONS = {  # key -> (Verovio option, factor from staff spaces)
    "staff_line": ("staffLineWidth", 2),
    "stem": ("stemWidth", 2),
    "barline": ("barLineWidth", 2),
    "ledger_line": ("ledgerLineThickness", 2),
    "ledger_extension": ("ledgerLineExtension", 1),
    "slur_mid": ("slurMidpointThickness", 2),
    "slur_end": ("slurEndpointThickness", 2),
    "tie_mid": ("tieMidpointThickness", 2),
    "tie_end": ("tieEndpointThickness", 2),
    "hairpin": ("hairpinThickness", 2),
}


def sample(seed: int) -> dict:
    """Engraving weights drawn from `seed`: one overall heaviness shared by all strokes (an
    edition is heavy or light throughout) mixed with an independent draw per stroke."""
    rng = random.Random(f"engraving/{seed}")
    weight = rng.random()
    out = {}
    for key, (lo, hi) in RANGES.items():
        t = min(1.0, max(0.0, 0.6 * weight + 0.4 * rng.random()))
        out[key] = round(lo + t * (hi - lo), 4)
    return out


def vrv_options(engraving: dict) -> dict:
    """Verovio options of an engraving; none for an empty one (Verovio's defaults)."""
    if not engraving:
        return {}
    values = {**engraving, "staff_line": min(engraving["staff_line"], VEROVIO_STAFF_LINE_MAX)}
    return {opt: round(values[key] * f, 4) for key, (opt, f) in _OPTIONS.items()}


def _classes(el) -> list:
    return (el.get("class") or "").split()


def units_per_space(root) -> float | None:
    """SVG drawing units per staff space, from the line spacing of the first five-line staff."""
    for g in root.iter(f"{SVG}g"):
        if "staff" not in _classes(g) or "bounding-box" in _classes(g):
            continue
        ys = []
        for p in g.findall(f"{SVG}path"):
            d = p.get("d", "").replace("M", " ").replace("L", " ").split()
            if len(d) == 4 and d[1] == d[3]:  # a horizontal line "M x y L x y"
                ys.append(float(d[1]))
        if len(ys) >= 5:
            return float(np.median(np.diff(sorted(ys))))
    return None


def apply_svg(svg: str, engraving: dict) -> str:
    """The SVG with staff lines at the engraving's width (where Verovio's cap is lower) and
    beam polygons widened by `beam_extra` spaces."""
    root = etree.fromstring(svg.encode())
    space = units_per_space(root)
    if space is None:
        return svg
    staff = engraving["staff_line"] * space
    extra = engraving["beam_extra"] * space
    for g in root.iter(f"{SVG}g"):
        classes = _classes(g)
        if "bounding-box" in classes:
            continue
        if "staff" in classes and engraving["staff_line"] > VEROVIO_STAFF_LINE_MAX:
            for p in g.findall(f"{SVG}path"):  # the staff's own lines are its direct paths
                p.set("stroke-width", f"{staff:.1f}")
        if "beam" in classes and extra > 0:
            for poly in g.findall(f"{SVG}polygon"):  # beam segments are direct children
                poly.set("stroke", "currentColor")
                poly.set("stroke-width", f"{extra:.1f}")
                poly.set("stroke-linejoin", "round")
    return etree.tostring(root, encoding="unicode")
