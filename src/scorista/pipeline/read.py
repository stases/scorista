"""Read one page with the two models into stage files, and read single staves again.

    files = read_page(image, models, page_id)   # {"page.json": ..., "layout.json": ...,
                                                #  "symbols.json": ...}

Page tilt is estimated from long five-line tracks. The layout model runs in the level frame at
about 9 px per staff space. A conflicting box height triggers a local pixel-pitch check before
a second scale pass. The fitted grid is mapped back before the original image is read. A page seen
at less than 8.5 px per staff space (a tall page of small staves, held to the model's 1920 px
long side) is read again in overlapping tiles at 9 px per staff space (`tiled_boxes`). The
layout is built from its boxes on the page's ink (`pipeline.layout`). Every staff is then
cut into a strip at 20 px per staff space along its fitted lines and the reader runs on the
strips in batches, its windows' duplicates at the seams merged (`scorista.reader.predict`);
a detection is kept by the staff nearest to it, and becomes a mark (`pipeline.marks`).
"""

from __future__ import annotations

import json
import math
import random
import statistics
from collections.abc import Callable
from pathlib import Path

import numpy as np
from PIL import Image

from scorista import __version__
from scorista.formats import geometry as geo
from scorista.formats.schema import PAGE, SYMBOLS, VERSION, family
from scorista.formats.validate import sort_marks
from scorista.layout import predict as lp
from scorista.layout.predict import NoStaffLines

from . import layout as grid
from . import straighten
from .layout import PIPELINE, STRUCTURE_SCORE, all_ids, build_layout, nms, producer
from .marks import marks_from_detections, relink
from .staves import ink_mask

SECOND_PASS = 0.15  # relative staff-space error of the first pass that calls for a second
TILE_BELOW = 8.5  # px per staff space: a page the layout model saw smaller is read in tiles
TILE_OVERLAP = 12.0  # staff spaces shared by neighbouring tiles (a staff and its margins)
FROM_WHOLE = ("system", "bracket", "brace")  # classes kept from the whole-page pass, and text
ROW_OVERLAP = 0.6  # two staff boxes whose heights overlap this much lie on one row
SIGNS_SPACES = 10.0  # a stretch of signs before a repeat inside a system is at most this long
MAX_TILES = 24  # more tiles than this are not read (a page of tiny staves); flagged instead
SPACE_RANGE = (0.5, 2.0)  # a second pass only at a staff space within this factor of the first
VOCABULARY = json.loads((Path(__file__).parents[1] / "reader" / "classes_v2.json").read_text())[
    "vocabulary"
]

Progress = Callable[[str, int, int], None]


class Models:
    """The layout model and the symbol reader on one device, loaded once."""

    def __init__(self, layout_weights, reader_weights, device: str | None = None):
        from scorista.layout.predict import LayoutModel
        from scorista.reader.predict import Reader

        self.layout = LayoutModel(layout_weights, device)
        self.reader = Reader(reader_weights, device)
        self.names = {"layout": Path(layout_weights).stem, "reader": Path(reader_weights).stem}

    def detect_layout(self, gray: Image.Image, space: float | None = None):
        """([{cls, box, score}] in page pixels, staff space used)."""
        return self.layout.detect(gray, space=space)

    def read(self, gray: Image.Image, staves: list) -> list[dict]:
        """Reader detections on the strips of `staves` (`reader.predict.Staff`): cls, box,
        score, staff (index into `staves`), position."""
        return self.reader.read_page(gray, staves)


def load_models(folder: str | Path, device: str | None = None, threads: int | None = None):
    """The models of a models folder: ONNX Runtime (`scorista.infer`) when it holds a
    manifest.json, else torch on `device` from its `layout.pt` and `reader.pt` (the cluster).
    `threads` is for ONNX Runtime only."""
    folder = Path(folder)
    if (folder / "manifest.json").exists():
        from scorista import infer

        return infer.load(folder, threads=threads)
    weights = [folder / "layout.pt", folder / "reader.pt"]
    if not all(w.is_file() for w in weights):
        raise FileNotFoundError(f"{folder} holds neither manifest.json nor layout.pt and reader.pt")
    return Models(*(w.resolve() for w in weights), device)


def detection_key(d: dict) -> tuple:
    return (d["cls"], *d["box"], d["score"], d.get("staff", -1))


