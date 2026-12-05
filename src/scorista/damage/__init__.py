"""Reproducible scan damage for Pillow pages and generator pixel coordinates.

Build Recipe((width, height), staff_space_px, (Rotate(1), Noise(2))) or call
sample_recipe. For replay, store recipe.to_dict() and the starting seed passed
to apply_recipe (also identify back_page for a recipe containing BleedThrough).
Both functions accept a seed or a caller-owned numpy.random.Generator.
"""

from dataclasses import asdict, dataclass
from functools import cached_property
from typing import get_args

import numpy as np
from PIL import Image

from .fast import apply_fast as apply_fast
from .geometry import (
    Bend,
    Crop,
    Geometry,
    Perspective,
    Rotate,
    Scale,
    Spatial,
    Translate,
    Warp,
    compile_geometry,
)
from .pixels import (
    JPEG,
    BleedThrough,
    Blots,
    EdgeBumps,
    Exposure,
    FieldNoise,
    GaussianBlur,
    JointFill,
    MotionBlur,
    Noise,
    Paper,
    Photometric,
    RegionalInk,
    Speckle,
    Spread,
    ThinStrokes,
    Threshold,
    apply_step,
    gaussian_kernel,
)

_STEP_TYPES = {c.__name__: c for c in get_args(Spatial | Photometric)}


def tail_radius(kx, ky, level, noise):
    """Distance (between pixel centres) beyond which non-white pixels, blurred by the
    separable kernel (kx, ky), can no longer pull a pixel below `level` with additive noise
    bounded by `noise` grey levels. Infinite if the noise alone can."""
    allowed = (255 - level - noise - 0.5) / 255
    if allowed <= 0:
        return float("inf")
    weights = np.outer(ky, kx).ravel()
    ry, rx = len(ky) // 2, len(kx) // 2
    yy, xx = np.mgrid[-ry : ry + 1, -rx : rx + 1]
    dist = np.round(np.hypot(yy, xx).ravel(), 9)
    radii, group = np.unique(dist, return_inverse=True)
    per_radius = np.bincount(group, weights=weights, minlength=len(radii))
    tail = np.cumsum(per_radius[::-1])[::-1]  # weight at this distance or farther
    return float(radii[np.flatnonzero(tail > allowed).max()])


