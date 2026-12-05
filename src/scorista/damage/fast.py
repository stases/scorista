"""The fast path of a recipe: uint8 OpenCV steps, one remap for all geometry, and any region
of the output page computed on its own.

`apply_fast(image, recipe, rng, region)` gives the same page as `apply_recipe(image, recipe,
rng)` up to the geometry: both run the same print-stage functions (`pixels.region_step`, keyed
by position, so a region is exactly that region of the page); the reference evaluates the
inverse map at every output pixel and interpolates in floating point, the fast path evaluates
it on an 8 or 16 px grid, interpolates the grid bilinearly and samples with `cv2.remap` (1/32 px
weights). tests/damage/test_fast.py states and checks the tolerance.

Supported steps: GaussianBlur, FieldNoise, Threshold, Spread, Blots, RegionalInk, JointFill,
EdgeBumps and Exposure before the geometry; the geometric block; Threshold and Exposure after it
(the engraved and inked presets).
"""

from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

from .geometry import Spatial
from .pixels import (
    KEYED,
    REGION_STEPS,
    Exposure,
    FieldNoise,
    Threshold,
    blur_u8,
    gaussian_kernel,
    noise_threshold,
    support,
)
from .pixels import region_step as _step


def _plan(recipe, rng):
    """(pre, post) lists of (step, key), keys drawn in the order apply_recipe draws them."""
    rng = np.random.default_rng(rng)
    pre, post, seen = [], [], False
    for step in recipe.steps:
        if isinstance(step, Spatial):
            seen = True
            continue
        allowed = Threshold | Exposure if seen else REGION_STEPS
        if not isinstance(step, allowed):
            raise ValueError(f"the fast path does not support {type(step).__name__} here")
        key = int(rng.integers(0, 2**63)) if isinstance(step, KEYED) else 0
        (post if seen else pre).append((step, key))
    return pre, post, seen


def _print(pixels, steps, x0, y0, x1, y1):
    """The print steps on source pixels [y0, y1) x [x0, x1), read with the padding the steps
    need; the result covers exactly that window."""
    h, w = pixels.shape
    pad = sum(support(step) for step, _ in steps)
    cx0, cy0 = max(0, x0 - pad), max(0, y0 - pad)
    cx1, cy1 = min(w, x1 + pad), min(h, y1 + pad)
    crop = pixels[cy0:cy1, cx0:cx1]
    i = 0
    while i < len(steps):
        step, key = steps[i]
        following = steps[i + 1][0] if i + 1 < len(steps) else None
        if isinstance(step, FieldNoise) and isinstance(following, Threshold):
            crop = noise_threshold(crop, step, following, key, (cx0, cy0))
            i += 2
            continue
        crop = _step(crop, step, key, (cx0, cy0))
        i += 1
    return crop[y0 - cy0 : y1 - cy0, x0 - cx0 : x1 - cx0]


def apply_fast(image, recipe, rng, region=None) -> Image.Image:
    """The damaged page, or only its output pixels [y0, y1) x [x0, x1) for region
    (x0, y0, x1, y1), as an 8-bit grey image."""
    pixels = np.asarray(image.convert("L") if isinstance(image, Image.Image) else image)
    if pixels.shape[::-1] != tuple(recipe.size):
        raise ValueError("image size differs from the clean page size in the recipe")
    pre, post, geometric = _plan(recipe, rng)
    width, height = recipe.geometry.size
    x0, y0, x1, y1 = (0, 0, width, height) if region is None else (int(v) for v in region)
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise ValueError("region must lie inside the output canvas")
    if not geometric:
        out = _print(pixels, pre, x0, y0, x1, y1)
    else:
        geometry = recipe.geometry
        nodes = geometry.inverse_nodes(x0, y0, x1, y1)
        sigma = geometry.band_limit
        r = max(len(gaussian_kernel(s)) // 2 for s in sigma) + 2
        # bilinear interpolation stays inside the nodes' range
        sx0, sx1 = int(np.floor(nodes[0].min())) - r, int(np.ceil(nodes[0].max())) + r + 1
        sy0, sy1 = int(np.floor(nodes[1].min())) - r, int(np.ceil(nodes[1].max())) + r + 1
        h, w = pixels.shape
        sx0, sy0, sx1, sy1 = max(0, sx0), max(0, sy0), min(w, sx1), min(h, sy1)
        if sx0 >= sx1 or sy0 >= sy1:  # the region shows only paper beyond the page
            out = np.full((y1 - y0, x1 - x0), 255, np.uint8)
        else:
            source = blur_u8(_print(pixels, pre, sx0, sy0, sx1, sy1), *sigma)
            map_x, map_y = geometry.inverse_grid(x0, y0, x1, y1, nodes, (sx0, sy0))
            out = cv2.remap(
                source,
                map_x,
                map_y,
                cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=255,
            )
    for step, key in post:
        out = _step(out, step, key, (x0, y0))
    return Image.fromarray(np.ascontiguousarray(out))