def tiled_boxes(models, gray: Image.Image, space: float, whole: list[dict]) -> list[dict]:
    """The layout model's boxes of a page whose staves it saw at less than TILE_BELOW px per
    staff space in one pass (the long-side cap of `layout.predict` on a tall page of small
    staves, such as an orchestral score on A4: whole staves are then missed). The page is cut
    into tiles that the model sees at `layout.predict.STAFF_SPACE` px per staff space within
    its long-side cap, overlapping by TILE_OVERLAP staff spaces.

    Systems, brackets, braces and text, which a tile can cut or hold only in part, come from
    the whole-page pass `whole`; staves, bars and barlines from the tiles. A staff or bar box
    that touches an inner tile edge above or below is dropped (it lies whole in the
    neighbouring tile), as is a bar box cut at the left or right. The staff boxes of one staff
    are joined into one (`joined_staves`): pieces cut at a tile's left or right edge, the two
    overlapping pieces the model gives for a staff wider than any it was trained on (the
    staves of an orchestral A4 page at 9 px per staff space are 1,700 to 2,000 px wide), and
    the whole-page staff box of the same staff, which reaches its ends when only one tile saw
    it. A whole-page staff box that no tile matches is kept: no staff the whole page shows is
    lost between the passes. Barline boxes are kept whole or cut (they only propose candidates
    that the strokes confirm). Duplicates in the overlaps are removed by NMS."""
    k = lp.STAFF_SPACE / space
    size = math.floor(lp.MAX_SIDE / k)  # tile side in page pixels
    overlap = math.ceil(TILE_OVERLAP * space)
    w, h = gray.size
    out = [b for b in whole if b["cls"] in FROM_WHOLE or b["cls"].startswith("text_")]
    staves = []
    for y0 in tile_starts(h, size, overlap):
        for x0 in tile_starts(w, size, overlap):
            x1, y1 = min(w, x0 + size), min(h, y0 + size)
            tile, _ = models.detect_layout(gray.crop((x0, y0, x1, y1)), space=space)
            inner = (x0 > 0, y0 > 0, x1 < w, y1 < h)  # left, top, right, bottom are cuts
            for b in tile:
                if b["cls"] in FROM_WHOLE or b["cls"].startswith("text_"):
                    continue
                box = [b["box"][0] + x0, b["box"][1] + y0, b["box"][2] + x0, b["box"][3] + y0]
                near = (
                    inner[0] and box[0] <= x0 + 0.5 * space,
                    inner[1] and box[1] <= y0 + 0.5 * space,
                    inner[2] and box[2] >= x1 - 0.5 * space,
                    inner[3] and box[3] >= y1 - 0.5 * space,
                )
                d = {**b, "box": box}
                if b["cls"] != "barline" and (near[1] or near[3]):
                    continue
                if b["cls"] == "staff":
                    staves.append(d)
                elif b["cls"] == "barline" or not (near[0] or near[2]):
                    out.append(d)
    out += joined_staves(staves, [b for b in whole if b["cls"] == "staff"], overlap)
    kept = []
    for cls in dict.fromkeys(b["cls"] for b in out):
        kept += nms([b for b in out if b["cls"] == cls])
    return sorted(kept, key=lambda b: -b["score"])


def tile_starts(n: int, size: int, overlap: int) -> list[int]:
    """Tile starts along a side of n pixels: tiles of `size` that overlap by `overlap`."""
    if n <= size:
        return [0]
    count = math.ceil((n - overlap) / (size - overlap))
    step = (n - size) / (count - 1)
    return [round(i * step) for i in range(count)]


def _same_row(a: list, b: list) -> bool:
    """Two staff boxes on one row: their heights overlap by at least `ROW_OVERLAP` of the
    smaller one (a tile seam or a slant moves a piece by a few pixels)."""
    common = min(a[3], b[3]) - max(a[1], b[1])
    return common >= ROW_OVERLAP * min(a[3] - a[1], b[3] - b[1])


