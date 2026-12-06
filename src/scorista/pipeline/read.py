"""Read one page with the two models into stage files, and read single staves again.

    files = read_page(image, models, page_id)   # {"page.json": ..., "layout.json": ...,
                                                #  "symbols.json": ...}

Steps: the staff space is measured on the page and the layout model runs with the page scaled
to about 9 px per staff space; when the staff boxes it finds say the staff space is more than
15% off, it runs a second time at their staff space. A page whose staves the model saw at
less than 8.5 px per staff space (a tall page of small staves, held to the model's 1920 px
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
from scorista.formats.schema import PAGE, SYMBOLS, VERSION, family
from scorista.formats.validate import sort_marks
from scorista.layout import predict as lp
from scorista.layout.predict import NoStaffLines

from .layout import STRUCTURE_SCORE, all_ids, build_layout, nms, producer
from .marks import marks_from_detections, relink
from .staves import ink_mask

SECOND_PASS = 0.15  # relative staff-space error of the first pass that calls for a second
TILE_BELOW = 8.5  # px per staff space: a page the layout model saw smaller is read in tiles
TILE_OVERLAP = 12.0  # staff spaces shared by neighbouring tiles (a staff and its margins)
FROM_WHOLE = ("system", "bracket", "brace")  # classes kept from the whole-page pass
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
    its long-side cap, overlapping by TILE_OVERLAP staff spaces. Systems, brackets and braces,
    taller than a tile, come from the whole-page pass `whole`; from the tiles come the rest. A
    staff, bar or text box that touches an inner tile edge above or below is dropped (it lies
    whole in the neighbouring tile), as is a bar or text box cut at the left or right; the
    staff boxes of one staff are joined into one: pieces cut at a tile's left or right edge,
    and the two overlapping pieces the model gives for a staff wider than any it was trained
    on (the staves of an orchestral A4 page at 9 px per staff space are 1,700 to 2,000 px
    wide). Barline boxes are kept whole or cut (they only propose candidates that the strokes
    confirm). Duplicates in the overlaps are removed by NMS."""
    k = lp.STAFF_SPACE / space
    size = math.floor(lp.MAX_SIDE / k)  # tile side in page pixels
    overlap = math.ceil(TILE_OVERLAP * space)
    w, h = gray.size
    out = [b for b in whole if b["cls"] in FROM_WHOLE]
    staves = []
    for y0 in _starts(h, size, overlap):
        for x0 in _starts(w, size, overlap):
            x1, y1 = min(w, x0 + size), min(h, y0 + size)
            tile, _ = models.detect_layout(gray.crop((x0, y0, x1, y1)), space=space)
            inner = (x0 > 0, y0 > 0, x1 < w, y1 < h)  # left, top, right, bottom are cuts
            for b in tile:
                if b["cls"] in FROM_WHOLE:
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
    out += _joined_pieces(staves, space)
    kept = []
    for cls in dict.fromkeys(b["cls"] for b in out):
        kept += nms([b for b in out if b["cls"] == cls])
    return sorted(kept, key=lambda b: -b["score"])


def _starts(n: int, size: int, overlap: int) -> list[int]:
    """Tile starts along a side of n pixels: tiles of `size` that overlap by `overlap`."""
    if n <= size:
        return [0]
    count = math.ceil((n - overlap) / (size - overlap))
    step = (n - size) / (count - 1)
    return [round(i * step) for i in range(count)]


def _joined_pieces(pieces: list[dict], space: float) -> list[dict]:
    """Staff boxes of one staff joined: boxes of at least STRUCTURE_SCORE at the same height
    (tops and bottoms within half a staff space) whose x ranges overlap become one box, with
    the lower score; boxes below STRUCTURE_SCORE are kept as they are."""
    out = [b for b in pieces if b["score"] < STRUCTURE_SCORE]
    joined: list[dict] = []
    for b in sorted(
        (b for b in pieces if b["score"] >= STRUCTURE_SCORE), key=lambda b: b["box"][0]
    ):
        for o in joined:
            ob = o["box"]
            same_row = abs(ob[1] - b["box"][1]) <= 0.5 * space
            same_row &= abs(ob[3] - b["box"][3]) <= 0.5 * space
            if same_row and b["box"][0] <= ob[2]:
                o["box"] = [
                    min(ob[0], b["box"][0]),
                    min(ob[1], b["box"][1]),
                    max(ob[2], b["box"][2]),
                    max(ob[3], b["box"][3]),
                ]
                o["score"] = min(o["score"], b["score"])
                break
        else:
            joined.append({**b, "box": list(b["box"])})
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


def open_system_repeats(layout: dict, marks: list[dict]) -> list[dict]:
    """Apply the format's exception for a repeat sign printed after the clef and key at a
    system's start (docs/formats.md, Cell): when the first barline of a system after its start
    is a `repeat_start` and the stretch before it holds no notehead or rest on any staff, that
    stretch is no cell's; the repeat sign opens the first bar. Returns the marks relinked."""
    heads = {m["cell"] for m in marks if family(m["cls"]) in ("notehead", "rest")}
    drop = set()
    for system in layout["systems"]:
        inner = [b for b in system["barlines"] if b["kind"] != "start"]
        if not inner or inner[0]["kind"] != "repeat_start":
            continue
        first = [c for c in layout["cells"] if c["right"] == inner[0]["id"]]
        after = {c["staff"] for c in layout["cells"] if c["left"] == inner[0]["id"]}
        if (
            first
            and all(c["staff"] in after for c in first)
            and not any(c["id"] in heads for c in first)
        ):
            drop |= {c["id"] for c in first}
    if not drop:
        return marks
    layout["cells"] = [c for c in layout["cells"] if c["id"] not in drop]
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
    ink = ink_mask(np.asarray(gray))
    report("layout", 0, 1)
    try:
        boxes, space = models.detect_layout(gray)
    except NoStaffLines:
        boxes, space = [], 0.0
    heights = [
        (b["box"][3] - b["box"][1]) / 4
        for b in boxes
        if b["cls"] == "staff" and b["score"] >= STRUCTURE_SCORE
    ]
    if heights:
        found = statistics.median(heights)
        if abs(found / space - 1) > SECOND_PASS:
            report("layout, second pass", 0, 1)
            boxes, space = models.detect_layout(gray, space=found)
    if space and lp.scale_for(*gray.size, space) * space < TILE_BELOW:
        report("layout, tiles", 0, 1)
        boxes = tiled_boxes(models, gray, space, boxes)
    layout = build_layout(ink, boxes, page_id, producer(models.names["layout"]), space)
    staves = [st["id"] for s in layout["systems"] for st in s["staves"]]
    report("reading staves", 0, len(staves))
    marks = read_staves(gray, ink, layout, staves, models, all_ids(layout), random.Random(seed))
    marks = open_system_repeats(layout, marks)
    report("reading staves", len(staves), len(staves))
    return {
        "page.json": page_file(page_id, gray.size, page_number),
        "layout.json": layout,
        "symbols.json": symbols_file(page_id, marks, models.names),
    }
