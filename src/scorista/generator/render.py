"""Lay a score out with Verovio and rasterise its SVG pages with resvg.

Pages are A4 (Verovio `pageWidth` 2100, `pageHeight` 2970, `scale` 100) and are
rasterised 2480 px wide, which is 300 dpi; a staff space is then about 21 px.

Verovio writes text as `font-family="Times, serif"`.  resvg resolves font names
itself, without fontconfig aliases, and its generic `serif` is "Times New Roman";
with neither font installed, as on the cluster, it draws no text at all.
`RESVG_FONTS` maps `serif` to Nimbus Roman (URW base35, metric-compatible with
Times) for every resvg call; a system that has Times still uses Times.
"""

from __future__ import annotations

import io
from pathlib import Path

import resvg_py
import verovio
from PIL import Image

TARGET_WIDTH_PX = 2480
RESVG_FONTS = {"serif_family": "Nimbus Roman"}
VRV_OPTIONS = {
    "pageWidth": 2100,
    "pageHeight": 2970,
    "scale": 100,
    "svgBoundingBoxes": True,
    "footer": "none",
    "breaks": "auto",
}


def make_toolkit(font: str, options: dict | None = None) -> verovio.toolkit:
    """A Verovio toolkit with the page options above, the music `font` and any extra `options`."""
    tk = verovio.toolkit()
    tk.setOptions({**VRV_OPTIONS, "font": font, **(options or {})})
    return tk


def load(tk: verovio.toolkit, path: str | Path) -> verovio.toolkit:
    """Load a score file (MusicXML, MEI, Humdrum, ...) into `tk`."""
    data = Path(path).read_text(encoding="utf-8", errors="replace")
    if not tk.loadData(data):
        raise RuntimeError(f"Verovio could not load {path}: {tk.getLog()}")
    return tk


def render_page(tk: verovio.toolkit, page_no: int) -> tuple[str, float]:
    """SVG of page `page_no` (1-based) and its zoom: PNG pixels per SVG px."""
    svg = tk.renderToSVG(page_no)
    zoom = TARGET_WIDTH_PX / float(svg.split('width="', 1)[1].split("px", 1)[0])
    return svg, zoom


def rasterise(svg_text: str, zoom: float) -> Image.Image:
    """Rasterise a cleaned page SVG (`Page.svg()`) on white."""
    png = resvg_py.svg_to_bytes(svg_string=svg_text, zoom=zoom, background="white", **RESVG_FONTS)
    return Image.open(io.BytesIO(bytes(png))).convert("RGB")