def joined_staves(pieces: list[dict], whole: list[dict], reach: float) -> list[dict]:
    """The tiles' staff boxes of one staff joined into one, with the lower score: boxes of at
    least STRUCTURE_SCORE on one row (`_same_row`) whose x ranges overlap or lie at most
    `reach` apart; then each joined box takes the x range of the whole-page staff boxes on its
    row as well, and a whole-page box on no row of the tiles is added. Boxes below
    STRUCTURE_SCORE are kept as they are."""
    out = [b for b in pieces if b["score"] < STRUCTURE_SCORE]
    joined: list[dict] = []
    strong = sorted((b for b in pieces if b["score"] >= STRUCTURE_SCORE), key=lambda b: b["box"][0])
    for b in strong:
        for o in joined:
            if _same_row(o["box"], b["box"]) and b["box"][0] <= o["box"][2] + reach:
                o["box"] = [min(u, v) for u, v in zip(o["box"][:2], b["box"][:2], strict=True)] + [
                    max(u, v) for u, v in zip(o["box"][2:], b["box"][2:], strict=True)
                ]
                o["score"] = min(o["score"], b["score"])
                break
        else:
            joined.append({**b, "box": list(b["box"])})
    for d in whole:
        rows = [o for o in joined if _same_row(o["box"], d["box"])]
        if d["score"] >= STRUCTURE_SCORE and not rows:
            joined.append({**d, "box": list(d["box"])})
        for o in rows:
            o["box"][0], o["box"][2] = min(o["box"][0], d["box"][0]), max(o["box"][2], d["box"][2])
    return out + joined


def has_music(layout: dict) -> bool:
    """Whether a page's layout has a staff."""
    return any(s["staves"] for s in layout["systems"])


def to_reader_staff(st: dict):
    from scorista.reader.predict import Staff

    xs = tuple(p[0] for p in st["lines"][0])
    return Staff(xs[0], xs[-1], xs, tuple(tuple(p[1] for p in line) for line in st["lines"]))


def read_staves(
    gray: Image.Image,
    ink: np.ndarray,
    layout: dict,
    staff_ids,
    models,
    used: set[str],
    rng: random.Random,
) -> list[dict]:
    """New marks of the staves `staff_ids` of `layout`, from the reader."""
    dets = detect_staves(gray, layout, staff_ids, models)
    staves = [st["id"] for s in layout["systems"] for st in s["staves"]]
    return marks_from_detections(dets, staves, layout, ink, used, rng)


def detect_staves(gray: Image.Image, layout: dict, staff_ids, models) -> list[dict]:
    """The reader's detections on the strips of the staves `staff_ids`, each kept by the staff
    nearest to it; `staff` indexes all staves of the layout."""
    from scorista.reader.predict import nearest_staff

    staves = [st for s in layout["systems"] for st in s["staves"]]
    rstaves = [to_reader_staff(st) for st in staves]
    chosen = [i for i, st in enumerate(staves) if st["id"] in set(staff_ids)]
    if not chosen:
        return []
    dets = []
    for d in sorted(models.read(gray, [rstaves[i] for i in chosen]), key=detection_key):
        i = chosen[d["staff"]]
        x0, y0, x1, y1 = d["box"]
        if nearest_staff(rstaves, (x0 + x1) / 2, (y0 + y1) / 2) == i:
            dets.append({**d, "staff": i})
    return dets


def doubt(system: dict, text: str) -> None:
    """Add a flag to a system of a predicted layout (docs/formats.md, System `flags`)."""
    flags = system.setdefault("flags", [])
    if text not in flags:
        flags.append(text)
    keys = ("id", "staves", "barlines", "groups", "by", "score", "flags", "left_line")
    ordered = {k: system[k] for k in keys if k in system}
    system.clear()
    system.update(ordered, by="rule", score=None)


