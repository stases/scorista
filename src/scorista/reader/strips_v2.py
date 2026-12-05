"""Reader input version 2: staff strips cut on the fly from rendered pages, with scan damage drawn
fresh for every sample (TODO.md, "Reader input, version 2"; docs/decisions.md, 2026-12-04).

A sample is one piece of one staff's strip on one rendered page: the cutter's strip
(`scorista.cells`, the first reader's geometry: 20 px per staff space, 8 staff spaces above and
below, 400 px high, pieces of at most 1280 px overlapping by 160 px). Per sample, from a seed:

1. a damage preset is drawn from the mix (`MIX`: "clean" or a `scorista.damage` preset), and a
   recipe for the whole page at its native resolution (`sample_recipe`);
2. the page's layout and the marks near the staff are moved through the recipe's map
   (`cells.map_stage_data`); the cutter fits the strip on the moved staff (`cells.iter_cuts`);
3. only the page region under that strip is damaged (`damage.apply_fast` with a region: a region
   equals the same window of the whole damaged page) and cut with the strip's affine map
   (bilinear, with a Gaussian band limit when the strip is smaller than the page);
4. the labels are the cutter's (`cells.labels.annotations`): tight boxes of the moved marks.

Targets are the marks the strip's staff owns and shows at least `min_visible` of. Ignore
regions (no reward, no penalty) are marks of other staves inside the strip, own marks shown
less than `min_visible`, marks cut by the damaged page's edge, marks whose ink the damage took
(less than `INK_KEPT_MIN` of their dark pixels kept against the same geometry without the pixel
steps), and marks of a class the class list lacks. Layout objects (barlines, brackets, text) are
no reader class and stay background. Every sample counts what it ignored (`Strip.counts`).

Classes: `CLASSES` (classes_v2.json, with their counts), every glyph-1 class found on the training
pages of m1-quartets-v1; noteheads carry their staff position as in the first reader
(`notehead.black_p+03`, positions -12..+12, `_below` and `_above` beyond; only the positions
that occur; `deepscores_strips.kind_of` decodes them).
"""

from __future__ import annotations

import csv
import functools
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from scorista import formats, scanaug
from scorista.cells import CutParams, iter_cuts, map_stage_data
from scorista.cells.labels import annotations
from scorista.damage import Recipe, apply_fast, sample_recipe
from scorista.damage.geometry import Scale, Spatial
from scorista.damage.pixels import Exposure, Threshold
from scorista.formats import geometry as geo
from scorista.reader.deepscores_strips import CLAMP, MAX_WIDTH, OVERLAP
from scorista.reader.predict import INPUT_HEIGHT, INPUT_WIDTH, pad_window

ROOT = Path(__file__).resolve().parents[3]
SPLIT_FILE = ROOT / "splits" / "quartets.tsv"
SPLITS = {"train": "render_train", "val": "render_validation"}

PARAMS = CutParams(kinds=("strip",), max_width=MAX_WIDTH, overlap=OVERLAP)
MIX = {"clean": 0.20, "engraved_inked_full": 0.50, "engraved_inked_low": 0.20, "scan_low": 0.10}
INK_KEPT_MIN = 0.3  # a target keeping less of its dark pixels than this becomes an ignore region
NEAR_MARGIN = 2  # staff spaces around a cut within which marks are moved exactly
GROUP = 4  # consecutive samples of an epoch from one page (epoch_order)
NO_LAYOUT = {"systems": [], "cells": [], "text_blocks": []}
EDGE_TOLERANCE = 0.5  # px; a mark reaching further beyond the damaged page is cut by its edge
COUNTS = (
    "targets",
    "ignored_other_staff",
    "ignored_partial",
    "ignored_page_edge",
    "ignored_ink",
    "ignored_unknown_class",
)

CLASS_FILE = Path(__file__).with_name("classes_v2.json")


def notehead_class(cls: str, position: int) -> str:
    """The training class of a notehead at a staff position, clamped as in the first reader."""
    if position < -CLAMP:
        return f"{cls}_below"
    if position > CLAMP:
        return f"{cls}_above"
    return f"{cls}_p{position:+03d}"


def training_class(cls: str, position: int | None) -> str:
    """The training class of a mark: its glyph-1 class, with the position for a notehead."""
    return notehead_class(cls, position) if cls.startswith("notehead.") else cls


def load_classes(path: Path = CLASS_FILE) -> tuple[str, ...]:
    return tuple(c["name"] for c in json.loads(path.read_text())["classes"])


CLASSES = load_classes()


# ---------------------------------------------------------------------------------------------
# Rendered sets: which pages, which strips


def read_splits(path: Path = SPLIT_FILE) -> dict[str, str]:
    with open(path, newline="") as f:
        return {r["score_id"]: r["split"] for r in csv.DictReader(f, delimiter="\t")}