@dataclass(frozen=True)
class Recipe:
    """Ordered steps; geometric steps form a contiguous block for one resampling."""

    size: tuple[int, int]
    staff_space: float
    steps: tuple[Spatial | Photometric, ...]

    def __post_init__(self):
        object.__setattr__(self, "size", tuple(self.size))
        object.__setattr__(self, "steps", tuple(self.steps))
        indices = [i for i, step in enumerate(self.steps) if isinstance(step, Spatial)]
        if indices and indices[-1] - indices[0] + 1 != len(indices):
            raise ValueError("geometric steps must be contiguous")
        if any(type(step) not in _STEP_TYPES.values() for step in self.steps):
            raise ValueError("unknown step in recipe")

    @cached_property
    def geometry(self) -> Geometry:
        steps = [s for s in self.steps if isinstance(s, Spatial)]
        return compile_geometry(self.size, self.staff_space, steps)

    @cached_property
    def ink_margin(self) -> float:
        """Output pixels by which damaged ink (darker than 128) can lie outside the clean label
        boxes carried by the geometric map: every black output pixel lies within this distance
        of the mapped box of some label whose clean pixels are non-white near it. Grow mapped
        boxes by it to get a covering envelope. Infinite for steps it cannot bound.

        Derivation, in the clean page's pixels first. A non-white clean pixel lies within one
        pixel of its label's box (antialiasing). Blurs (GaussianBlur, MotionBlur) since the last
        threshold make one discrete kernel K; a pixel all of whose non-white sources lie beyond
        distance D receives at most 255 times the weight of K beyond D, so with FieldNoise
        bounded by A (three sigma, the clip) a Threshold at L can turn it black only for D
        below the radius where that tail weight first exceeds (255 - L - A - 0.5) / 255 (the
        0.5 for rounding). This holds however many labels surround the pixel. Spread adds its
        radius; holes (Blots of white) and ThinStrokes only remove ink. The geometric map adds
        its band-limit filter to K, and bilinear sampling reads source pixels within sqrt(2);
        the whole source distance is then multiplied by the map's largest stretch
        (Geometry.lipschitz). An output Threshold, or the end of a grey page, counts as the
        threshold at 128. Exposure is allowed only as a contrast about mid-grey at the end,
        which keeps every pixel on its side of 128. Specks (Blots of black, Speckle) are ink
        that belongs to no label and are not covered. Noise (unbounded), JPEG, Paper and
        BleedThrough make the margin infinite. Three steps are bounded only where no blur or
        noise is pending (on the clean page, or right after a threshold), where every non-white
        pixel lies within the margin: RegionalInk keeps paper white and darkness within black,
        so the tail bound above still holds and it adds nothing; JointFill adds its radius;
        EdgeBumps adds three sigma, the clip of its field.
        """
        inf = float("inf")
        kx, ky = np.ones(1), np.ones(1)
        noise, margin, level_out = 0.0, 1.0, 128
        geometric = [i for i, s in enumerate(self.steps) if isinstance(s, Spatial)]
        end_pre = geometric[0] if geometric else len(self.steps)
        for i, step in enumerate(self.steps):
            if isinstance(step, Spatial):
                continue
            post = i >= end_pre
            idle = not post and len(kx) == len(ky) == 1 and noise == 0
            match step:
                case GaussianBlur(sigma) if not post:
                    g = gaussian_kernel(sigma)
                    kx, ky = np.convolve(kx, g), np.convolve(ky, g)
                case MotionBlur(strength) if not post:
                    kx = np.convolve(kx, [strength / 2, 1 - strength, strength / 2])
                case FieldNoise(sigma, _) if not post:
                    noise += 3 * sigma
                case Threshold(level) if not post:
                    margin += tail_radius(kx, ky, level, noise)
                    kx, ky, noise = np.ones(1), np.ones(1), 0.0
                case Threshold(level) if post:
                    level_out = level
                case Spread(radius) if not post:
                    margin += max(radius, 0)
                case RegionalInk() if idle:
                    pass
                case JointFill(radius) if idle:
                    margin += radius
                case EdgeBumps(sigma) if idle:
                    margin += 3 * sigma
                case Exposure(_, 0, 1) if post and i == len(self.steps) - 1:
                    pass
                case Blots() | ThinStrokes() | Speckle():
                    pass
                case _:
                    return inf
        if not geometric:
            return margin + tail_radius(kx, ky, level_out, noise)
        sx, sy = self.geometry.band_limit
        kx, ky = np.convolve(kx, gaussian_kernel(sx)), np.convolve(ky, gaussian_kernel(sy))
        source = margin + tail_radius(kx, ky, level_out, noise) + 2**0.5
        return float(source * self.geometry.lipschitz(self.size))

    def map_label(self, corners):
        """A label's targets on the damaged page, or None if it left the canvas: `box`, its
        clean box carried by the map and clipped to the canvas (centre and axes of the drawn
        symbol); `envelope`, that box grown by ink_margin (None if unbounded), which covers its
        damaged ink; `cut`, whether part of it fell off the canvas."""
        mapped = self.geometry.map_label(corners)
        if mapped is None:
            return None
        box, cut = mapped
        m = self.ink_margin
        envelope = None
        if np.isfinite(m):
            w, h = self.geometry.size
            x0, y0, x1, y1 = box
            envelope = (max(x0 - m, 0), max(y0 - m, 0), min(x1 + m, w), min(y1 + m, h))
        return {"box": box, "envelope": envelope, "cut": cut}

    def to_dict(self):
        steps = []
        for step in self.steps:
            params = {
                k: v.item() if isinstance(v, np.generic) else v for k, v in asdict(step).items()
            }
            steps.append({"op": type(step).__name__, **params})
        return {
            "size": [int(n) for n in self.size],
            "staff_space": float(self.staff_space),
            "steps": steps,
        }

    @classmethod
    def from_dict(cls, data):
        steps = (
            _STEP_TYPES[s["op"]](**{k: v for k, v in s.items() if k != "op"}) for s in data["steps"]
        )
        return cls(tuple(data["size"]), data["staff_space"], tuple(steps))


# The engraved presets: a page printed from engraved plates and scanned in black and white, as
# the real validation scans (docs/scan-look.md has the measurements these ranges
# were fitted to). Lengths are in staff spaces of the page they apply to; specks and holes per
# 1000 square staff spaces (holes: of ink).
ENGRAVED = {
    "blur": (0.03, 0.06),  # Gaussian sigma before the print threshold
    "noise": (10.0, 20.0),  # FieldNoise sigma, grey levels
    "noise_scale": (0.06, 0.15),  # FieldNoise correlation length
    # print threshold, capped at 230 - 3 noise: no white pixel far from ink flips, and a pixel
    # turns black only if blur brings it 25 grey levels below white, which bounds the margin
    "level": (150, 195),
    # Ink spread in patches, then thinning in other patches: strokes thicken and thin along
    # their length (staff-line thickness varies by 11-16% on the scans) without a uniform
    # dilation that would fatten slurs and close small counters.
    "spread": (0.04, 0.09),  # ink-spread radius
    "spread_keep": (0.4, 1.0),
    "spread_patch": (0.4, 0.8),
    "thin": (0.04, 0.06),  # thinning radius (one pixel at 20-30 px per space)
    "thin_patch": (0.05, 0.2),
    "patch_scale": (0.4, 1.0),
    "holes": (0.0, 25.0),
    "hole_radius": (0.02, 0.06),
    "specks": (0.0, 1.0),
    "speck_radius": (0.02, 0.07),
    "fan": (0.05, 0.5),  # degrees, random sign
    "bend": (0.02, 0.10),  # standard deviation of each bow/S coefficient, clipped at 3 sd
    "bend_modes": 4,
    "warp_slope": 0.25,  # largest slope bound of the warp (Warp.slope_bound)
    "skew": (-0.15, 0.15),  # degrees
    "aspect": (0.99, 1.01),
    # grey version: contrast about mid-grey after the reduction, which keeps every pixel on
    # its side of 128 (the ink stays put) and gives the share of pure black of the scans
    "contrast": (1.0, 1.25),
}
ENGRAVED_TARGET = {"engraved_full": (29.0, 34.0), "engraved_low": (6.6, 7.8)}


