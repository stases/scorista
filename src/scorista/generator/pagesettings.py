"""Page layout settings: a seeded sampler, the Verovio options and score edits they need,
and the refit that keeps every system on the page.

A settings dict (see `sample`) is plain JSON and is recorded with each page; `load` and
`render_page` with the same dict and page number give the same page.

Verovio mechanisms used (version 6.4.1, read in its source):

* Notation size.  Verovio's `unit` is half a staff space in page units, so the page is
  `pageWidth / (2 * unit)` staff spaces wide (A4 at the default unit 9: 117).  Verovio keeps
  `unit` to 0.1 (it multiplies by 10 into integer drawing units), so `vrv_options` rounds it.
  `scale` only scales the SVG: at the fixed raster width the page is the same (tested).
* Barlines through a staff group: MEI `staffGrp/@bar.thru`, looked up from the staff's group
  outwards (`BarLine::IsDrawnThrough`).  No option sets it; `edit_score` writes it into the
  MEI that Verovio exports, which is then loaded again.  The MusicXML importer sets it only
  from `<group-barline>` and for parts of several staves.
* Hidden empty staves: `condense` hides a staff in a system when none of its measures there
  has a note or a clef change (`ScoreDefOptimizeFunctor`), never in the first system of the
  score (unless `condenseFirstPage`).  With `condense: auto` it acts only if the scoreDef has
  `@optimize` or more than one group symbol (`ScoreOrPartElement::ScoreDefNeedsOptimization`),
  which is why most orchestral scores were never condensed.  `edit_score` sets
  `scoreDef/@optimize` and `vrv_options` uses `condense: encoded`.
* Text roles of the title block: MusicXML credits arrive as unlabelled `<rend>`s in a
  `<pgHead>`; `edit_score` writes each credit's `credit-type` into `rend/@label`, which
  Verovio draws as `<title class="labelAttr">` (`svglabels.TextPiece.rend_label`).
"""

from __future__ import annotations

import random
import re
import zipfile
from pathlib import Path
from typing import NamedTuple

import verovio
from lxml import etree

from .. import engraving as engraving_weights
from . import render

MEI = "{http://www.music-encoding.org/ns/mei}"
PAGE_WIDTH = 2100  # Verovio page units; rasterised render.TARGET_WIDTH_PX wide or by px_per_space
UNIT_RANGE = (4.5, 12.0)  # Verovio's bounds for `unit`
FONTS = ("Leipzig", "Bravura", "Leland", "Gootville")
BARLINES = ("score", "group", "staff")
# The sampler's ranges.  Staff spaces across the page width: the LEGATO quartet scans
# (report 03).  Page aspect: US letter (1.29) to A4 (1.41) and a little beyond.  Margins:
# fractions of the page width (left, right) and height (top, bottom).  Spacing in Verovio's
# MEI units (half staff spaces).
RANGES = {
    "staff_spaces_across": (128.0, 171.0),
    "aspect": (1.29, 1.45),
    "margin_side": (0.04, 0.10),
    "margin_head_foot": (0.03, 0.07),
    "spacing_staff": (6, 14),
    "spacing_system": (4, 14),
}
P_JUSTIFY = 0.75
P_THROUGH_GROUP = 0.75
P_HIDE_EMPTY = 0.5
HIDE_MIN_STAVES = 8  # printed scores hide resting staves only in large ensembles
FIT_MARGIN = 1.02  # shrink a little more than the overflow, so one refit usually suffices
MAX_REFITS = 6
DEFAULT = {  # the generator's page before this module: A4, unit 9, barlines as encoded
    "font": "Leipzig",
    "page_height": 2970,
    "margins": [50, 50, 50, 50],
    "staff_spaces_across": PAGE_WIDTH / 18,
    "spacing_staff": 12,
    "spacing_system": 4,
    "justify_vertically": False,
    "barlines": "score",
    "hide_empty_staves": False,
    "breaks": "auto",
    "engraving": None,
}


