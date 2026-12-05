"""Engraving weight: how heavily the renderer draws, as old engraved editions do.

Verovio draws thin lines by default (staff lines 0.075 staff spaces, stems 0.1). `sample`
draws a set of stroke thicknesses within `RANGES` (in staff spaces); `vrv_options` turns them
into Verovio options (Verovio counts them in its `unit`, half a staff space, and caps staff
lines at 0.15 spaces). `apply_svg` then edits the drawn SVG for what Verovio has no option
for: staff lines heavier than its cap (their stroke width is set directly), beams thicker
than its fixed 0.5 spaces (each beam polygon grown at both vertical ends) and a period
text face in place of Times. `svglabels` reads stroke widths from the SVG and measures text
boxes by rasterising each text in the face it is drawn in, so the labels stay exact.
`pagesettings` samples an engraving with every page and applies both.

Short ledger lines, narrow hairpins and the period faces follow the real scans
(docs/failures/03-new-degradations.md): their ledger lines stick out little past the head,
their hairpins open to about half a staff space, their text is not set in Times.

The real scans have heavy staff lines but thin slurs, ties and stems (docs/scan-look.md), so
the renderer carries the staff-line weight and the damage only a little spread.
"""

from __future__ import annotations

import random

import numpy as np
from lxml import etree

from .generator import render

SVG = "{http://www.w3.org/2000/svg}"
# Staff spaces. Fitted to the real validation scans (docs/scan-look.md) together with the
# damage presets, which add a few hundredths of a space to every stroke. Slurs and ties are
# about as thick as staff lines in the middle there and taper to a third at their ends.
RANGES = {
    "staff_line": (0.17, 0.24),
    "stem": (0.14, 0.20),
    "barline": (0.20, 0.32),
    "ledger_line": (0.15, 0.24),
    # Verovio's ledgerLineExtension, in half staff spaces past each side of the head: 0.3-0.75
    # draws 0.15-0.375 spaces (its default 0.54 draws 0.27; measured in tests/test_engraving.py),
    # around the scans' 0.3 (docs/failures/01-visual-failure-modes.md)
    "ledger_extension": (0.3, 0.75),
    "slur_mid": (0.20, 0.28),
    "slur_end": (0.025, 0.05),
    "tie_mid": (0.18, 0.26),
    "tie_end": (0.025, 0.05),
    "hairpin": (0.06, 0.10),
    "beam_extra": (0.02, 0.10),
}
VEROVIO_STAFF_LINE_MAX = 0.15  # staffLineWidth 0.3 units
# Drawn with a probability, else Verovio's default: the hairpin's opening in staff spaces
# (hairpinSize 1-2 units; Verovio's default 3 units opens it 1.5 spaces) and a period face
# for all text (else Times, drawn as Nimbus Roman where Times is missing, see `render`).
P_NARROW_HAIRPIN = 0.7
HAIRPIN_OPENING = (0.5, 1.0)
VEROVIO_HAIRPIN_OPENING = 1.5
P_TEXT_FACE = 0.5
VEROVIO_TEXT_FAMILY = "Times, serif"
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
    "hairpin_opening": ("hairpinSize", 2),
}


def sample(seed: int) -> dict:
    """Engraving drawn from `seed`: stroke weights with one overall heaviness shared by all
    strokes (an edition is heavy or light throughout) mixed with an independent draw per
    stroke; `hairpin_opening` (staff spaces); `text_face` (one of `render.TEXT_FACES`, or None
    for Verovio's Times)."""
    rng = random.Random(f"engraving/{seed}")
    weight = rng.random()
    out = {}
    for key, (lo, hi) in RANGES.items():
        t = min(1.0, max(0.0, 0.6 * weight + 0.4 * rng.random()))
        out[key] = round(lo + t * (hi - lo), 4)
    narrow = rng.random() < P_NARROW_HAIRPIN
    opening = rng.uniform(*HAIRPIN_OPENING)
    out["hairpin_opening"] = round(opening, 4) if narrow else VEROVIO_HAIRPIN_OPENING
    face = rng.choice(render.TEXT_FACES)
    out["text_face"] = face if rng.random() < P_TEXT_FACE else None
    return out


def vrv_options(engraving: dict) -> dict:
    """Verovio options of an engraving; none for an empty one (Verovio's defaults). An
    engraving recorded before `hairpin_opening` existed draws Verovio's hairpins; any other
    missing weight raises."""
    if not engraving:
        return {}
    values = {**engraving, "staff_line": min(engraving["staff_line"], VEROVIO_STAFF_LINE_MAX)}
    return {
        opt: round(values[key] * f, 4)
        for key, (opt, f) in _OPTIONS.items()
        if key != "hairpin_opening" or key in values
    }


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


def _widened(points: str, extra: float) -> str:
    """A beam polygon (two vertical ends of two corners each) with each end grown by `extra`
    drawing units, half up and half down; the polygon stays the beam's whole ink."""
    nums = [float(v) for v in points.replace(",", " ").split()]
    pts = list(zip(nums[0::2], nums[1::2], strict=True))
    ends = {}
    for x, y in pts:
        ends.setdefault(x, []).append(y)
    if len(pts) != 4 or sorted(len(v) for v in ends.values()) != [2, 2]:
        raise ValueError(f"a beam polygon that is not two vertical ends: {points!r}")
    out = [(x, y + (extra / 2 if y == max(ends[x]) else -extra / 2)) for x, y in pts]
    return " ".join(f"{x:g},{y:.1f}" for x, y in out)


def apply_svg(svg: str, engraving: dict) -> str:
    """The SVG with staff lines at the engraving's width (where Verovio's cap is lower), beam
    polygons widened by `beam_extra` spaces (the polygon itself, so that the stage writer's beam
    geometry is its ink) and its text in `text_face`. A face that resvg
    cannot draw raises (`render.text_face`) rather than falling back to another face."""
    root = etree.fromstring(svg.encode())
    face = engraving.get("text_face")
    if face:
        family = render.text_face(face)
        scales = [
            el for el in root.iter(f"{SVG}svg") if el.get("font-family") == VEROVIO_TEXT_FAMILY
        ]
        if not scales:
            raise ValueError(f"no font-family {VEROVIO_TEXT_FAMILY!r} in the SVG to set to {face}")
        for el in scales:
            el.set("font-family", family)
    space = units_per_space(root)
    if space is None:
        return etree.tostring(root, encoding="unicode")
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
                poly.set("points", _widened(poly.get("points"), extra))
    return etree.tostring(root, encoding="unicode")
