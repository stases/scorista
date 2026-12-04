"""Lay a score out with Verovio and rasterise its SVG pages with resvg.

Pages are A4 (Verovio `pageWidth` 2100, `pageHeight` 2970, `scale` 100) and are
rasterised 2480 px wide, which is 300 dpi; a staff space is then about 21 px.

Verovio writes text as `font-family="Times, serif"`.  resvg resolves font names
itself, without fontconfig aliases; when neither Times nor its generic serif font
(Liberation Serif on Linux, Times New Roman on macOS and Windows) is installed it
draws no text at all.  `resvg_fonts()` therefore probes once per process which
setting draws a `Times, serif` string, resvg's default or the serif family
mapped to Nimbus Roman (URW base35, metric-compatible with Times), and every
resvg call uses it.  If neither draws, it raises instead of rendering pages
without text.
"""

from __future__ import annotations

import functools
import io
import math
from pathlib import Path

import numpy as np
import resvg_py
import verovio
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
_PROBE = ('<svg xmlns="http://www.w3.org/2000/svg" width="120px" height="60px">'
          '<text x="5" y="45" font-family="Times, serif" font-size="40px">Ag</text></svg>')


@functools.cache
def resvg_fonts() -> dict:
    """The first of `SERIF_SETTINGS` with which resvg draws Verovio's text."""
    for settings in SERIF_SETTINGS:
        png = resvg_py.svg_to_bytes(svg_string=_PROBE, **settings)
        if (np.asarray(Image.open(io.BytesIO(bytes(png))).convert("RGBA"))[:, :, 3] >= 128).any():
            return settings
    raise RuntimeError(
        "resvg draws no text for Verovio's font-family 'Times, serif'; tried "
        + ", ".join(str(s or "resvg's default serif") for s in SERIF_SETTINGS)
        + ". Install Times, Liberation Serif (package liberation-serif-fonts or "
        "fonts-liberation) or Nimbus Roman (package urw-base35-fonts or fonts-urw-base35).")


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
    return tuple(math.floor(float(np.float32(math.ceil(np.float32(v))) * z) + 0.5)
                 for v in (width, height))


def rasterise(svg_text: str, zoom: float) -> Image.Image:
    """Rasterise a cleaned page SVG (`Page.svg()`) on white."""
    png = resvg_py.svg_to_bytes(svg_string=svg_text, zoom=zoom, background="white",
                                **resvg_fonts())
    return Image.open(io.BytesIO(bytes(png))).convert("RGB")
