"""Printed versions of the layout training pages, and the version mix the loader draws from.

The print steps of the engraved presets (ink spread, thinning, joint fill, edge bumps, the
ragged print threshold) need about 30 px per staff space; layout pages are stored at 12 or
less. So the print is made offline (owner's decision, 2026-12-05): each page is rendered again
at `PRINT_STAFF_SPACE`, printed `K` times with the print part (`scanaug.split`) of
`PRINT_PRESET`, and each print is reduced to the stored page's size by area averaging, as a
scanner or a resize does (grey output). The print part is bilevel, so the bilevel scan's
threshold acts before the reduction, as the real scans are reduced from bilevel pages
(`layout.real.load`). The two inked presets draw their print part identically (same draws per
seed), so the stored prints serve both. Labels do not move under print steps: a version has
the clean page's labels, less those whose ink vanished in that print (`vanished`).

At training time the loader draws a version per sample from `MIX` and the geometry (scale,
warp, rotation, translation, crop; for `scan_low` its whole recipe) fresh for every sample,
through `scanaug.ScanDamage` (one remap, boxes moved by the same map).

Files, next to images/<split>/<name>.png: versions/<split>/<name>/<k>.png (grey, the stored
page's size) and versions/<split>/<name>.json (seed, print recipe, vanished labels per print).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import cv2
import numpy as np

from scorista import scanaug
from scorista.damage import apply_fast, sample_recipe

PRINT_STAFF_SPACE = 30.0  # px; the staff space pages are printed at
PRINT_PRESET = "engraved_inked_full"  # its print part (the same as engraved_inked_low's)
K = 4  # prints per training page
VANISHED = 0.25  # a label's ink vanished when its print keeps less than this share of it
MIN_INK = 3  # px; labels with less ink on the clean print are never flagged
INK_LEVEL = 128  # grey level below which a pixel is ink, at print resolution

# The version mix: share of training samples per version. "clean" and "scan_low" use the clean
# page; the inked versions one of the stored prints.
MIX = {"clean": 0.20, "engraved_inked_full": 0.50, "engraved_inked_low": 0.20, "scan_low": 0.10}
PRINTED = ("engraved_inked_full", "engraved_inked_low")
GEOMETRY = {  # version: the preset whose scan part the loader draws
    "clean": "engraved_inked_full",
    "engraved_inked_full": "engraved_inked_full",
    "engraved_inked_low": "engraved_inked_low",
    "scan_low": "scan_low",
}


def render_print(svg: str, zoom: float, staff_space: float) -> tuple[np.ndarray, float]:
    """The page drawn at PRINT_STAFF_SPACE (grey uint8) from the SVG it was rendered from at
    `zoom` with `staff_space` px per space, and the factor from those pixels to these."""
    from scorista.generator import render

    f = PRINT_STAFF_SPACE / staff_space
    return np.asarray(render.rasterise(svg, zoom * f).convert("L")), f


def ink_px(gray: np.ndarray, boxes) -> np.ndarray:
    """Ink pixels (darker than INK_LEVEL) in each box (x0, y0, x1, y1) grown by one pixel."""
    h, w = gray.shape
    total = cv2.integral((gray < INK_LEVEL).astype(np.uint8))
    b = np.asarray(boxes, float).reshape(-1, 4)
    x0 = np.clip(np.floor(b[:, 0]).astype(int) - 1, 0, w)
    y0 = np.clip(np.floor(b[:, 1]).astype(int) - 1, 0, h)
    x1 = np.clip(np.ceil(b[:, 2]).astype(int) + 1, 0, w)
    y1 = np.clip(np.ceil(b[:, 3]).astype(int) + 1, 0, h)
    return total[y1, x1] - total[y0, x1] - total[y1, x0] + total[y0, x0]


def vanished(clean_ink: np.ndarray, printed_ink: np.ndarray) -> np.ndarray:
    return (clean_ink >= MIN_INK) & (printed_ink < VANISHED * clean_ink)


def print_page(hi: np.ndarray, boxes_hi, size: tuple[int, int], seed) -> dict:
    """One print of a page drawn at PRINT_STAFF_SPACE: {image (reduced to `size`, W x H, by
    area averaging), recipe (the print part of PRINT_PRESET drawn from `seed`), vanished (per
    box, at print resolution)}."""
    rng = np.random.default_rng(seed)
    full = sample_recipe(PRINT_PRESET, hi.shape[::-1], PRINT_STAFF_SPACE, rng)
    recipe, _ = scanaug.split(full)
    printed = np.asarray(apply_fast(hi, recipe, rng))
    return {
        "image": cv2.resize(printed, size, interpolation=cv2.INTER_AREA),
        "recipe": recipe,
        "vanished": vanished(ink_px(hi, boxes_hi), ink_px(printed, boxes_hi)),
    }


def version_dir(image: Path) -> Path:
    """images/<split>/<name>.png -> versions/<split>/<name>."""
    parts = list(Path(image).parts)
    i = len(parts) - 1 - parts[::-1].index("images")
    parts[i] = "versions"
    return Path(*parts).with_suffix("")


def vanished_mask(cls, xywhn, rows: list[str]) -> np.ndarray:
    """Labels (class ids and normalised boxes as the loader holds them) that are one of the
    label-file lines `rows`."""
    cls = np.asarray(cls, float).reshape(-1)
    out = np.zeros(len(cls), bool)
    if rows:
        gone = np.array([[float(v) for v in r.split()] for r in rows])
        here = np.column_stack([cls, np.asarray(xywhn, float).reshape(-1, 4)])
        out = (np.abs(here[:, None, :] - gone[None]).max(-1) < 1e-5).any(1)
    return out


@dataclass(frozen=True)
class VersionMix:
    """The loader's damage: per sample a version drawn from `mix`, then a fresh recipe of its
    geometry preset (`GEOMETRY`) at a staff space uniform in `staff_space`."""

    staff_space: tuple[float, float] = (7.0, 12.0)
    seed: int = 0
    mix: tuple = tuple(MIX.items())

    def damage(self, version: str) -> scanaug.ScanDamage:
        preset = GEOMETRY[version]
        # The engraved presets end in the bilevel scan's threshold; here it acted at print
        # resolution, before the reduction, so it never runs at the stored resolution.
        binarise = PRINT_STAFF_SPACE if preset in PRINTED else scanaug.ScanDamage.binarise_min
        return scanaug.ScanDamage(self.staff_space, 0.0, preset, self.seed, binarise)

    def choose(self, rng) -> str:
        names, shares = zip(*self.mix, strict=True)
        return names[int(rng.choice(len(names), p=np.asarray(shares) / sum(shares)))]

    def sample(self, raw, image, cls, xywhn, staff_space: float, rng, version=None):
        """(damaged page, boxes, boxes kept, recipe, version) of a stored page (`raw`, its
        path `image`): a version from the mix (or `version`), its pixels (a print drawn
        uniformly from the stored ones, without the labels whose ink vanished in it), and
        `scanaug.damage_page` with the version's geometry."""
        version = version or self.choose(rng)
        pixels, gone = raw, np.zeros(len(cls), bool)
        if version in PRINTED:
            folder = version_dir(image)
            prints = json.loads(folder.with_suffix(".json").read_text())["prints"]
            k = int(rng.integers(len(prints)))
            pixels = cv2.imread(str(folder / f"{k}.png"), cv2.IMREAD_GRAYSCALE)
            if pixels.shape != raw.shape:
                raise ValueError(f"{folder}/{k}.png is not the size of the stored page")
            gone = vanished_mask(cls, xywhn, prints[k]["vanished"])
        boxes = scanaug.xyxy(xywhn, raw.shape)
        out, mapped, keep, recipe = scanaug.damage_page(
            self.damage(version), pixels, boxes, staff_space, rng
        )
        return out, mapped, keep & ~gone, recipe, version

    def describe(self) -> dict:
        return {
            **asdict(self),
            "staff_space": list(self.staff_space),
            "mix": dict(self.mix),
            "geometry": GEOMETRY,
            "print": {"preset": PRINT_PRESET, "staff_space": PRINT_STAFF_SPACE, "prints": K},
            "version": self.version(),
        }

    def version(self) -> dict:
        """What the baked validation views share with training: the code (damage library,
        loader, this module), the mix, the staff-space range and the print settings."""
        ranges = {
            "mix": dict(self.mix),
            "staff_space": list(self.staff_space),
            "print": [PRINT_PRESET, PRINT_STAFF_SPACE, K, VANISHED, MIN_INK, INK_LEVEL],
        }
        code = hashlib.sha256(scanaug.code_hash().encode() + Path(__file__).read_bytes())
        return {
            "code_sha256": code.hexdigest(),
            "ranges_sha256": hashlib.sha256(json.dumps(ranges).encode()).hexdigest(),
        }


MIX_DAMAGE = VersionMix()
