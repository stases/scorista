"""Pictures for looking at a page pair: the two versions side by side, and full-resolution crops."""

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

RED, BLUE = (215, 30, 30), (20, 90, 230)


def _ink_mask(gray: np.ndarray) -> np.ndarray:
    g = gray.astype(np.float32)
    paper = np.median(g)
    return g < paper - 0.5 * (paper - np.percentile(g, 0.5))


def side_by_side(small: np.ndarray, warped: np.ndarray, path: Path, title: str) -> None:
    """LEGATO page | full page reduced and carried into the LEGATO frame | difference
    (black: ink in both, red: LEGATO only, blue: full page only)."""
    a, b = _ink_mask(small), _ink_mask(warped)
    diff = np.full(small.shape + (3,), 255, np.uint8)
    diff[a & b] = 0
    diff[a & ~b] = RED
    diff[~a & b] = BLUE
    gap = np.full((small.shape[0], 16, 3), 255, np.uint8)
    rgb = [np.repeat(x[..., None], 3, 2) for x in (small, warped)]
    body = np.concatenate([rgb[0], gap, rgb[1], gap, diff], 1)
    head = np.full((28, body.shape[1], 3), 255, np.uint8)
    im = Image.fromarray(np.concatenate([head, body], 0))
    d = ImageDraw.Draw(im)
    w = small.shape[1] + 16
    d.text((4, 8), f"{title}  LEGATO page", fill=(0, 0, 0))
    d.text((w + 4, 8), "full page, reduced and mapped into the LEGATO frame", fill=(0, 0, 0))
    d.text((2 * w + 4, 8), "black both, red LEGATO only, blue full page only", fill=(0, 0, 0))
    im.save(path)


def system_crops(
    full: np.ndarray,
    staves: list[dict],
    space: float,
    path: Path,
    zoom_path: Path,
    per_system: int = 4,
    zoom_w: int = 1600,
) -> None:
    """Full-resolution crop of the first two systems (the first 2 x per_system staves), and a zoom
    (left part of the first system, native pixels) with the fitted staff lines as thin red lines."""
    h, w = full.shape
    s = space if space == space else 30.0

    def top(st):
        return min(np.polyval(st["lines"][0]["fit"], [st["lines"][0]["x0"], st["lines"][0]["x1"]]))

    def bottom(st):
        return max(np.polyval(st["lines"][4]["fit"], [st["lines"][4]["x0"], st["lines"][4]["x1"]]))

    if staves:
        two = staves[: 2 * per_system]
        y0, y1 = int(max(0, top(two[0]) - 6 * s)), int(min(h, bottom(two[-1]) + 6 * s))
        one = staves[:per_system]
        zy0, zy1 = int(max(0, top(one[0]) - 4 * s)), int(min(h, bottom(one[-1]) + 4 * s))
        zx0 = int(max(0, min(ln["x0"] for ln in one[0]["lines"]) - 6 * s))
    else:
        y0, y1, zy0, zy1, zx0 = 0, h // 2, 0, min(h, 1200), 0
    Image.fromarray(full[y0:y1]).save(path)
    zx1 = min(w, zx0 + zoom_w)
    im = Image.fromarray(full[zy0:zy1, zx0:zx1]).convert("RGB")
    d = ImageDraw.Draw(im)
    for st in staves:
        for ln in st["lines"]:
            x = np.arange(max(zx0, ln["x0"]), min(zx1, ln["x1"]), 4.0)
            y = np.polyval(ln["fit"], x)
            pts = [(a - zx0, b - zy0) for a, b in zip(x, y, strict=True) if zy0 <= b < zy1]
            if len(pts) > 1:
                d.line(pts, fill=RED, width=1)
    im.save(zoom_path)
