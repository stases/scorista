"""Lay a score out with Verovio and rasterise its SVG pages with resvg.

Pages are A4 (Verovio `pageWidth` 2100, `pageHeight` 2970, `scale` 100) and are
rasterised 2480 px wide, which is 300 dpi; a staff space is then about 21 px at Verovio's
default size (10 to 21 px under the sampled sizes). A page setting `px_per_space` fixes
the pixels per staff space instead (`pagesettings.draw`).

Verovio writes text as `font-family="Times, serif"`.  resvg resolves font names
itself, without fontconfig aliases; when neither Times nor its generic serif font
(Liberation Serif on Linux, Times New Roman on macOS and Windows) is installed it
draws no text at all.  `resvg_fonts()` therefore probes once per process which
setting draws a `Times, serif` string, resvg's default or the serif family
mapped to Nimbus Roman (URW base35, metric-compatible with Times), and every
resvg call uses it.  If neither draws, it raises instead of rendering pages
without text.

Verovio names its music font on a tspan and supplies it in a WOFF2 stylesheet.
For inline music characters, `svg_to_bytes` loads OpenType copies of those fonts
into resvg for both the page image and the isolated text used to measure labels.

A page may set its text in a period face instead (`TEXT_FACES`, chosen by
`scorista.engraving`).  resvg falls back to another face, without a word, when a
family is missing or in a format it cannot read (Utopia is installed on the
nodes as Type 1 and draws as Times), so `text_face` checks once per process that
each style of the face draws, and differently from the fallback, and raises if not.
"""

from __future__ import annotations

import base64
import functools
import io
import math
import re
import tempfile
from importlib.resources import files
from pathlib import Path

import numpy as np
import resvg_py
import verovio
from fontTools.ttLib.woff2 import decompress
from PIL import Image

TARGET_WIDTH_PX = 2480
VRV_OPTIONS = {
    "pageWidth": 2100,
    "pageHeight": 2970,
    "scale": 100,
    "svgBoundingBoxes": True,
    "footer": "none",
    "breaks": "auto",
}
SERIF_SETTINGS = ({}, {"serif_family": "Nimbus Roman"})  # tried in this order
# Period text faces of URW base35 that resvg draws (OpenType files of all four styles).
TEXT_FACES = ("C059", "P052", "URW Bookman")
# Put Verovio's default fallback first for spans whose chosen font lacks a glyph
# (e.g. Gootville lacks metNoteQuarterUp), including unmarked characters in prose.
_MUSIC_FAMILIES = ("Leipzig", "Bravura", "Gootville", "Leland", "Petaluma")
_MUSIC_CHAR = re.compile("[\ue000-\uf8ff]")
_STYLES = (
    "",
    'font-style="italic"',
    'font-weight="bold"',
    'font-style="italic" font-weight="bold"',
)
_NO_FACE = "scorista-no-such-face"  # a family that exists nowhere: resvg's fallback


def _probe(family: str, style: str = "", **settings) -> np.ndarray:
    """Alpha of "Ag cresc." drawn by resvg in `family` and `style`."""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="260px" height="60px">'
        f'<text x="5" y="45" font-family="{family}" font-size="40px" {style}>Ag cresc.</text></svg>'
    )
    png = resvg_py.svg_to_bytes(svg_string=svg, **settings)
    return np.asarray(Image.open(io.BytesIO(bytes(png))).convert("RGBA"))[:, :, 3]


@functools.cache
def resvg_fonts() -> dict:
    """The first of `SERIF_SETTINGS` with which resvg draws Verovio's text."""
    for settings in SERIF_SETTINGS:
        if (_probe("Times, serif", **settings) >= 128).any():
            return settings
    raise RuntimeError(
        "resvg draws no text for Verovio's font-family 'Times, serif'; tried "
        + ", ".join(str(s or "resvg's default serif") for s in SERIF_SETTINGS)
        + ". Install Times, Liberation Serif (package liberation-serif-fonts or "
        "fonts-liberation) or Nimbus Roman (package urw-base35-fonts or fonts-urw-base35)."
    )


