"""Read one page with the two models into stage files, and read single staves again.

    files = read_page(image, models, page_id)   # {"page.json": ..., "layout.json": ...,
                                                #  "symbols.json": ...}

Steps: the staff space is measured on the page and the layout model runs with the page scaled
to about 9 px per staff space; when the staff boxes it finds say the staff space is more than
15% off, it runs a second time at their staff space. The layout is built from its boxes on
the page's ink (`pipeline.layout`). Every staff is then cut into a strip at 20 px per staff
space along its fitted lines and the reader runs on the strips in batches, its windows'
duplicates at the seams merged (`scorista.reader.predict`); a detection is kept by the staff
nearest to it, and becomes a mark (`pipeline.marks`).
"""

from __future__ import annotations

import json
import random
import statistics
from collections.abc import Callable
from pathlib import Path

import numpy as np
from PIL import Image

from scorista import __version__
from scorista.formats.schema import PAGE, SYMBOLS, VERSION, family
from scorista.formats.validate import sort_marks
from scorista.layout.predict import NoStaffLines

from .layout import STRUCTURE_SCORE, all_ids, build_layout, producer
from .marks import marks_from_detections, relink
from .staves import ink_mask

SECOND_PASS = 0.15  # relative staff-space error of the first pass that calls for a second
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