def open_system_repeats(layout: dict, marks: list[dict]) -> list[dict]:
    """Apply the format's exception for a repeat sign printed after a stretch of clef, key or
    time signature (docs/formats.md, Cell): that stretch is no cell's and the repeat sign
    opens the next bar. At a system's start: the first barline after the start is a
    `repeat_start` and the stretch before it holds no notehead or rest on any staff. Inside a
    system (a double bar, a key change, a forward repeat): the stretch between a barline and a
    `repeat_start` holds no notehead or rest on any staff, a clef, key or time signature on
    some staff, and is at most `SIGNS_SPACES` staff spaces long; such a stretch without the
    signs stays a cell, and its system is flagged. Returns the marks relinked."""
    idx = geo.LayoutIndex(layout)
    # The layout can identify a sign-only gap before reading. Restore its cells
    # if the reader actually found music there, so pickup notes retain an owner.
    outside = [m for m in marks if m["cell"] is None and family(m["cls"]) in ("notehead", "rest")]
    if outside:
        openings = grid.opening_repeats(layout, layout["cells"])
        restore = set()
        for m in outside:
            x = geo.anchor(m)[0]
            staff = m["staff"]
            previous = grid.x_range(idx.staves[staff])[0]
            for bar in idx.systems[idx.staff_system[staff]]["barlines"]:
                right = idx.crossing_x(bar["id"], staff)
                if right is None:
                    continue
                if (staff, bar["id"]) in openings and previous <= x < right:
                    restore.add(bar["id"])
                previous = right
        if restore:
            old = layout["cells"]
            keep = {(sid, bid) for sid, bid in openings if bid not in restore}
            layout["cells"] = grid.derive_cells(
                layout, grid.tail_staves(layout), old, openings=keep
            )
            marks = relink(layout, marks)
            grid.assign_text_owners(layout)
            idx = geo.LayoutIndex(layout)
    heads = {m["cell"] for m in marks if family(m["cls"]) in ("notehead", "rest")}
    signs = {m["cell"] for m in marks if family(m["cls"]) in ("clef", "accidental", "timesig")}
    space = {st["id"]: st["staff_space"] for s in layout["systems"] for st in s["staves"]}
    drop = set()
    for system in layout["systems"]:
        inner = [b for b in system["barlines"] if b["kind"] != "start"]
        for k, b in enumerate(inner):
            if b["kind"] != "repeat_start":
                continue
            before = [c for c in layout["cells"] if c["right"] == b["id"]]
            after = {c["staff"] for c in layout["cells"] if c["left"] == b["id"]}
            if (
                not before
                or not all(c["staff"] in after for c in before)
                or any(c["id"] in heads for c in before)
            ):
                continue
            short = all(
                np.diff(idx.cell_x_range(c["id"]))[0] <= SIGNS_SPACES * space[c["staff"]]
                for c in before
            )
            if k and not (short and any(c["id"] in signs for c in before)):
                if short:  # no notes and no signs read: a bar or a stretch of signs?
                    doubt(
                        system,
                        "a short stretch without notes before a repeat sign is read as a bar",
                    )
                continue
            drop |= {c["id"] for c in before}
    if any(s["by"] == "rule" for s in layout["systems"]) and not layout["edited_by"]:
        layout["edited_by"] = [{"kind": "rule", "name": PIPELINE}]
    if not drop:
        return marks
    layout["cells"] = [c for c in layout["cells"] if c["id"] not in drop]
    grid.assign_text_owners(layout)
    return relink(layout, marks)


def symbols_file(page_id: str, marks: list[dict], names: dict) -> dict:
    return sort_marks(
        {
            "format": SYMBOLS,
            "version": VERSION,
            "page": page_id,
            "kind": "prediction",
            "producer": {
                "kind": "model",
                "name": "scorista.pipeline",
                "version": f"{__version__} {names['reader']}",
            },
            "edited_by": [],
            "vocabulary": VOCABULARY,
            "marks": marks,
        }
    )


def page_file(page_id: str, size, page_number: int | None) -> dict:
    return {
        "format": PAGE,
        "version": VERSION,
        "id": page_id,
        "width": size[0],
        "height": size[1],
        "source": "scan",
        "score": None,
        "page_number": page_number,
        "split": None,
        "render": None,
    }


def staff_pitch(gray, boxes, prior):
    """Mode of consecutive ink-run pitches in staff boxes, sampled down individual columns."""
    import itertools
    from collections import Counter

    pixels = np.asarray(gray)
    pitches = Counter()
    for x0, y0, x1, y1 in boxes:
        ya, yb = max(0, math.floor(y0 - prior)), min(gray.height, math.ceil(y1 + prior))
        if yb <= ya:
            continue
        xs = np.linspace(x0, x1, 23)[1:-1].astype(int).clip(0, gray.width - 1)
        for col in pixels[ya:yb, xs].T:
            starts = np.flatnonzero(np.diff(col < 128, prepend=False) & (col < 128))
            gaps = np.diff(starts)
            # Adjacent pitches of a five-line comb agree locally even under slant.
            for a, b in itertools.pairwise(gaps):
                if a >= 3 and abs(a - b) <= 1 and 0.5 * prior <= a <= 2 * prior:
                    pitches[int(a)] += 1
    if not pitches:
        return prior
    best = max(pitches, key=lambda n: (pitches[n - 1] + pitches[n] + pitches[n + 1], pitches[n]))
    near = range(best - 1, best + 2)
    return sum(n * pitches[n] for n in near) / sum(pitches[n] for n in near)


