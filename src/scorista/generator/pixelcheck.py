"""Pixel-level checks of label boxes.

`ink_box`: for a label we hide everything in the SVG except that label's own
primitives, rasterise only a small crop around the predicted box, and measure
the tight bounding box of the inked pixels (alpha >= 50 %).  Comparing that with
the geometric box tells how exact the geometric method is.  This is validation
only (about 30 ms per label); text labels are not an independent check, because
their boxes come from an isolated render already.

Reverse checks on the delivered page image, for labels of things not drawn on
it (e.g. hidden elements, which `ink_box` cannot see because it forces the
label's primitives visible): `blank_labels` lists labels whose box holds no ink
at all (cheap, every label; a box on a staff line always holds ink), and
`ink_on_page` gives the share of a label's own ink that is dark on the page.
"""

from __future__ import annotations

import io
import math

import numpy as np
import resvg_py
from lxml import etree
from PIL import Image

from .render import resvg_fonts

SVG_NS = "{http://www.w3.org/2000/svg}"


def _isolated_alpha(page, label, zoom: float, margin: int):
    """Alpha channel of the label's own primitives rendered alone in a crop around its
    box, and the crop's pixel origin.  The page tree is restored exactly afterwards."""
    root = page.tree.getroot()
    inner = root.find(f"{SVG_NS}svg")
    touched = {root: ("width", "height", "viewBox", "visibility"), inner: ("width", "height")}
    touched.update({e: ("visibility",) for e in label.elems})
    saved = {el: {k: el.get(k) for k in keys} for el, keys in touched.items()}
    x0, y0, x1, y1 = label.box
    X0, Y0 = math.floor(x0) - margin, math.floor(y0) - margin
    Wc, Hc = math.ceil(x1) + margin - X0, math.ceil(y1) + margin - Y0
    try:
        inner.set("width", saved[root]["width"])
        inner.set("height", saved[root]["height"])
        root.set("width", f"{Wc}px")
        root.set("height", f"{Hc}px")
        root.set("viewBox", f"{X0 / zoom} {Y0 / zoom} {Wc / zoom} {Hc / zoom}")
        root.set("visibility", "hidden")
        for e in label.elems:
            e.set("visibility", "visible")
        svg = etree.tostring(root, encoding="unicode")
        png = resvg_py.svg_to_bytes(svg_string=svg, **resvg_fonts())
    finally:
        for el, attrs in saved.items():
            for k, v in attrs.items():
                if v is None:
                    el.attrib.pop(k, None)
                else:
                    el.set(k, v)
    return np.asarray(Image.open(io.BytesIO(bytes(png))).convert("RGBA"))[:, :, 3], X0, Y0


def ink_box(page, label, zoom: float, margin: int = 10, threshold: int = 128):
    """Tight pixel box (x0, y0, x1, y1) of the label rendered in isolation."""
    a, X0, Y0 = _isolated_alpha(page, label, zoom, margin)
    ys, xs = np.nonzero(a >= threshold)
    if len(xs) == 0:
        return None
    return (X0 + xs.min(), Y0 + ys.min(), X0 + xs.max() + 1, Y0 + ys.max() + 1)


def ink_on_page(page, label, zoom: float, img: Image.Image, threshold: int = 128) -> float:
    """Share of the label's own ink (rendered in isolation) that is dark in the page
    image `img`.  A label of something not drawn on the page scores near 0."""
    a, X0, Y0 = _isolated_alpha(page, label, zoom, 0)
    ys, xs = np.nonzero(a >= threshold)
    if len(xs) == 0:
        return 0.0
    grey = np.asarray(img.convert("L"))
    ys, xs = ys + Y0, xs + X0
    inside = (ys >= 0) & (ys < grey.shape[0]) & (xs >= 0) & (xs < grey.shape[1])
    return float((grey[ys[inside], xs[inside]] < threshold).sum() / len(xs))


def blank_labels(img: Image.Image, page, threshold: int = 128) -> list:
    """Labels whose box contains no pixel darker than `threshold` in the page image."""
    grey = np.asarray(img.convert("L"))
    out = []
    for lab in page.labels:
        x0, y0, x1, y1 = lab.box
        crop = grey[max(0, math.floor(y0)) : math.ceil(y1), max(0, math.floor(x0)) : math.ceil(x1)]
        if crop.size == 0 or crop.min() >= threshold:
            out.append(lab)
    return out


def edge_errors(pred, measured):
    """Signed edge differences predicted - measured, in pixels."""
    return [p - m for p, m in zip(pred, measured, strict=True)]


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0