def set_pages(set_folder: Path, split: str) -> list[Path]:
    """Page folders of the finished variants of a rendered set whose score is in `split`
    ("train" or "val") by splits/quartets.tsv, sorted. Nothing else is listed or opened."""
    wanted = SPLITS[split]
    table = read_splits()
    pages = []
    for line in (Path(set_folder) / "manifest.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row.get("done") is not True or table.get(row["score"]) != wanted:
            continue
        variant = Path(set_folder) / row["score"] / row["variant"] / "pages"
        pages += sorted(p for p in variant.iterdir() if p.is_dir())
    return pages


@dataclass(frozen=True)
class StripRef:
    """Piece `piece` of the strip of staff `staff` on the page in `page`."""

    page: str
    staff: str
    piece: int


def page_strips(folder: Path, split: str) -> list[StripRef]:
    """The strips of a clean page, after checking that page.json is a render of `split`."""
    page = formats.load(Path(folder) / "page.json")
    if page["source"] != "render" or page["split"] != SPLITS[split]:
        raise ValueError(f"{folder}: a {page['source']} page of split {page['split']}")
    layout = formats.load(Path(folder) / "layout.json")
    staves = [s["id"] for system in layout["systems"] for s in system["staves"]]
    return [
        StripRef(str(folder), s, k)
        for s in staves
        for k in range(sum(1 for _ in iter_cuts(staff_layout(layout, s), None, PARAMS)))
    ]


def epoch_order(pages: list[list[list[int]]], weights, seed: int, epoch: int) -> list[int]:
    """The samples of one epoch, as indices into the concatenated strips of all sets.

    `pages[k]` lists set k's pages, each as the indices of its strips. Set k gets the share
    `weights[k]` of the epoch (as many samples as all sets have strips together), its strips
    drawn without replacement as long as they last (every strip once per pass). Strips come in
    runs of GROUP from one page, so that a loader worker decodes a page once per run; runs are
    shuffled across pages and sets. Depends only on (seed, epoch).
    """
    rng = np.random.default_rng([seed, epoch])
    total = sum(len(p) for set_pages_ in pages for p in set_pages_)
    w = np.asarray(weights, float) / np.sum(weights)
    runs = []
    for k, set_pages_ in enumerate(pages):
        want, taken = round(total * w[k]), 0
        while taken < want:
            this = []
            for strips in set_pages_:
                strips = [strips[i] for i in rng.permutation(len(strips))]
                this += [strips[i : i + GROUP] for i in range(0, len(strips), GROUP)]
            for i in rng.permutation(len(this)):
                run = this[i][: want - taken]
                if not run:
                    break
                runs.append(run)
                taken += len(run)
    return [i for k in rng.permutation(len(runs)) for i in runs[k]]


def widen_texture_cache() -> None:
    """Keep every FieldNoise texture of `scorista.damage.pixels` (lru_cache of 32 there).

    The engraved presets draw Spread patch scales of 0.4-1 staff spaces, about 55 distinct
    textures at 15-19 px per space; with 32 slots a loader rebuilds one 2048 x 2048 texture
    every few samples (40-110 ms each). Kept, they cost about 4 MB each per worker. Outputs are
    unchanged (the cache only memoises)."""
    from scorista.damage import pixels

    wrapped = getattr(pixels._texture, "__wrapped__", pixels._texture)
    if pixels._texture.cache_info().maxsize is not None:
        pixels._texture = functools.lru_cache(maxsize=None)(wrapped)


# ---------------------------------------------------------------------------------------------
# One sample


@dataclass
class Page:
    """A clean rendered page: grey pixels, layout and symbols (stage files, page coordinates)."""

    folder: str
    gray: np.ndarray
    layout: dict
    symbols: dict
    staff_space: float = field(init=False)
    outlines: np.ndarray = field(init=False)  # N x 8 x 2: box corners and edge midpoints

    def __post_init__(self):
        spaces = [s["staff_space"] for y in self.layout["systems"] for s in y["staves"]]
        self.staff_space = float(np.median(spaces))
        boxes = np.array([m["box"] for m in self.symbols["marks"]], float).reshape(-1, 4)
        self.outlines = _outline_points(boxes)

    @classmethod
    def load(cls, folder) -> Page:
        folder = Path(folder)
        gray = cv2.imread(str(folder / "page.png"), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise OSError(f"cannot read {folder / 'page.png'}")
        return cls(
            str(folder),
            gray,
            formats.load(folder / "layout.json"),
            formats.load(folder / "symbols.json"),
        )


@dataclass
class Strip:
    """A reader input: `image` (INPUT_HEIGHT x INPUT_WIDTH, the strip in the middle, grey
    PAD_VALUE around it, as `predict.pad_window`), `targets` [(class, xyxy)] and `ignore`
    [xyxy] in its pixels, `counts` (COUNTS), and `record` (what was drawn)."""

    image: np.ndarray
    targets: list[tuple[str, list[float]]]
    ignore: list[list[float]]
    counts: dict[str, int]
    record: dict


def draw_preset(rng, mix: dict[str, float] = MIX) -> str:
    names = list(mix)
    p = np.array([mix[n] for n in names], float)
    return names[int(np.searchsorted(np.cumsum(p / p.sum()), rng.random(), side="right"))]


def staff_layout(layout: dict, staff_id: str) -> dict:
    """The layout reduced to one staff and its cells: all the cutter needs for its strip."""
    for system in layout["systems"]:
        for staff in system["staves"]:
            if staff["id"] == staff_id:
                one = {**system, "staves": [staff], "barlines": [], "groups": []}
                cells = [c for c in layout["cells"] if c["staff"] == staff_id]
                return {**layout, "systems": [one], "cells": cells, "text_blocks": []}
    raise KeyError(f"no staff {staff_id} in the layout of {layout['page']}")


def _outline_points(boxes: np.ndarray) -> np.ndarray:
    """Corners and edge midpoints of N boxes (x0 y0 x1 y1): N x 8 x 2."""
    x0, y0, x1, y1 = boxes.T
    xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
    xs = np.stack([x0, xm, x1, x1, x1, xm, x0, x0], 1)
    ys = np.stack([y0, y0, y0, ym, y1, y1, y1, ym], 1)
    return np.stack([xs, ys], 2)


def _render_region(page: Page, recipe: Recipe | None, region, rng) -> np.ndarray:
    """Pixels [y0, y1) x [x0, x1) of the damaged page (the clean page without a recipe).
    Steps after the geometry that the fast path lacks (those of scan_low) run on the region
    with `scanaug.photometric`."""
    x0, y0, x1, y1 = region
    if x1 <= x0 or y1 <= y0:  # the cut lies beyond the damaged page
        return np.full((1, 1), 255, np.uint8)
    if recipe is None:
        return page.gray[y0:y1, x0:x1]
    end = max(i for i, s in enumerate(recipe.steps) if isinstance(s, Spatial)) + 1
    tail = recipe.steps[end:]
    if all(isinstance(s, Threshold | Exposure) for s in tail):
        return np.asarray(apply_fast(page.gray, recipe, rng, region))
    head = Recipe(recipe.size, recipe.staff_space, recipe.steps[:end])
    out = np.asarray(apply_fast(page.gray, head, rng, region))
    for step in tail:
        out = scanaug.photometric(out, step, rng)
    return out


def _cut(region_pixels: np.ndarray, origin, cut: dict) -> np.ndarray:
    """The cut image from a region of the page whose pixel [0, 0] is page pixel `origin`:
    `to_page` with bilinear sampling (page pixels are continuous, pixel c covers [c, c + 1)),
    white beyond the region, after a Gaussian band limit when the cut is smaller."""
    (a, b, c), (d, e, f) = cut["to_page"]
    sigma = [0.5 * math.sqrt(max(0.0, s * s - 1)) for s in (math.hypot(a, d), math.hypot(b, e))]
    src = region_pixels
    if max(sigma) > 0.05:
        src = cv2.GaussianBlur(src, (0, 0), sigmaX=max(sigma[0], 1e-3), sigmaY=max(sigma[1], 1e-3))
    m = np.array(
        [
            [a, b, 0.5 * (a + b) + c - 0.5 - origin[0]],
            [d, e, 0.5 * (d + e) + f - 0.5 - origin[1]],
        ]
    )
    return cv2.warpAffine(
        src,
        m,
        (cut["width"], cut["height"]),
        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=255,
    )


def _footprint(cut: dict, pad: float) -> tuple[float, float, float, float]:
    """The box of a cut's outline on the page, grown by `pad` px."""
    w, h = cut["width"], cut["height"]
    corners = [geo.apply(cut["to_page"], p) for p in ((0, 0), (w, 0), (w, h), (0, h))]
    xs, ys = zip(*corners, strict=True)
    return min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad


def _region(cut: dict, canvas) -> tuple[int, int, int, int]:
    """The canvas pixels a cut reads, with a margin for interpolation and the band limit."""
    pad = 3 + 2 * max(math.hypot(*row[:2]) for row in cut["to_page"])
    x0, y0, x1, y1 = _footprint(cut, pad)
    return (
        max(0, math.floor(x0)),
        max(0, math.floor(y0)),
        min(canvas[0], math.ceil(x1)),
        min(canvas[1], math.ceil(y1)),
    )


def ignore_reason(page_box, canvas, ink: float, name: str, classes) -> str | None:
    """Why an owned, visible mark is an ignore region rather than a target (None: a target):
    its moved box reaches beyond the damaged page (`page_box` in canvas pixels), it kept less
    than INK_KEPT_MIN of its dark pixels (NaN: too little reference ink to judge, kept), or
    its class is not in `classes`."""
    x0, y0, x1, y1 = page_box
    tol = EDGE_TOLERANCE
    if x0 < -tol or y0 < -tol or x1 > canvas[0] + tol or y1 > canvas[1] + tol:
        return "ignored_page_edge"
    if ink < INK_KEPT_MIN:
        return "ignored_ink"
    if name not in classes:
        return "ignored_unknown_class"
    return None


def make_strip(
    page: Page, ref: StripRef, preset: str, rng, classes: dict[str, int] | None = None
) -> Strip:
    """One sample (see the module docstring); `rng` draws the recipe and the pixel noise.
    `classes` maps training class names to ids (default: CLASSES)."""
    classes = classes if classes is not None else {n: i for i, n in enumerate(CLASSES)}
    rng = np.random.default_rng(rng)
    size = page.gray.shape[::-1]
    recipe = None
    if preset != "clean":
        recipe = sample_recipe(preset, size, page.staff_space, rng)
    move = recipe.geometry.map_points if recipe is not None else (lambda p: np.asarray(p, float))
    canvas = recipe.geometry.size if recipe is not None else size

    one = staff_layout(page.layout, ref.staff)
    moved = one if recipe is None else map_stage_data(one, {"marks": []}, move)[0]
    pieces = list(iter_cuts(moved, None, PARAMS))
    cut = pieces[min(ref.piece, len(pieces) - 1)]
    # The marks near the cut, by their box outlines moved roughly (8 points each, one call);
    # then those marks moved exactly by the cutter's mapping.
    near = _footprint(cut, page.staff_space * NEAR_MARGIN)
    rough = move(page.outlines.reshape(-1, 2)).reshape(page.outlines.shape)
    lo, hi = rough.min(1), rough.max(1)
    hit = (
        (hi[:, 0] >= near[0])
        & (lo[:, 0] <= near[2])
        & (hi[:, 1] >= near[1])
        & (lo[:, 1] <= near[3])
    )
    marks = [page.symbols["marks"][i] for i in np.flatnonzero(hit)]
    _, symbols = map_stage_data(NO_LAYOUT, {"marks": marks}, move)

    region = _region(cut, canvas)
    pixels = _render_region(page, recipe, region, rng)
    image = _cut(pixels, region[:2], cut)
    reference = None
    if recipe is not None:
        geometry = scanaug.geometry_only(recipe)
        reference = _cut(np.asarray(apply_fast(page.gray, geometry, 0, region)), region[:2], cut)

    # Marks only: layout objects (barlines, brackets, text) are no reader class: background.
    labels = annotations(symbols["marks"], cut, PARAMS.min_visible)
    marks = {m["id"]: m for m in symbols["marks"]}
    counts = dict.fromkeys(COUNTS, 0)
    ignore = []
    for row in labels["ignore"]:
        mark = marks[row["id"]]
        counts["ignored_partial" if mark["staff"] == ref.staff else "ignored_other_staff"] += 1
        ignore.append(row["box"])

    targets = []
    kept = (
        scanaug.ink_kept(image, reference, [t["box"] for t in labels["targets"]])
        if reference is not None and labels["targets"]
        else np.full(len(labels["targets"]), np.nan)
    )
    for t, ink in zip(labels["targets"], kept, strict=True):
        name = training_class(t["cls"], t["position"])
        reason = ignore_reason(marks[t["id"]]["box"], canvas, ink, name, classes)
        counts[reason or "targets"] += 1
        if reason is None:
            targets.append((name, t["box"]))
        else:
            ignore.append(t["box"])

    padded, left, top_pad = pad_window(image)
    shift = np.array([left, top_pad, left, top_pad], float)
    targets = [(n, (np.asarray(b) + shift).tolist()) for n, b in targets]
    ignore = [(np.asarray(b) + shift).tolist() for b in ignore]
    scale = [s.target_staff_space for s in recipe.steps if isinstance(s, Scale)] if recipe else []
    record = {
        "page": page.folder,
        "staff": ref.staff,
        "piece": ref.piece,
        "preset": preset,
        "staff_space": scale[0] if scale else page.staff_space,
        "clean": recipe is None,
        "width": cut["width"],
    }
    return Strip(padded, targets, ignore, counts, record)


assert (INPUT_HEIGHT, INPUT_WIDTH) == (416, 1280)
