"""Engraving weight: how heavily the renderer draws, as old engraved editions do.

Verovio draws thin lines by default (staff lines 0.075 staff spaces, stems 0.1). `sample`
draws a set of stroke thicknesses within `RANGES` (in staff spaces); `vrv_options` turns them
into Verovio options (Verovio counts them in its `unit`, half a staff space). Verovio 6.4.1 has
no beam-thickness option (beams are 0.5 spaces), so `thicken_beams` adds a stroke with round
joins to each beam polygon; `svglabels` widens a polygon's box by half its stroke width, so the
labels stay exact. The music font stays `pagesettings`' choice.

`render_page` gives a page exactly as `pagesettings.render_page` lays it out (same settings
after refitting, same page number) drawn with an engraving. It loads the score a second time
with the engraving's options, because options set after layout leave Verovio's layout stale.
"""

from __future__ import annotations

import random
from pathlib import Path

from lxml import etree

from .generator import pagesettings, render

SVG = "{http://www.w3.org/2000/svg}"
# Staff spaces. The upper ends are Verovio's maxima for staff lines (0.15) and ledger lines
# (0.25); the rest is chosen from the real validation scans (docs/scan-look.md), leaving the
# thickening that a print and a bilevel scan add to the damage library.
RANGES = {
    "staff_line": (0.12, 0.15),
    "stem": (0.10, 0.16),
    "barline": (0.15, 0.25),
    "ledger_line": (0.15, 0.25),
    "ledger_extension": (0.54, 0.75),
    "slur_mid": (0.30, 0.45),
    "slur_end": (0.05, 0.09),
    "tie_mid": (0.25, 0.40),
    "tie_end": (0.05, 0.09),
    "hairpin": (0.10, 0.16),
    "beam_extra": (0.0, 0.06),
}
DEFAULT = {  # Verovio 6.4.1's own drawing
    "staff_line": 0.075,
    "stem": 0.10,
    "barline": 0.15,
    "ledger_line": 0.125,
    "ledger_extension": 0.54,
    "slur_mid": 0.30,
    "slur_end": 0.05,
    "tie_mid": 0.25,
    "tie_end": 0.05,
    "hairpin": 0.10,
    "beam_extra": 0.0,
}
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
    rng = random.Random(seed)
    weight = rng.random()
    out = {}
    for key, (lo, hi) in RANGES.items():
        t = min(1.0, max(0.0, 0.6 * weight + 0.4 * rng.random()))
        out[key] = round(lo + t * (hi - lo), 4)
    return out


def vrv_options(engraving: dict) -> dict:
    return {opt: round(engraving[key] * f, 4) for key, (opt, f) in _OPTIONS.items()}


def thicken_beams(svg: str, extra_px: float) -> str:
    """The SVG with every beam polygon given a stroke `extra_px` SVG drawing units wide."""
    if extra_px <= 0:
        return svg
    root = etree.fromstring(svg.encode())
    for g in root.iter(f"{SVG}g"):
        if (g.get("class") or "").split()[:1] == ["beam"]:
            for poly in g.findall(f"{SVG}polygon"):
                poly.set("stroke-width", f"{extra_px:.1f}")
                poly.set("stroke-linejoin", "round")
    return etree.tostring(root, encoding="unicode")


def load(path: str | Path, settings: dict, engraving: dict):
    """`pagesettings.load` with the engraving's Verovio options added."""
    options = {**pagesettings.vrv_options(settings), **vrv_options(engraving)}
    tk = render.load(render.make_toolkit(settings["font"], options), path)
    edited = pagesettings.edit_score(tk.getMEI(), settings, pagesettings.credit_types(path))
    if edited is not None and not tk.loadData(edited):
        raise RuntimeError(f"Verovio could not load the edited MEI of {path}: {tk.getLog()}")
    return tk


def render_page(path: str | Path, settings: dict, page_no: int, engraving: dict):
    """`pagesettings.render_page` drawn with `engraving`; the returned settings carry it."""
    laid = pagesettings.render_page(path, settings, page_no)
    tk = load(path, laid.settings, engraving)
    svg, zoom = render.render_page(tk, laid.page_no)
    # Drawing units per staff space: Verovio's unit is half a space, in tenths.
    svg = thicken_beams(svg, engraving["beam_extra"] * 20 * pagesettings.unit(laid.settings))
    return pagesettings.Rendered(
        tk, laid.page_no, svg, zoom, {**laid.settings, "engraving": engraving}
    )