def _engraved(preset, size, staff_space, rng):
    r = ENGRAVED
    u = rng.uniform
    target = u(*ENGRAVED_TARGET[preset])
    aspect = u(*r["aspect"])
    width = max(1, round(size[0] * target / staff_space * aspect))
    height = max(1, round(size[1] * target / staff_space))
    noise = u(*r["noise"])
    level = min(u(*r["level"]), 230 - 3 * noise)
    per_mpx = 1e6 / (1000 * staff_space**2)  # per 1000 square spaces -> per million pixels
    sd = u(*r["bend"]) * target
    bends = np.clip(rng.normal(0, sd, 2 * r["bend_modes"]), -3 * sd, 3 * sd)
    warp = Warp(rng.choice((-1, 1)) * u(*r["fan"]), tuple(bends))
    # On a short canvas (a strip) the same bends would fold the map: shrink the whole warp
    # until its slope bound is at most warp_slope, far from folding (1) and the limit (0.5).
    bound = warp.slope_bound(width, height)
    if bound > r["warp_slope"]:
        f = r["warp_slope"] / bound
        warp = Warp(warp.fan * f, tuple(b * f for b in warp.bends))
    steps = [
        # print: ink on paper, in the clean page's pixels
        GaussianBlur(u(*r["blur"]) * staff_space),
        FieldNoise(noise, u(*r["noise_scale"]) * staff_space),
        Threshold(int(level)),
        Spread(
            u(*r["spread"]) * staff_space,
            u(*r["spread_keep"]),
            u(*r["spread_patch"]),
            u(*r["patch_scale"]) * staff_space,
        ),
        Spread(
            -u(*r["thin"]) * staff_space,
            1.0,
            u(*r["thin_patch"]),
            u(*r["patch_scale"]) * staff_space,
        ),
        Blots(u(*r["holes"]) * per_mpx, u(*r["hole_radius"]) * staff_space, 255),
        Blots(u(*r["specks"]) * per_mpx, u(*r["speck_radius"]) * staff_space, 0),
        # scan: one geometric map
        Scale(target, aspect),
        warp,
        Rotate(u(*r["skew"])),
        Translate(*u(-0.15, 0.15, 2) * target),
        Crop(*(int(u(0, 0.004) * n) for n in (width, height, width, height))),
    ]
    if preset == "engraved_full":
        steps.append(Threshold(128))  # the bilevel scan
    else:
        steps.append(Exposure(u(*r["contrast"])))
    return Recipe(size, staff_space, tuple(steps))


# The inked presets: an engraved preset (same draws, so the same seed gives the same base
# recipe) plus three print effects of the real scans, each on a page with its probability, at
# the strengths tuned in docs/failures/03-new-degradations.md. Lengths in staff spaces. The
# study's smooth fields were cubic interpolations of normals on a lattice; a field_noise scale
# of 0.39 times that lattice spacing has the same half-correlation distance (measured), so the
# study's correlation lengths are converted by LATTICE.
LATTICE = 0.39
INKED = {
    "regional": 0.6,  # probability per page
    # sd of log ink darkness; the study drew up to 0.5, which erased a staff line for eight
    # spaces or more on 7 of 50 prints at 0.5 (3 of 50 sampled); 0.35 keeps that rare
    "regional_sigma": (0.15, 0.35),
    "regional_scale": (3.0 * LATTICE, 15.0 * LATTICE),
    "joint": 0.7,
    "joint_radius": (0.10, 0.25),
    "joint_keep": (0.6, 1.0),  # share of the page where it acts
    "joint_patch": (1.0 * LATTICE, 4.0 * LATTICE),
    "bumps": 0.5,
    # sd of the edge shift; keep it low: at 0.02-0.05 spaces the study's reader lost most
    # noteheads and clefs, and its realism probe told the pages apart more easily
    "bumps_sigma": (0.01, 0.025),
    "bumps_scale": (0.15 * LATTICE, 0.4 * LATTICE),
}
INKED_BASE = {"engraved_inked_full": "engraved_full", "engraved_inked_low": "engraved_low"}