def detect_layout_boxes(gray: Image.Image, models, report: Progress):
    """Page detections, estimated staff space and flags after the scale and tile passes."""
    try:
        boxes, space = models.detect_layout(gray)
    except NoStaffLines:
        boxes, space = [], 0.0
    staff_boxes = [b["box"] for b in boxes if b["cls"] == "staff" and b["score"] >= STRUCTURE_SCORE]
    flags = []
    if staff_boxes and space:
        # Box height is only a trigger to check. A slanted or bent staff can
        # fill a tall box while the pitch between adjacent lines stays small.
        height_space = statistics.median((b[3] - b[1]) / 4 for b in staff_boxes)
        if abs(height_space / space - 1) > SECOND_PASS:
            found = staff_pitch(gray, staff_boxes, space)
            if (
                SPACE_RANGE[0] <= found / space <= SPACE_RANGE[1]
                and abs(found / space - 1) > SECOND_PASS
            ):
                report("layout, second pass", 0, 1)
                boxes, space = models.detect_layout(gray, space=found)
    seen = space and lp.scale_for(*gray.size, space) * space
    if seen and seen < TILE_BELOW:
        size = math.floor(lp.MAX_SIDE * space / lp.STAFF_SPACE)
        overlap = math.ceil(TILE_OVERLAP * space)
        n = len(tile_starts(gray.width, size, overlap)) * len(
            tile_starts(gray.height, size, overlap)
        )
        if n <= MAX_TILES:
            report("layout, tiles", 0, 1)
            boxes = tiled_boxes(models, gray, space, boxes)
        else:
            flags.append(
                f"the layout model saw this page at {seen:.1f} px per staff space and it is too "
                f"large to read in tiles ({n}); staves may be missing"
            )
    return boxes, space, flags


def fit_page_layout(gray, models, page_id, report):
    """Run layout in the chosen frame; return the fitted grid in source-page coordinates."""
    degrees = straighten.angle(gray)
    fit = (
        gray.rotate(degrees, Image.Resampling.BICUBIC, expand=True, fillcolor=255)
        if degrees
        else gray
    )
    boxes, space, flags = detect_layout_boxes(fit, models, report)
    ink = ink_mask(np.asarray(fit))
    to_page = straighten.inverse_map(degrees, gray.size, fit.size) if degrees else grid.page_point
    layout = build_layout(
        ink, boxes, page_id, producer(models.names["layout"]), space, flags, to_page
    )
    if degrees:
        straighten.restore(layout, degrees, gray.size, fit.size)
        ink = ink_mask(np.asarray(gray))
    return layout, ink


def read_page(
    image: Image.Image,
    models,
    page_id: str,
    page_number: int | None = None,
    progress: Progress | None = None,
    seed: int = 0,
) -> dict[str, dict]:
    """page.json, layout.json and symbols.json of one page image. A page without staff lines
    gets a layout without systems and no marks (see `has_music`).

    The reader's detections are put in one fixed order (`detection_key`) before marks are
    made of them (mark ids come from a seeded generator in that order), so the result does not
    depend on the order the reader returns them in (ties, threads, another machine); the
    layout is built the same from its boxes in any order."""
    report = progress or (lambda stage, done, total: None)
    gray = image.convert("L")
    report("layout", 0, 1)
    layout, ink = fit_page_layout(gray, models, page_id, report)
    staves = [st["id"] for s in layout["systems"] for st in s["staves"]]
    report("reading staves", 0, len(staves))
    marks = read_staves(gray, ink, layout, staves, models, all_ids(layout), random.Random(seed))
    marks = open_system_repeats(layout, marks)
    report("reading staves", len(staves), len(staves))
    files = {
        "page.json": page_file(page_id, gray.size, page_number),
        "layout.json": layout,
        "symbols.json": symbols_file(page_id, marks, models.names),
    }
    if reader := getattr(models, "label_reader", None):
        from scorista.infer.part_names import transcribe

        files["text.json"] = transcribe(gray, layout, reader)
    return files
