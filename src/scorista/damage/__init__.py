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

from .geometry import (
    Bend,
    Crop,
    Geometry,
    Perspective,
    Rotate,
    Scale,
    Spatial,
    Translate,
    compile_geometry,
)
from .pixels import (
    JPEG,
    BleedThrough,
    Exposure,
    GaussianBlur,
    MotionBlur,
    Noise,
    Paper,
    Photometric,
    Speckle,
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


def sample_recipe(preset, size, staff_space, rng, *, bleed_through=False):
    """Sample concrete parameters. Set bleed_through when a reverse-side page is available."""
    rng = np.random.default_rng(rng)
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
