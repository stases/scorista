"""Printed versions of the layout training pages, and the version mix the loader draws from.

The print steps of the engraved presets (ink spread, thinning, joint fill, edge bumps, the
ragged print threshold) need about 30 px per staff space; layout pages are stored at 12 or
less. So the print is made offline (owner's decision, 2026-12-05): each page is rendered again
at `PRINT_STAFF_SPACE` (the page setting `px_per_space`), printed `K` times with the print part
(`scanaug.split`) of `PRINT_PRESET`, and each print is reduced to the stored page by area
averaging (grey output), with the same scale as the stored page's labels (`reduce`).

Layout-specific choices (docs/layout/versions.md): the two inked presets draw their print part
identically (same draws per seed), so the stored prints serve both; the print's random steps,
holes and specks included, run once per stored print, not per sample; the print is bilevel, so
the bilevel scan's threshold acts before the reduction and the final threshold after the warp
is omitted (the model sees grey pages, as the real scans reduced by area averaging).

Labels do not move under print steps. A text label whose ink is fully erased in a print is
dropped for that print; structural labels (system, staff, bar, barline, bracket, brace) are
kept whatever ink is left, and those with less than `LOW_INK` of their ink are logged.

At training time the loader draws a version per sample from `MIX` and the geometry (scale,
warp, rotation, translation, crop; for `scan_low` its whole recipe) fresh for every sample,
through `scanaug.ScanDamage` (one remap, boxes moved by the same map).

Files, next to images/<split>/<name>.png: versions/<split>/<name>/<k>.png (grey, the stored
page's size) and versions/<split>/<name>.json (`record_path`: seed, print recipe, dropped and
low-ink labels per print).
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
from scorista.layout.labels import CLASS_ID, CLASSES

PRINT_STAFF_SPACE = 30.0  # px; the staff space pages are printed at
PRINT_PRESET = "engraved_inked_full"  # its print part (the same as engraved_inked_low's)
K = 4  # prints per training page
LOW_INK = 0.25  # a structural label with less than this share of its ink left is logged
MIN_INK = 3  # px; labels with less ink on the clean drawing are never flagged
INK_LEVEL = 128  # grey level below which a pixel is ink, at print resolution
# A print whose staff lines are thicker than the thickest real page's is redrawn with the next
# seed, at most REDRAWS times (then the lightest draw is kept): real validation pages have staff
# lines of 0.17-0.33 staff spaces per page (docs/scan-look.md; median 0.26, thickest tenth 0.31
# in the inspection of 2026-12-05).
MAX_LINE = 0.33  # staff spaces
REDRAWS = 4
PLAIN = 0.35  # staff spaces; a longer clean run through a line centre crosses a symbol
STRUCTURE = {"system", "staff", "bar", "barline", "bracket", "brace"}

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


def render_print(svg: str, tk, page_no: int, settings: dict, zoom: float):
    """The page (its cleaned SVG `svg`, drawn at `zoom`) rasterised at PRINT_STAFF_SPACE px
    per staff space, with the zoom `pagesettings.draw` gives for that resolution (grey uint8),
    and the factor from the pixels at `zoom` to these."""
    from scorista.generator import pagesettings, render

    _, hi_zoom = pagesettings.draw(tk, page_no, {**settings, "px_per_space": PRINT_STAFF_SPACE})
    return np.asarray(render.rasterise(svg, hi_zoom).convert("L")), hi_zoom / zoom


def reduce(printed: np.ndarray, scale: float, size: tuple[int, int]) -> np.ndarray:
    """A print reduced by area averaging with exactly `scale` on both axes (a point x goes to
    x * scale, as the labels do), on a white page of `size` (W x H): the reduced raster is cut
    or padded at the right and bottom, never stretched to the size."""
    small = cv2.resize(printed, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    out = np.full(size[::-1], 255, np.uint8)
    h, w = min(small.shape[0], size[1]), min(small.shape[1], size[0])
    out[:h, :w] = small[:h, :w]
    return out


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


def ink_flags(cls, clean_ink, printed_ink) -> tuple[np.ndarray, np.ndarray]:
    """(dropped, low): text labels whose ink the print erased completely, and structural
    labels left with less than LOW_INK of their ink (kept, only logged)."""
    names = [CLASSES[int(c)] for c in np.asarray(cls).reshape(-1)]
    inked = np.asarray(clean_ink) >= MIN_INK
    printed_ink = np.asarray(printed_ink)
    text = np.array([n.startswith("text_") for n in names], bool)
    structure = np.array([n in STRUCTURE for n in names], bool)
    dropped = text & inked & (printed_ink == 0)
    low = structure & inked & (printed_ink < LOW_INK * np.asarray(clean_ink))
    return dropped, low


def _run_through(dark: np.ndarray, row: int) -> np.ndarray:
    """Per column, the length of the vertical dark run through `row` (0 where it is light)."""
    pad = np.zeros((1, dark.shape[1]), bool)
    up = np.argmax(~np.vstack([dark[row::-1], pad]), axis=0)
    down = np.argmax(~np.vstack([dark[row:], pad]), axis=0)
    return np.where(dark[row], up + down - 1, 0)


def line_thickness(
    printed: np.ndarray,
    clean: np.ndarray,
    staff_boxes,
    step: int = 2,
    space: float = PRINT_STAFF_SPACE,
) -> float:
    """Staff-line thickness of a print at `space` px per staff space (PRINT_STAFF_SPACE unless
    given), in staff spaces: the median, over
    the five lines of every staff and every `step`th column where the clean page shows the bare
    line (its run through the line's centre at most PLAIN spaces long), of the print's dark run
    through that centre (merged lines and closed spaces count in full); NaN without any."""
    h, w = printed.shape
    r = int(space)
    runs = []
    for x0, y0, x1, y1 in np.asarray(staff_boxes, float).reshape(-1, 4):
        xa, xb = max(0, int(x0)), min(w, int(np.ceil(x1)))
        for i in range(5):
            y = int(round(y0 + i * (y1 - y0) / 4))
            ya, yb = max(0, y - r), min(h, y + r + 1)
            if not ya <= y < yb or xb <= xa:
                continue
            base = _run_through(clean[ya:yb, xa:xb:step] < INK_LEVEL, y - ya)
            plain = (base > 0) & (base <= PLAIN * space)
            runs.append(_run_through(printed[ya:yb, xa:xb:step] < INK_LEVEL, y - ya)[plain])
    runs = np.concatenate(runs) if runs else np.zeros(0)
    return float(np.median(runs)) / space if len(runs) else float("nan")


def print_page(hi: np.ndarray, boxes_hi, staff, scale: float, size: tuple[int, int], seed) -> dict:
    """One print of a page drawn at PRINT_STAFF_SPACE (`hi`, its boxes `boxes_hi`, `staff` the
    staff boxes among them): {image (reduced by `scale` onto a page of `size`), recipe (the
    print part of PRINT_PRESET), seed, redraws, line (staff-line thickness in spaces),
    clean_ink and printed_ink (per box, at print resolution)}. Drawn from `seed`, then from
    `seed` + [1], [2], ... while the staff lines are thicker than MAX_LINE, at most REDRAWS
    times; the lightest draw is kept."""
    best = None
    for redraw in range(REDRAWS + 1):
        draw_seed = list(seed) + ([redraw] if redraw else [])
        rng = np.random.default_rng(draw_seed)
        recipe, _ = scanaug.split(
            sample_recipe(PRINT_PRESET, hi.shape[::-1], PRINT_STAFF_SPACE, rng)
        )
        printed = np.asarray(apply_fast(hi, recipe, rng))
        line = line_thickness(printed, hi, staff)
        if best is None or line < best[2]:
            best = (printed, recipe, line, draw_seed)
        if not line > MAX_LINE:  # NaN (no staff) passes
            break
    printed, recipe, line, draw_seed = best
    return {
        "image": reduce(printed, scale, size),
        "recipe": recipe,
        "seed": draw_seed,
        "redraws": redraw,
        "line": line,
        "clean_ink": ink_px(hi, boxes_hi),
        "printed_ink": ink_px(printed, boxes_hi),
    }


def staff_boxes(cls, boxes) -> np.ndarray:
    """The boxes of class `staff`."""
    sel = np.asarray(cls).reshape(-1) == CLASS_ID["staff"]
    return np.asarray(boxes, float).reshape(-1, 4)[sel]


def version_dir(image: Path) -> Path:
    """images/<split>/<name>.png -> versions/<split>/<name>."""
    parts = list(Path(image).parts)
    i = len(parts) - 1 - parts[::-1].index("images")
    parts[i] = "versions"
    out = Path(*parts)
    return out.with_name(out.name.removesuffix(".png"))


def record_path(folder: Path) -> Path:
    """versions/<split>/<name> -> versions/<split>/<name>.json (names may hold dots)."""
    return folder.with_name(folder.name + ".json")


def label_rows_mask(cls, xywhn, rows: list[str]) -> np.ndarray:
    """Labels (class ids and normalised boxes as the loader holds them) that are one of the
    label-file lines `rows`."""
    cls = np.asarray(cls, float).reshape(-1)
    out = np.zeros(len(cls), bool)
    if rows:
        gone = np.array([[float(v) for v in r.split()] for r in rows])
        here = np.column_stack([cls, np.asarray(xywhn, float).reshape(-1, 4)])
        out = (np.abs(here[:, None, :] - gone[None]).max(-1) < 1e-5).any(1)
    return out


def read_print(image: Path, k: int | None, rng=None):
    """(print k of the page `image`, or one drawn with `rng`, its record entry), checked: the
    record lists K prints and the print is readable."""
    folder = version_dir(image)
    record = record_path(folder)
    if not record.exists():
        raise FileNotFoundError(f"no print record {record} for {image}")
    prints = json.loads(record.read_text())["prints"]
    if len(prints) != K:
        raise ValueError(f"{record} lists {len(prints)} prints, not {K}")
    k = int(rng.integers(K)) if k is None else k
    pixels = cv2.imread(str(folder / f"{k}.png"), cv2.IMREAD_GRAYSCALE)
    if pixels is None:
        raise FileNotFoundError(f"print {folder / f'{k}.png'} is missing or unreadable")
    return pixels, prints[k]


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
        """(damaged page, boxes, boxes kept, recipe, record) of a stored page (`raw`, its path
        `image`): a version from the mix (or `version`), its pixels (a print drawn uniformly
        from the stored ones, without the labels dropped for it), and `scanaug.damage_page`
        with the version's geometry. The record names the version and whether the geometry
        fell back to the scale alone."""
        version = version or self.choose(rng)
        pixels, gone = raw, np.zeros(len(cls), bool)
        if version in PRINTED:
            pixels, entry = read_print(image, None, rng)
            if pixels.shape != raw.shape:
                raise ValueError(f"a print of {image} is not the size of the stored page")
            gone = label_rows_mask(cls, xywhn, entry["dropped"])
        boxes = scanaug.xyxy(xywhn, raw.shape)
        out, mapped, keep, recipe, fallback = scanaug.damage_page(
            self.damage(version), pixels, boxes, staff_space, rng
        )
        return out, mapped, keep & ~gone, recipe, {"version": version, "fallback": fallback}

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
            "print": [
                PRINT_PRESET,
                PRINT_STAFF_SPACE,
                K,
                LOW_INK,
                MIN_INK,
                INK_LEVEL,
                MAX_LINE,
                PLAIN,
            ],
        }
        code = hashlib.sha256(scanaug.code_hash().encode() + Path(__file__).read_bytes())
        return {
            "code_sha256": code.hexdigest(),
            "ranges_sha256": hashlib.sha256(json.dumps(ranges).encode()).hexdigest(),
        }


MIX_DAMAGE = VersionMix()