@functools.cache
def text_face(face: str) -> str:
    """`face` as an SVG font family, after checking that resvg draws each style of it (roman,
    italic, bold, bold italic), each unlike the others (a missing style resolves to another
    file of the face and would draw like it) and unlike the fallback for a missing family."""
    drawn = []
    for style in _STYLES:
        image = _probe(face, style, **resvg_fonts())
        fallbacks = [_probe(f, style, **resvg_fonts()) for f in (_NO_FACE, "serif")]
        same = [
            s or "roman" for s, d in zip(_STYLES, drawn, strict=False) if np.array_equal(d, image)
        ]
        if not (image >= 128).any() or any(np.array_equal(image, f) for f in fallbacks) or same:
            raise RuntimeError(
                f"resvg does not draw the text face {face!r} ({style or 'roman'})"
                + (f": it draws like {same[0]}" if same else "")
                + ": the style is missing or in a format resvg cannot read (it reads TrueType "
                "and OpenType). Install it (C059, P052, URW Bookman: package urw-base35-fonts) "
                "or draw no text face."
            )
        drawn.append(image)
    return face


def make_toolkit(font: str, options: dict | None = None) -> verovio.toolkit:
    """A Verovio toolkit with the page options above, the music `font` and any extra `options`."""
    tk = verovio.toolkit()
    tk.setOptions({**VRV_OPTIONS, "font": font, **(options or {})})
    return tk


def load(tk: verovio.toolkit, path: str | Path) -> verovio.toolkit:
    """Load a score file (MusicXML, compressed MusicXML `.mxl`, MEI, Humdrum, ...) into `tk`."""
    path = Path(path)
    if path.suffix == ".mxl":
        ok = tk.loadFile(str(path))
    else:
        ok = tk.loadData(path.read_text(encoding="utf-8", errors="replace"))
    if not ok:
        raise RuntimeError(f"Verovio could not load {path}: {tk.getLog()}")
    return tk


def render_page(tk: verovio.toolkit, page_no: int) -> tuple[str, float]:
    """SVG of page `page_no` (1-based) and its zoom: PNG pixels per SVG px."""
    svg = tk.renderToSVG(page_no)
    zoom = TARGET_WIDTH_PX / float(svg.split('width="', 1)[1].split("px", 1)[0])
    return svg, zoom


def pixel_size(width: float, height: float, zoom: float) -> tuple[int, int]:
    """PNG size resvg produces for an SVG of `width` x `height` px at `zoom`: the size
    is rounded up to whole pixels, then scaled in 32-bit floats and rounded half away
    from zero (tiny-skia's `IntSize::scale_by`)."""
    z = np.float32(zoom)
    return tuple(
        math.floor(float(np.float32(math.ceil(np.float32(v))) * z) + 0.5) for v in (width, height)
    )


@functools.cache
def _music_fonts() -> tempfile.TemporaryDirectory:
    """OpenType copies of Verovio's WOFF2 fonts. resvg opens fonts by file path."""
    folder = tempfile.TemporaryDirectory(prefix="scorista-music-fonts-")
    for family in _MUSIC_FAMILIES:
        css = (files("verovio") / "data" / f"{family}.css").read_text()
        encoded = css.split("base64,", 1)[1].split(")", 1)[0]
        decompress(io.BytesIO(base64.b64decode(encoded)), Path(folder.name) / f"{family}.otf")
    return folder


def svg_to_bytes(svg: str, **options) -> bytes:
    """Rasterise a page or label crop with the same text and music fonts."""
    if _MUSIC_CHAR.search(svg):
        folder = _music_fonts()
        options["font_files"] = [
            str(Path(folder.name) / f"{family}.otf") for family in _MUSIC_FAMILIES
        ]
    return resvg_py.svg_to_bytes(svg_string=svg, **options, **resvg_fonts())


def rasterise(svg_text: str, zoom: float) -> Image.Image:
    """Rasterise a cleaned page SVG (`Page.svg()`) on white."""
    png = svg_to_bytes(svg_text, zoom=zoom, background="white")
    return Image.open(io.BytesIO(bytes(png))).convert("RGB")
