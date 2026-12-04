"""Reproducible scan damage for Pillow pages and generator pixel coordinates.

Build Recipe((width, height), staff_space_px, (Rotate(1), Noise(2))) or call
sample_recipe. For replay, store recipe.to_dict() and the starting seed passed
to apply_recipe (also identify back_page for a recipe containing BleedThrough).
Both functions accept a seed or a caller-owned numpy.random.Generator.
"""

from dataclasses import asdict, dataclass
from functools import cached_property
from statistics import NormalDist
from typing import get_args

import numpy as np
from PIL import Image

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
    Exposure,
    FieldNoise,
    GaussianBlur,
    MotionBlur,
    Noise,
    Paper,
    Photometric,
    Speckle,
    Spread,
    ThinStrokes,
    Threshold,
    apply_step,
)

_STEP_TYPES = {c.__name__: c for c in get_args(Spatial | Photometric)}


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
        """Output pixels by which a label's damaged ink (darker than 128) may lie outside its
        clean box carried by the geometric map. The rule for labels: grow every mapped box by
        this much on each side (tests/damage/test_engraved.py checks it shape by shape).

        Derivation: outside a box, all of that label's ink lies beyond one edge of the box, in a
        half-plane. After Gaussian blurs of total variance s^2, a pixel at distance d from that
        half-plane is darkened by at most 255 (1 - Phi(d / s)), so a later Threshold at L with
        additive noise bounded by A (three sigma of FieldNoise, four of Noise) turns it black
        only if d < s Phi^-1((L + A) / 255); a page that ends grey counts as thresholded at 128.
        Spread adds its radius. The geometric map scales the bound, plus one source pixel for
        anti-aliased clean edges, by its largest scale (5% more for Warp and Perspective
        stretch) and adds one pixel for bilinear resampling and the minification filter. Ink
        where two labels' blurs overlap (a closed gap) is covered only by the box of the
        nearer label. Specks (Blots and Speckle below 128) are new ink that belongs to no
        label and are not covered; JPEG, Paper and BleedThrough are taken not to move ink
        edges, and so is Exposure, which keeps them exactly with gamma 1 and brightness 0 (as
        in engraved_low).
        """
        margin, variance, noise = 0.0, 0.0, 0.0
        warped = False

        def threshold(level):
            if variance == 0:
                return 0.0
            if level + noise >= 255:
                return float("inf")
            return variance**0.5 * max(0.0, NormalDist().inv_cdf((level + noise) / 255))

        for step in self.steps:
            if isinstance(step, Spatial):
                if not warped:
                    margin += threshold(128)
                    variance, noise = 0.0, 0.0
                    # one source pixel for anti-aliased edges of the clean page
                    margin = (margin + 1) * max(self.geometry.scale_xy) * 1.05 + 1
                    warped = True
                continue
            match step:
                case GaussianBlur(sigma):
                    variance += sigma**2
                case MotionBlur(strength):
                    variance += strength
                case FieldNoise(sigma, _):
                    noise += 3 * sigma
                case Noise(sigma):
                    noise += 4 * sigma
                case Threshold(level):
                    margin += threshold(level)
                    variance, noise = 0.0, 0.0
                case Spread(radius, _) if radius > 0:
                    margin += radius
        return float(margin + threshold(128))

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
    "blur": (0.04, 0.08),  # Gaussian sigma before the print threshold
    "noise": (10.0, 20.0),  # FieldNoise sigma, grey levels
    "noise_scale": (0.06, 0.15),  # FieldNoise correlation length
    # print threshold, capped at 230 - 3 noise: no white pixel far from ink flips, and a pixel
    # turns black only if blur brings it 25 grey levels below white, which bounds the margin
    "level": (160, 210),
    "spread": (0.02, 0.07),  # ink-spread radius
    "spread_keep": (0.4, 1.0),
    "holes": (0.0, 40.0),
    "hole_radius": (0.02, 0.06),
    "specks": (0.0, 2.0),
    "speck_radius": (0.02, 0.07),
    "fan": (0.05, 0.5),  # degrees, random sign
    "bend": (0.02, 0.10),  # standard deviation of each bow/S coefficient
    "bend_modes": 4,
    "skew": (-0.15, 0.15),  # degrees
    "aspect": (0.99, 1.01),
    # grey version: contrast about mid-grey after the reduction, which keeps every pixel on
    # its side of 128 (the ink stays put) and gives the share of pure black of the scans
    "contrast": (1.1, 1.4),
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
    bends = rng.normal(0, u(*r["bend"]) * target, 2 * r["bend_modes"])
    steps = [
        # print: ink on paper, in the clean page's pixels
        GaussianBlur(u(*r["blur"]) * staff_space),
        FieldNoise(noise, u(*r["noise_scale"]) * staff_space),
        Threshold(int(level)),
        Spread(u(*r["spread"]) * staff_space, u(*r["spread_keep"])),
        Blots(u(*r["holes"]) * per_mpx, u(*r["hole_radius"]) * staff_space, 255),
        Blots(u(*r["specks"]) * per_mpx, u(*r["speck_radius"]) * staff_space, 0),
        # scan: one geometric map
        Scale(target, aspect),
        Warp(rng.choice((-1, 1)) * u(*r["fan"]), tuple(bends)),
        Rotate(u(*r["skew"])),
        Translate(*u(-0.15, 0.15, 2) * target),
        Crop(*(int(u(0, 0.004) * n) for n in (width, height, width, height))),
    ]
    if preset == "engraved_full":
        steps.append(Threshold(128))  # the bilevel scan
    else:
        steps.append(Exposure(u(*r["contrast"])))
    return Recipe(size, staff_space, tuple(steps))


def sample_recipe(preset, size, staff_space, rng, *, bleed_through=False):
    """Sample concrete parameters. Set bleed_through when a reverse-side page is available.

    Presets: scan_low, scan_full (generic scans, ranges not fitted to real pages) and
    engraved_full, engraved_low (fitted to the black-and-white validation scans: bilevel at
    29-34 px per staff space, and that page reduced to grey at about 7 px per space). The
    engraved presets ignore bleed_through.
    """
    rng = np.random.default_rng(rng)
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
