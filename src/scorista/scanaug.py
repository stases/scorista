"""Scan damage for training loaders: the recipes and the label map of `scorista.damage`, applied
with OpenCV fast enough to draw a fresh recipe for every sample.

`ScanDamage.draw` samples a recipe (a random staff space, and with probability `1 - p_clean`
the geometric and photometric steps of a `scorista.damage` preset). `apply` renders it: one
`cv2.remap` for the whole geometric block, through the inverse map of the recipe's own
`Geometry` evaluated on a coarse grid and interpolated (the maps are smooth), after the same
anti-aliasing blur as the reference; the photometric steps with OpenCV equivalents.
`map_boxes` moves label boxes through the recipe's forward map (`Geometry.map_points`).
`tests/test_scanaug.py` checks this path against `scorista.damage.apply_recipe`.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import cv2
import numpy as np

from scorista.damage import Recipe, sample_recipe
from scorista.damage.geometry import Bend, Crop, Scale, Spatial, Translate, Warp, _transform
from scorista.damage.pixels import (
    JPEG,
    Exposure,
    GaussianBlur,
    MotionBlur,
    Noise,
    Paper,
    Speckle,
    ThinStrokes,
    Threshold,
)

GRID = 16  # output pixels between evaluations of the inverse map
EDGE_POINTS = 16  # samples per box edge for the forward map (bends curve the edges)
MIN_VISIBLE = 0.5  # a box cut by the page edge is kept when this share of it remains
DRAWS = 5  # draws tried by ScanDamage.draw_on_page
MIN_SIDE = 2.0  # px; the smallest box side after mapping
INK_LEVEL = 160  # grey level below which a pixel is ink, for `ink_kept`
INK_FLOOR = 0.5  # the least share of a staff's or barline's ink a damaged page may keep
ASPECT_MAX = 1.02  # the recipes stretch the width by up to this factor


@dataclass(frozen=True)
class ScanDamage:
    """What a loader draws per image: a staff space uniform in `staff_space` (px, capped per
    image by `draw`'s `max_staff_space`), and with probability `1 - p_clean` the other steps
    of `preset` (`scorista.damage.sample_recipe`, without bleed-through)."""

    staff_space: tuple[float, float] = (7.0, 12.0)
    p_clean: float = 0.3
    preset: str = "scan_low"
    seed: int = 0
    binarise_min: float = 9.0  # px per staff space; no Threshold step below (it erases lines)

    def draw(self, size, staff_space: float, rng, max_staff_space: float | None = None) -> Recipe:
        """The scan part of a recipe of `preset` (`split`; the print part of the engraved
        presets is printed offline, `scorista.layout.versions`), redrawn at the target staff
        space (`at_staff_space`)."""
        hi = (
            self.staff_space[1]
            if max_staff_space is None
            else min(self.staff_space[1], max_staff_space)
        )
        target = rng.uniform(min(self.staff_space[0], hi), hi)
        if rng.random() < self.p_clean:
            return Recipe(size, staff_space, (Scale(target),))
        _, scan = split(sample_recipe(self.preset, size, staff_space, rng))
        steps = tuple(
            s
            for s in at_staff_space(scan.steps, target)
            if not (isinstance(s, Threshold) and target < self.binarise_min)
        )
        return Recipe(size, staff_space, steps)

    def draw_on_page(
        self, size, staff_space, boxes, rng, max_staff_space=None
    ) -> tuple[Recipe, bool]:
        """(recipe, fallback): a recipe that keeps every box whole on the page (no label is cut
        by the page edge, so no visible ink goes unlabelled), up to DRAWS draws; else the last
        draw without its geometric steps other than the scale, its pixel steps kept (fallback
        True)."""
        for _ in range(DRAWS):
            recipe = self.draw(size, staff_space, rng, max_staff_space)
            if on_page(recipe.geometry, boxes):
                return recipe, False
        steps = tuple(s for s in recipe.steps if isinstance(s, Scale) or not isinstance(s, Spatial))
        return Recipe(size, staff_space, steps), True

    def sample(self, raw, image, cls, xywhn, staff_space: float, rng):
        """The loader's view of a stored page (`raw`, H x W uint8; `image`, its path, is not
        needed here): `damage_page` of the page; the record names the version, "clean" for a
        draw of the scale alone (`p_clean`), else the preset."""
        out, boxes, keep, recipe, fallback = damage_page(
            self, raw, xyxy(xywhn, raw.shape), staff_space, rng
        )
        version = "clean" if len(recipe.steps) == 1 and not fallback else self.preset
        return out, boxes, keep, recipe, {"version": version, "fallback": fallback}

    def describe(self) -> dict:
        return {**asdict(self), "staff_space": list(self.staff_space), "version": self.version()}

    def version(self) -> dict:
        """What a damaged validation set must share with the training damage: the code of
        `scorista.damage` and of this module (a hash of the files), the preset and the
        staff-space range. `p_clean` and `seed` may differ."""
        ranges = json.dumps(
            {
                "preset": self.preset,
                "staff_space": list(self.staff_space),
                "binarise_min": self.binarise_min,
            }
        )
        return {
            "code_sha256": code_hash(),
            "preset": self.preset,
            "ranges_sha256": hashlib.sha256(ranges.encode()).hexdigest(),
        }


def xyxy(xywhn, shape) -> np.ndarray:
    """YOLO boxes (normalised centre, width, height) in pixels (x0, y0, x1, y1) of a page of
    `shape` (H, W)."""
    h, w = shape
    b = np.asarray(xywhn, float).reshape(-1, 4) * [w, h, w, h]
    return np.column_stack([b[:, :2] - b[:, 2:] / 2, b[:, :2] + b[:, 2:] / 2])


def damage_page(damage: ScanDamage, pixels, boxes, staff_space: float, rng):
    """(damaged page, boxes moved with it, boxes kept, recipe, fallback) for a stored page: a
    recipe of `damage` that cuts no box and does not enlarge the page (`draw_on_page`)."""
    h, w = pixels.shape
    recipe, fallback = damage.draw_on_page(
        (w, h), staff_space, boxes, rng, staff_space / ASPECT_MAX
    )
    image = apply(np.asarray(pixels), recipe, rng)
    mapped, keep = map_boxes(recipe.geometry, boxes)
    return image, mapped, keep, recipe, fallback


def code_hash() -> str:
    """SHA-256 over the source files that define the recipes and how they are applied."""
    here = Path(__file__).parent
    files = sorted((here / "damage").glob("*.py")) + [Path(__file__)]
    h = hashlib.sha256()
    for f in files:
        h.update(f.name.encode() + b"\0" + f.read_bytes())
    return h.hexdigest()


def _blur_kernel(sigma: float) -> int:
    return 1 if sigma < 0.05 else 2 * math.ceil(3 * sigma) + 1


def warp(gray: np.ndarray, geometry) -> np.ndarray:
    """The geometric block of a recipe applied to a uint8 page, as `Geometry.resample` does:
    a Gaussian band limit for minification, then bilinear sampling, white outside the page."""
    if not geometry.inverse:
        return gray.copy()
    sigmas = [0.5 * max(0.0, 1 / s**2 - 1) ** 0.5 for s in geometry.scale_xy]
    kx, ky = (_blur_kernel(s) for s in sigmas)
    if kx > 1 or ky > 1:
        gray = cv2.GaussianBlur(
            gray, (kx, ky), sigmaX=max(sigmas[0], 1e-3), sigmaY=max(sigmas[1], 1e-3)
        )
    width, height = geometry.size
    nx, ny = math.ceil(width / GRID) + 2, math.ceil(height / GRID) + 2
    # Coarse nodes at output pixel positions (i + 0.5) * GRID - 0.5 for i = -1 .. n; an
    # INTER_LINEAR resize by GRID then puts node i + 1 at output pixel (i + 1.5) * GRID - 0.5,
    # so cropping GRID pixels aligns the interpolated map with the output pixels.
    px = (np.arange(nx) - 0.5) * GRID - 0.5
    py = (np.arange(ny) - 0.5) * GRID - 0.5
    x, y = _transform(geometry.inverse, px[None, :] + 0.5, py[:, None] + 0.5)  # page-edge coords
    maps = [
        cv2.resize(
            (v - 0.5).astype(np.float32), (nx * GRID, ny * GRID), interpolation=cv2.INTER_LINEAR
        )[GRID : GRID + height, GRID : GRID + width]
        for v in np.broadcast_arrays(x, y)
    ]
    return cv2.remap(
        gray, maps[0], maps[1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=255
    )


def _lut(values) -> np.ndarray:
    return np.clip(np.rint(values), 0, 255).astype(np.uint8)


def photometric(gray: np.ndarray, step, rng) -> np.ndarray:
    """One photometric step of `scorista.damage.pixels` on a uint8 page."""
    h, w = gray.shape
    match step:
        case GaussianBlur(sigma):
            k = _blur_kernel(sigma)
            return cv2.GaussianBlur(gray, (k, k), sigma) if k > 1 else gray
        case MotionBlur(s):
            kernel = np.array([[s / 2, 1 - s, s / 2]], np.float32)
            return cv2.filter2D(gray, -1, kernel, borderType=cv2.BORDER_REPLICATE)
        case Noise(sigma):
            noise = np.empty((h, w), np.float32)
            cv2.setRNGSeed(int(rng.integers(2**31)))
            cv2.randn(noise, 0.0, float(sigma))
            return cv2.add(gray, noise, dtype=cv2.CV_8U)
        case JPEG(quality):
            ok, buf = cv2.imencode(".jpg", gray, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
            return cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
        case Exposure(contrast, brightness, gamma):
            curve = np.arange(256) / 255
            return cv2.LUT(gray, _lut(255 * ((curve**gamma - 0.5) * contrast + 0.5 + brightness)))
        case Paper(tone, shade):
            x = np.linspace(0, 1, w, dtype=np.float32)
            y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
            field = tone * (1 - shade * (0.8 * (1 - x) ** 3 + 0.2 * y**2))
            return cv2.multiply(gray, field, dtype=cv2.CV_8U)
        case Threshold(level):
            return cv2.LUT(gray, np.where(np.arange(256) < level, 0, 255).astype(np.uint8))
        case ThinStrokes(rate, radius):
            mask = np.zeros((h, w), np.uint8)
            for x, y in rng.integers((w, h), size=(round(rate * w * h / 1e6), 2)):
                cv2.circle(mask, (int(x), int(y)), int(radius), 1, -1)
            out = gray.copy()
            np.copyto(out, cv2.dilate(gray, np.ones((3, 3), np.uint8)), where=mask.astype(bool))
            return out
        case Speckle(fraction):
            out = gray.copy()
            count = round(w * h * fraction)
            idx = rng.integers(w * h, size=count)
            flat = out.reshape(-1)
            flat[idx] = np.minimum(flat[idx], rng.integers(16, 144, count)).astype(np.uint8)
            return out
        case _:
            raise ValueError(f"no fast path for {step}")


def apply(gray: np.ndarray, recipe: Recipe, rng) -> np.ndarray:
    """A uint8 page (H x W) damaged by `recipe`; rng drives the stochastic pixel steps."""
    if gray.shape[::-1] != tuple(recipe.size):
        raise ValueError("image size differs from the clean page size in the recipe")
    rng = np.random.default_rng(rng)
    warped = False
    for step in recipe.steps:
        if isinstance(step, Spatial):
            if not warped:
                gray = warp(gray, recipe.geometry)
                warped = True
        else:
            gray = photometric(gray, step, rng)
    return gray


def ink_kept(damaged, reference, boxes, dark: int = INK_LEVEL, min_ink: int = 3) -> np.ndarray:
    """Per box (output pixels), the dark pixels of the damaged page over those of the
    `reference` (the same geometry without the pixel steps); NaN where the reference has fewer
    than `min_ink` dark pixels."""
    out = np.full(len(boxes), np.nan)
    for k, (x0, y0, x1, y1) in enumerate(np.asarray(boxes).reshape(-1, 4)):
        sl = (slice(int(y0), int(math.ceil(y1))), slice(int(x0), int(math.ceil(x1))))
        ref = int((reference[sl] < dark).sum())
        if ref >= min_ink:
            out[k] = (damaged[sl] < dark).sum() / ref
    return out


def split(recipe: Recipe) -> tuple[Recipe, Recipe]:
    """(print, scan): the steps before the geometric block (ink on paper, in the clean page's
    pixels, which leave every label where it is) and the rest (the geometric block and the
    steps after it), both on the clean page's size and staff space. Applying the print part,
    then the scan part, is applying the recipe."""
    first = next((i for i, s in enumerate(recipe.steps) if isinstance(s, Spatial)), None)
    k = len(recipe.steps) if first is None else first
    return (
        Recipe(recipe.size, recipe.staff_space, recipe.steps[:k]),
        Recipe(recipe.size, recipe.staff_space, recipe.steps[k:]),
    )


def at_staff_space(steps: tuple, target: float) -> tuple:
    """Steps whose first geometric step is a `Scale`, redrawn for the output staff space
    `target`: the lengths the presets draw in output pixels (warp bends, bend, translation,
    crop) scaled by `target` over the Scale's own target, so that the map is the same in staff
    spaces (a warp's slope bound does not change). Angles, perspective, aspect and the
    photometric steps are kept."""
    scale = next((s for s in steps if isinstance(s, Spatial)), None)
    if not isinstance(scale, Scale):
        return steps
    f = target / scale.target_staff_space
    out = []
    for s in steps:
        match s:
            case Scale():
                s = replace(s, target_staff_space=target)
            case Warp(fan, bends):
                s = Warp(fan, tuple(b * f for b in bends))
            case Bend(rise):
                s = Bend(rise * f)
            case Translate(dx, dy):
                s = Translate(dx * f, dy * f)
            case Crop(left, top, right, bottom):
                s = Crop(*(round(v * f) for v in (left, top, right, bottom)))
        out.append(s)
    return tuple(out)


def geometry_only(recipe: Recipe) -> Recipe:
    return Recipe(
        recipe.size, recipe.staff_space, tuple(s for s in recipe.steps if isinstance(s, Spatial))
    )


def map_boxes(geometry, boxes) -> tuple[np.ndarray, np.ndarray]:
    """Boxes (N x 4, x0 y0 x1 y1, page-edge pixels) through the forward map, clipped to the
    output page and widened about their centre to at least MIN_SIDE px in each direction (a
    hyphen or a dot at a small staff space stays a target): (boxes, keep), keep marking those
    with at least MIN_VISIBLE of the mapped box on the page."""
    raw = map_outlines(geometry, boxes)
    width, height = geometry.size
    size = np.array([width, height, width, height], float)
    out = np.clip(raw, 0, size)
    area = lambda b: (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])  # noqa: E731
    keep = area(out) >= MIN_VISIBLE * np.maximum(area(raw), 1e-9)
    keep &= (out[:, 2] > out[:, 0]) & (out[:, 3] > out[:, 1])
    for k in (0, 1):  # x, then y
        lo, hi = out[:, k], out[:, k + 2]
        grow = np.maximum(MIN_SIDE - (hi - lo), 0) / 2
        lo, hi = lo - grow, hi + grow
        shift = np.maximum(-lo, 0) - np.maximum(hi - size[k], 0)  # back onto the page
        out[:, k], out[:, k + 2] = lo + shift, hi + shift
    return out, keep


def on_page(geometry, boxes, tolerance: float = 0.5) -> bool:
    """True when every mapped box lies on the output page (within `tolerance` px)."""
    raw = map_outlines(geometry, boxes)
    width, height = geometry.size
    return bool(
        (raw[:, :2] >= -tolerance).all()
        and (raw[:, 2] <= width + tolerance).all()
        and (raw[:, 3] <= height + tolerance).all()
    )


def map_outlines(geometry, boxes) -> np.ndarray:
    """The box of each box's mapped outline (EDGE_POINTS samples per edge), not clipped."""
    boxes = np.asarray(boxes, dtype=float).reshape(-1, 4)
    if not len(boxes):
        return boxes
    t = np.linspace(0, 1, EDGE_POINTS, endpoint=False)
    x0, y0, x1, y1 = (boxes[:, k : k + 1] for k in range(4))
    xs = np.hstack(
        [
            x0 + (x1 - x0) * t,
            np.broadcast_to(x1, (len(boxes), EDGE_POINTS)),
            x1 - (x1 - x0) * t,
            np.broadcast_to(x0, (len(boxes), EDGE_POINTS)),
        ]
    )
    ys = np.hstack(
        [
            np.broadcast_to(y0, (len(boxes), EDGE_POINTS)),
            y0 + (y1 - y0) * t,
            np.broadcast_to(y1, (len(boxes), EDGE_POINTS)),
            y1 - (y1 - y0) * t,
        ]
    )
    mapped = geometry.map_points(np.column_stack([xs.ravel(), ys.ravel()])).reshape(
        len(boxes), -1, 2
    )
    return np.column_stack(
        [mapped[..., 0].min(1), mapped[..., 1].min(1), mapped[..., 0].max(1), mapped[..., 1].max(1)]
    )
