"""Rasterisation and an independent pixel-level check of label boxes.

For a label we hide everything in the SVG except that label's own primitives,
rasterise only a small crop around the predicted box, and measure the tight
bounding box of the inked pixels (alpha >= 50 %).  Comparing that with the
geometric box tells us how exact the geometric method is.
"""

from __future__ import annotations

import io
import math

import numpy as np
import resvg_py
from lxml import etree
from PIL import Image

SVG_NS = "{http://www.w3.org/2000/svg}"


def rasterise(svg_text: str, zoom: float, backend: str = "resvg") -> Image.Image:
    if backend == "resvg":
        png = resvg_py.svg_to_bytes(svg_string=svg_text, zoom=zoom, background="white")
    else:
        import cairosvg
        png = cairosvg.svg2png(bytestring=svg_text.encode(), scale=zoom, background_color="white")
    return Image.open(io.BytesIO(bytes(png))).convert("RGB")


def ink_box(page, label, zoom: float, margin: int = 10, threshold: int = 128):
    """Tight pixel box (x0, y0, x1, y1) of the label rendered in isolation."""
    root = page.tree.getroot()
    inner = root.find(f"{SVG_NS}svg")
    saved = {k: root.get(k) for k in ("width", "height", "viewBox", "visibility")}
    W, H = saved["width"], saved["height"]
    x0, y0, x1, y1 = label.box
    X0, Y0 = math.floor(x0) - margin, math.floor(y0) - margin
    Wc, Hc = math.ceil(x1) + margin - X0, math.ceil(y1) + margin - Y0
    try:
        inner.set("width", W)
        inner.set("height", H)
        root.set("width", f"{Wc}px")
        root.set("height", f"{Hc}px")
        root.set("viewBox", f"{X0 / zoom} {Y0 / zoom} {Wc / zoom} {Hc / zoom}")
        root.set("visibility", "hidden")
        for e in label.elems:
            e.set("visibility", "visible")
        svg = etree.tostring(root, encoding="unicode")
        png = resvg_py.svg_to_bytes(svg_string=svg)
    finally:
        for e in label.elems:
            del e.attrib["visibility"]
        for k, v in saved.items():
            if v is None:
                root.attrib.pop(k, None)
            else:
                root.set(k, v)
        del inner.attrib["width"]
        del inner.attrib["height"]
    a = np.asarray(Image.open(io.BytesIO(bytes(png))).convert("RGBA"))[:, :, 3]
    ys, xs = np.nonzero(a >= threshold)
    if len(xs) == 0:
        return None
    return (X0 + xs.min(), Y0 + ys.min(), X0 + xs.max() + 1, Y0 + ys.max() + 1)


def edge_errors(pred, measured):
    """Signed edge differences predicted - measured, in pixels."""
    return [p - m for p, m in zip(pred, measured)]


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0