def sample(seed: int) -> dict:
    """A coherent set of page layout settings drawn from `seed` within `RANGES`.

    Keys: `seed`; `font` (music font); `page_height` (page units; the width is
    `PAGE_WIDTH`); `margins` [left, right, top, bottom] (page units); `staff_spaces_across`
    (page width in staff spaces); `spacing_staff`, `spacing_system` (minimal gaps, MEI
    units); `justify_vertically`; `barlines` ("group": through every bracketed or braced
    group, "staff": per staff except in braced groups); `hide_empty_staves` (acts on
    scores of `HIDE_MIN_STAVES` staves or more); `breaks`
    (Verovio's system and page breaks: always "auto" here, "encoded" in tests); `engraving`
    (stroke weights, ledger-line extension, hairpin opening and text face from
    `scorista.engraving.sample`, drawn through `vrv_options` and `draw`; None, as in
    `DEFAULT`, draws Verovio's defaults). An optional `px_per_space` (not drawn here: set by
    the caller, `batch render --px-per-space`) fixes the raster resolution (`draw`).
    """
    rng = random.Random(seed)
    u = rng.uniform
    height = round(PAGE_WIDTH * u(*RANGES["aspect"]))
    side, hf = RANGES["margin_side"], RANGES["margin_head_foot"]
    return {
        "seed": seed,
        "font": rng.choice(FONTS),
        "page_height": height,
        "margins": [
            round(PAGE_WIDTH * u(*side)),
            round(PAGE_WIDTH * u(*side)),
            round(height * u(*hf)),
            round(height * u(*hf)),
        ],
        "staff_spaces_across": round(u(*RANGES["staff_spaces_across"]), 1),
        "spacing_staff": rng.randint(*RANGES["spacing_staff"]),
        "spacing_system": rng.randint(*RANGES["spacing_system"]),
        "justify_vertically": rng.random() < P_JUSTIFY,
        "barlines": "group" if rng.random() < P_THROUGH_GROUP else "staff",
        "hide_empty_staves": rng.random() < P_HIDE_EMPTY,
        "breaks": "auto",
        "engraving": engraving_weights.sample(seed),
    }


def unit(settings: dict) -> float:
    """Verovio's `unit` for the settings' notation size, to Verovio's precision of 0.1."""
    return round(PAGE_WIDTH / (2 * settings["staff_spaces_across"]), 1)


def vrv_options(settings: dict) -> dict:
    """The Verovio options of `settings` (on top of `render.VRV_OPTIONS`)."""
    left, right, top, bottom = settings["margins"]
    return {
        "font": settings["font"],
        "pageWidth": PAGE_WIDTH,
        "pageHeight": settings["page_height"],
        "pageMarginLeft": left,
        "pageMarginRight": right,
        "pageMarginTop": top,
        "pageMarginBottom": bottom,
        "unit": unit(settings),
        "spacingStaff": settings["spacing_staff"],
        "spacingSystem": settings["spacing_system"],
        "justifyVertically": settings["justify_vertically"],
        "condense": "encoded" if settings["hide_empty_staves"] else "none",
        "breaks": settings["breaks"],
        "xmlIdSeed": 1,
        **engraving_weights.vrv_options(settings.get("engraving") or {}),
    }


def _symbol(grp) -> str | None:
    sym = grp.find(f"{MEI}grpSym")
    return grp.get("symbol") or (sym.get("symbol") if sym is not None else None)


def edit_score(mei: str, settings: dict, credits: dict) -> str | None:
    """The MEI with the settings' barlines, hidden-staff flag and credit roles written in,
    or None when nothing changes.  `credits` maps a credit's text to its `credit-type`."""
    root = etree.fromstring(mei.encode())
    changed = False
    for grp in root.iter(f"{MEI}staffGrp"):
        sym = _symbol(grp)
        if settings["barlines"] == "group" and sym not in (None, "none"):
            grp.set("bar.thru", "true")
            changed = True
        elif settings["barlines"] == "staff" and sym != "brace":
            grp.set("bar.thru", "false")
            changed = True
    staves = {d.get("n") for d in root.iter(f"{MEI}staffDef")}
    if settings["hide_empty_staves"] and len(staves) >= HIDE_MIN_STAVES:
        for sd in root.iter(f"{MEI}scoreDef"):
            sd.set("optimize", "true")
            changed = True
    for head in root.iter(f"{MEI}pgHead", f"{MEI}pgFoot"):
        for rend in head.findall(f"{MEI}rend"):
            role = credits.get(" ".join("".join(rend.itertext()).split()))
            if role and rend.get("label") is None:
                rend.set("label", role)
                changed = True
    return etree.tostring(root, encoding="unicode") if changed else None


def credit_types(path: str | Path) -> dict:
    """Credit text -> `credit-type` of a MusicXML (or .mxl) score; empty for other formats."""
    path = Path(path)
    if path.suffix == ".mxl":
        with zipfile.ZipFile(path) as z:
            name = re.search(r'full-path="([^"]+)"', z.read("META-INF/container.xml").decode())[1]
            data = z.read(name)
    elif path.suffix in (".xml", ".musicxml"):
        data = path.read_bytes()
    else:
        return {}
    root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))
    if root.tag != "score-partwise":
        return {}
    out = {}
    for credit in root.iter("credit"):
        kind = credit.findtext("credit-type")
        for words in credit.iter("credit-words"):
            text = " ".join((words.text or "").split())
            if kind and text:
                out.setdefault(text, kind)
    return out


def load(path: str | Path, settings: dict) -> verovio.toolkit:
    """A toolkit with `path` loaded under `settings`, its MEI edited as `edit_score` says."""
    tk = render.load(render.make_toolkit(settings["font"], vrv_options(settings)), path)
    edited = edit_score(tk.getMEI(), settings, credit_types(path))
    if edited is not None and not tk.loadData(edited):
        raise RuntimeError(f"Verovio could not load the edited MEI of {path}: {tk.getLog()}")
    return tk