def _inked(preset, size, staff_space, rng):
    recipe = _engraved(INKED_BASE[preset], size, staff_space, rng)
    r, u = INKED, rng.uniform
    regional = RegionalInk(u(*r["regional_sigma"]), u(*r["regional_scale"]) * staff_space)
    joint = JointFill(
        u(*r["joint_radius"]) * staff_space,
        u(*r["joint_keep"]),
        u(*r["joint_patch"]) * staff_space,
        staff_space,
    )
    bumps = EdgeBumps(u(*r["bumps_sigma"]) * staff_space, u(*r["bumps_scale"]) * staff_space)
    on = rng.random(3) < (r["regional"], r["joint"], r["bumps"])
    steps = list(recipe.steps)
    # joint fill, then edge bumps, after the print threshold and the spread, before the blots
    k = next(i for i, s in enumerate(steps) if isinstance(s, Blots))
    steps[k:k] = [s for s, keep in zip((joint, bumps), on[1:], strict=True) if keep]
    if on[0]:  # on the clean page, before the print blur and threshold
        steps.insert(0, regional)
    return Recipe(size, staff_space, tuple(steps))


def sample_recipe(preset, size, staff_space, rng, *, bleed_through=False):
    """Sample concrete parameters. Set bleed_through when a reverse-side page is available.

    Presets: scan_low, scan_full (generic scans, ranges not fitted to real pages);
    engraved_full, engraved_low (fitted to the black-and-white validation scans: bilevel at
    29-34 px per staff space, and that page reduced to grey at about 7 px per space); and
    engraved_inked_full, engraved_inked_low (the engraved presets plus regional inking, joint
    fill and edge bumps, INKED). The engraved presets ignore bleed_through.
    """
    rng = np.random.default_rng(rng)
    if preset in INKED_BASE:
        return _inked(preset, size, staff_space, rng)
    if preset in ENGRAVED_TARGET:
        return _engraved(preset, size, staff_space, rng)
    # The 1024 px validation scans have ~7 px per space. Original scans are ~20–33;
    # include 18 px at the lower end to bridge to the ~21 px generator renders.
    lo, hi = {"scan_low": (7, 10), "scan_full": (18, 33)}[preset]
    target = rng.uniform(lo, hi)
    aspect = rng.uniform(0.98, 1.02)
    width = max(1, round(size[0] * target / staff_space * aspect))
    height = max(1, round(size[1] * target / staff_space))
    steps = []
    if bleed_through:
        steps.append(BleedThrough(rng.uniform(0.025, 0.09)))
    steps.append(Scale(target, aspect))
    # Include aligned flatbed scans as well as skewed/slightly bowed pages.
    if rng.random() < 0.7:
        steps.extend(
            [
                Rotate(rng.uniform(-2, 2)),
                Bend(rng.uniform(-0.006, 0.006) * width),
                Perspective(*rng.uniform(-0.004, 0.004, 2)),
            ]
        )
    steps.extend(
        [
            Translate(*rng.uniform(-0.15, 0.15, 2) * target),
            Crop(*(int(rng.uniform(0, 0.006) * n) for n in (width, height, width, height))),
            ThinStrokes(rng.uniform(5, 25), max(1, round(target * 0.3))),
            Paper(rng.uniform(0.93, 1), rng.uniform(0.02, 0.12)),
            Exposure(rng.uniform(0.97, 1.08), rng.uniform(-0.015, 0.015), rng.uniform(0.9, 1.15)),
            GaussianBlur(rng.uniform(0.025, 0.060) * target),
            MotionBlur(rng.uniform(0, 0.22)),
            Noise(rng.uniform(0.8, 3)),
            Speckle(rng.uniform(0.00002, 0.00018)),
            JPEG(int(rng.integers(50, 93))),
        ]
    )
    if rng.random() < 0.2:
        steps.append(Threshold(int(rng.integers(145, 186))))
    return Recipe(size, staff_space, tuple(steps))


def apply_recipe(image: Image.Image, recipe: Recipe, rng, *, back_page=None) -> Image.Image:
    """Return a new 8-bit grayscale page. rng supplies all stochastic pixel effects."""
    if image.size != recipe.size:
        raise ValueError("image size differs from the clean page size in the recipe")
    rng = np.random.default_rng(rng)
    result = image.convert("L")
    warped = False
    for step in recipe.steps:
        if isinstance(step, Spatial):
            if not warped:
                result = recipe.geometry.resample(result)
                warped = True
        else:
            result = apply_step(result, step, rng, back_page)
    return result