_NUM = re.compile(r"-?\d+(?:\.\d+)?")


def overflow(svg: str, settings: dict) -> float:
    """How much too tall the systems of an SVG page are for the space between the top and
    bottom margins: the tallest system's height over that space, or, for a page with one
    system, how far it reaches down (under a title block).  Above 1 a system does not fit.
    Uses Verovio's own bounding boxes of the systems (all their ink)."""
    root = etree.fromstring(svg.encode())
    ns = "{http://www.w3.org/2000/svg}"
    inner = root.find(f"{ns}svg")
    vb_h = float(inner.get("viewBox").split()[3])
    per_unit = vb_h / settings["page_height"]  # drawing units per page unit
    margin = next(g for g in inner.iter(f"{ns}g") if "page-margin" in (g.get("class") or ""))
    top = float(_NUM.findall(margin.get("transform"))[1])
    available = vb_h - top - settings["margins"][3] * per_unit
    rects = [
        g.find(f"{ns}rect")
        for g in margin.iter(f"{ns}g")
        if (g.get("class") or "").split()[:2] == ["system", "bounding-box"]
    ]
    spans = [(float(r.get("y")), float(r.get("height"))) for r in rects if r is not None]
    if not spans:
        return 0.0
    over = max(h for _, h in spans) / available
    if len(spans) == 1:
        over = max(over, (spans[0][0] + spans[0][1]) / available)
    return over


def draw(tk: verovio.toolkit, page_no: int, settings: dict) -> tuple[str, float]:
    """SVG of page `page_no` and its zoom (`render.render_page`), with the settings'
    engraving applied to the SVG (`engraving.apply_svg`). With `px_per_space` in the settings
    the zoom puts that many pixels in a staff space (Verovio's staff space is 2 `unit` page
    units), so the page is about `staff_spaces_across` times that wide; without it the page
    is `render.TARGET_WIDTH_PX` wide."""
    svg, zoom = render.render_page(tk, page_no)
    if settings.get("px_per_space"):
        svg_width = float(svg.split('width="', 1)[1].split("px", 1)[0])  # SVG px of PAGE_WIDTH
        zoom = settings["px_per_space"] / (2 * unit(settings) * svg_width / PAGE_WIDTH)
    if settings.get("engraving"):
        svg = engraving_weights.apply_svg(svg, settings["engraving"])
    return svg, zoom


class Rendered(NamedTuple):
    tk: verovio.toolkit
    page_no: int
    svg: str
    zoom: float
    settings: dict


def render_page(path: str | Path, settings: dict, page_no: int) -> Rendered:
    """Page `page_no` of the score at `path` under `settings`, with the settings it was
    rendered with.

    When a system on the page is too tall (`overflow` above 1), the notation is made
    smaller (more staff spaces across the page) by the overflow and the score loaded
    again, up to `MAX_REFITS` times or until `unit` reaches Verovio's minimum.  The page
    number is kept if the score still has that page, else the last page is taken.  The
    returned settings hold the final notation size: `load` with them gives this page.
    (Verovio's `redoLayout` is not used: with `breaks: encoded` and no encoded page break it
    falls back to automatic breaks, which loading does not.)  `layout.PageLayout.fits`
    checks the result on the labels.
    """
    for attempt in range(MAX_REFITS + 1):
        tk = load(path, settings)
        page_no = min(page_no, tk.getPageCount())
        svg, zoom = draw(tk, page_no, settings)
        over = overflow(svg, settings)
        if over <= 1 or unit(settings) <= UNIT_RANGE[0] or attempt == MAX_REFITS:
            break
        target = settings["staff_spaces_across"] * over * FIT_MARGIN
        settings = {
            **settings,
            "staff_spaces_across": round(min(target, PAGE_WIDTH / (2 * UNIT_RANGE[0])), 1),
        }
    return Rendered(tk, page_no, svg, zoom, settings)


class RenderedScore(NamedTuple):
    tk: verovio.toolkit
    svgs: list  # SVG of every page, page 1 first
    zoom: float
    settings: dict


def render_score(path: str | Path, settings: dict) -> RenderedScore:
    """Every page of the score at `path` under `settings`, refitted as `render_page` does, but
    for the whole score at once: the notation is made smaller until no system of any page
    overflows, so that all pages come from one layout."""
    for attempt in range(MAX_REFITS + 1):
        tk = load(path, settings)
        pages = [draw(tk, p, settings) for p in range(1, tk.getPageCount() + 1)]
        over = max(overflow(svg, settings) for svg, _ in pages)
        if over <= 1 or unit(settings) <= UNIT_RANGE[0] or attempt == MAX_REFITS:
            break
        target = settings["staff_spaces_across"] * over * FIT_MARGIN
        settings = {
            **settings,
            "staff_spaces_across": round(min(target, PAGE_WIDTH / (2 * UNIT_RANGE[0])), 1),
        }
    return RenderedScore(tk, [svg for svg, _ in pages], pages[0][1], settings)
