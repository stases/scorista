"""The app's sample bundles: both models on whole pages, with the truth where it exists.

The pipeline (`run_models`) sees only the page image: the layout detector
(`scorista.layout.predict`) finds systems, staves, bars, barlines, brackets and text; every
predicted staff box with score >= STAFF_SCORE becomes a staff (five evenly spaced lines inside
the box, which runs from the top line to the bottom line; on scans the line fit of the
geometry prototype inside the box where it found that staff); the symbol reader
(`scorista.reader.predict`) reads strips of those staves. No ground truth enters it.

Three kinds of page, each written as one bundle (format version 1):

- `rendered`: our generator's renders of OpenScore quartets of the validation split. Truth for
  layout (the layout detector's training labels, `scorista.layout.labels.page_boxes`) and
  symbols (generator classes, compared through the class map of `scorista.viewer.compare`).
- `deepscores`: DeepScoresV2 pages of the strip dataset's validation pieces, the data closest
  to the reader's training. Truth for staves and symbols only.
- `scans`: real scans of the two validation works. No box truth; the clean engraving of the
  same page that LEGATO ships is added as a reference picture.

    python -m scorista.viewer.samples rendered MODELS --out DIR --score S.mxl:PAGE ...
    python -m scorista.viewer.samples deepscores MODELS --out DIR [--pages 3]
    python -m scorista.viewer.samples scan-staves --out STAVES.json --page IMAGE ...
    python -m scorista.viewer.samples scans MODELS --staves STAVES.json --out DIR

MODELS is `--reader R.pt --layout L.pt`, the two checkpoints.
    python -m scorista.viewer.samples deepscores-pages --out PAGES.json

Every command that writes a bundle prints, per page and in total, the counts per match status
of symbols and layout boxes.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import statistics
import sys
from collections import Counter
from pathlib import Path

from PIL import Image

from scorista.reader import deepscores_strips as ds

SEED = 0
GREY_LEVELS = 32  # as the generator's bundle pages
SCORE_MIN = 0.1  # lowest score kept in a bundle; the app filters higher
SCORE_DEFAULT = 0.25  # the app's starting threshold
STAFF_SCORE = 0.5  # predicted staff boxes the reader reads
STRUCTURE_SCORE = 0.5  # predicted systems and bars that make a scan page's cells
QUARTET_PARTS = ("Violin 1", "Violin 2", "Viola", "Cello")
SCAN_SCALE = 0.5  # scans are shown at half their 600 dpi resolution
GEOMETRY = Path.home() / ".cache" / "scorista-agents" / "layout" / "geometry" / "frozen_v3"
WORKS = {"IMSLP28078": "Haydn_Op76No2", "IMSLP407265": "Dvorak_Op51"}  # the only works read


def data_root() -> Path:
    root = os.environ.get("SCORISTA_DATA")
    if not root:
        sys.exit("export SCORISTA_DATA first")
    return Path(root)


def deepscores_source() -> Path:
    return data_root() / "deepscores_v2_dense" / "ds2_dense"


def r1(values) -> list[float]:
    return [round(float(v), 1) for v in values]


def grey(image: Image.Image) -> Image.Image:
    """8-bit greyscale with GREY_LEVELS evenly spaced levels, as the generator's pages."""
    step = 255 / (GREY_LEVELS - 1)
    return image.convert("L").point(lambda v: round(round(v / step) * step))


def clip(box, width, height) -> list[float]:
    x0, y0, x1, y1 = box
    return [
        min(max(x0, 0), width),
        min(max(y0, 0), height),
        min(max(x1, 0), width),
        min(max(y1, 0), height),
    ]


# ---------------------------------------------------------------- page structure


def staff_cells(staves, systems=None, bars=None, names=None) -> tuple[list, list]:
    """(systems, cells) of a page in the bundle format from its staves.

    `staves` are `predict.Staff`. Without `systems` every staff is a system of its own with one
    cell, bar "". With `systems` (lists of staff indices) and `bars` (per system, the x of its
    barlines), a cell is one staff between two neighbouring boundaries; its line positions are
    those at the cell's middle.
    """
    systems = systems if systems is not None else [[i] for i in range(len(staves))]
    out_systems, cells = [], []
    for k, idx in enumerate(systems):
        members = [staves[i] for i in idx]
        x0, x1 = min(s.x0 for s in members), max(s.x1 for s in members)
        inner = [x for x in (bars[k] if bars else []) if x0 + 1 < x < x1 - 1]
        edges = sorted({x0, x1, *inner})
        boxes = []
        for part, (i, staff) in enumerate(zip(idx, members, strict=True), start=1):
            for b, (a, z) in enumerate(zip(edges, edges[1:], strict=False)):
                a, z = max(a, staff.x0), min(z, staff.x1)
                if z - a < 1:
                    continue
                ys = r1(staff.line_y(n, (a + z) / 2) for n in range(5))
                if any(q <= p for p, q in zip(ys, ys[1:], strict=False)):
                    continue
                name = names[part - 1] if names and len(idx) == len(names) else f"Staff {i + 1}"
                cells.append(
                    {
                        "id": f"c{k + 1}-{part}-{b + 1}",
                        "part": part,
                        "part_name": name,
                        "bar": "",
                        "system": k,
                        "box": [round(a, 1), ys[0], round(z, 1), ys[4]],
                        "line_ys": ys,
                    }
                )
                boxes.append(cells[-1]["box"])
        if not boxes:
            boxes = [
                [x0, min(s.lines[0][0] for s in members), x1, max(s.lines[4][0] for s in members)]
            ]
        out_systems.append(
            {
                "box": [
                    min(b[0] for b in boxes),
                    min(b[1] for b in boxes),
                    max(b[2] for b in boxes),
                    max(b[3] for b in boxes),
                ]
            }
        )
    return out_systems, cells


def cell_finder(cells, space: float):
    """A function from a point to the id of the cell whose bar holds its x and whose staff is
    nearest in y, if that staff is within 6 staff spaces; else None."""

    def find(x: float, y: float) -> str | None:
        best, distance = None, 6 * space
        for c in cells:
            if not c["box"][0] <= x <= c["box"][2]:
                continue
            d = max(c["box"][1] - y, y - c["box"][3], 0)
            if d <= distance:
                best, distance = c["id"], d
        return best

    return find


def prediction_symbols(symbols, find_cell, scale: float = 1.0) -> list[dict]:
    """Bundle symbols from `scorista.reader.predict` output: noteheads named by type
    (`noteheadBlack`) with the position apart, boxes scaled by `scale`, each in the cell
    `find_cell` gives for its centre."""
    out = []
    for k, s in enumerate(symbols):
        box = [v * scale for v in s["box"]]
        cls = s["cls"] if ds.kind_of(s["cls"])[0] == "other" else s["cls"].split("_")[0]
        out.append(
            {
                "id": f"p{k + 1}",
                "cls": cls,
                "box": r1(box),
                "cell": find_cell((box[0] + box[2]) / 2, (box[1] + box[3]) / 2),
                "position": s["position"],
                "score": s["score"],
            }
        )
    return out


def layout_items(boxes, prefix: str, scale: float = 1.0) -> list[dict]:
    """Bundle layout boxes from (class, box, score or None) triples."""
    return [
        {"id": f"{prefix}{k + 1}", "cls": cls, "box": r1(v * scale for v in box), "score": score}
        for k, (cls, box, score) in enumerate(boxes)
    ]


# ---------------------------------------------------------------- the two models


class Models:
    """The layout detector and the symbol reader, loaded once."""

    def __init__(self, layout_weights: Path, reader_weights: Path):
        from scorista.layout.predict import LayoutModel
        from scorista.reader.predict import Reader

        self.layout = LayoutModel(layout_weights)
        self.reader = Reader(reader_weights)
        self.names = {
            "reader": Path(reader_weights).stem,
            "layout": Path(layout_weights).stem,
            "score_min": SCORE_MIN,
        }


def nms(boxes: list[dict], iou_min: float = 0.5) -> list[dict]:
    from scorista.reader.predict import iou

    kept: list[dict] = []
    for b in sorted(boxes, key=lambda b: -b["score"]):
        if all(iou(b["box"], k["box"]) < iou_min for k in kept):
            kept.append(b)
    return kept


def fitted_lines(box, found) -> object:
    """The staff of the geometry prototype (`found`, `predict.Staff` in the same pixels) that
    lies inside a predicted staff box: its middle line inside the box at the box's centre and
    most of its length over the box; cut to the box's x range. None when there is none."""
    from scorista.reader.predict import Staff

    x0, y0, x1, y1 = box
    xc = (x0 + x1) / 2
    for s in found:
        overlap = min(s.x1, x1) - max(s.x0, x0)
        if overlap > 0.5 * (x1 - x0) and y0 <= float(s.line_y(2, xc)) <= y1:
            return Staff(max(x0, s.x0), min(x1, s.x1), s.xs, s.lines)
    return None


def run_models(models: Models, image: Image.Image, found=None) -> dict:
    """Both models on one page image: {layout, staves, symbols, space, fitted}. `found`: the
    geometry prototype's staves on this image; when given, a predicted staff takes its lines
    from there (`fitted_lines`), else five evenly spaced lines in its box."""
    from scorista.reader.predict import Staff

    image = image.convert("L")
    layout, space = models.layout.detect(image, SCORE_MIN)
    staff_boxes = nms([b for b in layout if b["cls"] == "staff" and b["score"] >= STAFF_SCORE])
    staff_boxes.sort(key=lambda b: (b["box"][1], b["box"][0]))
    staves, fitted = [], 0
    for b in staff_boxes:
        staff = fitted_lines(b["box"], found) if found else None
        fitted += staff is not None
        staves.append(staff or Staff.from_box(b["box"]))
    symbols = models.reader.read_page(image, staves, SCORE_MIN) if staves else []
    return {
        "layout": layout,
        "staves": staves,
        "symbols": symbols,
        "space": space,
        "fitted": fitted,
    }


def predicted_structure(result: dict, scale: float, width: int, height: int):
    """(systems, cells) of a page without truth, from the predicted staves, systems (score >=
    STRUCTURE_SCORE) and bars: a staff belongs to the system box that holds its middle; the
    edges of a system's bar boxes, joined within one staff space, are its barlines."""
    staves = [s.scaled(scale) for s in result["staves"]]
    if not staves:
        return [], []
    space = statistics.median(s.space() for s in staves)
    boxes = [b for b in result["layout"] if b["score"] >= STRUCTURE_SCORE]
    systems_boxes = sorted(
        ([v * scale for v in b["box"]] for b in boxes if b["cls"] == "system"), key=lambda b: b[1]
    )
    groups: list[list[int]] = [[] for _ in systems_boxes]
    alone = []
    for i, s in enumerate(staves):
        xc = (s.x0 + s.x1) / 2
        y = float(s.line_y(2, xc))
        k = next(
            (k for k, b in enumerate(systems_boxes) if b[1] - space <= y <= b[3] + space), None
        )
        (alone if k is None else groups[k]).append(i)
    groups = [g for g in groups if g] + [[i] for i in alone]
    bars = []
    for g in groups:
        top = min(staves[i].lines[0][0] for i in g) - space
        bottom = max(staves[i].lines[4][-1] for i in g) + space
        xs = sorted(
            v * scale
            for b in boxes
            if b["cls"] == "bar" and top <= (b["box"][1] + b["box"][3]) / 2 * scale <= bottom
            for v in (b["box"][0], b["box"][2])
        )
        joined: list[list[float]] = []
        for x in xs:
            if joined and x - joined[-1][-1] < space:
                joined[-1].append(x)
            else:
                joined.append([x])
        bars.append([statistics.mean(j) for j in joined])
    names = QUARTET_PARTS
    systems, cells = staff_cells(staves, groups, bars, names)
    for s in systems:
        s["box"] = clip(s["box"], width, height)
    return systems, cells


def report_counts(title: str, counts: Counter) -> None:
    print(f"{title}: " + ", ".join(f"{k} {v}" for k, v in counts.items()), flush=True)


def statuses_at(truth, prediction, threshold: float) -> Counter:
    """Counts per status with predictions below `threshold` left out (a true item whose
    prediction falls below it counts as missed), from the matching stored in the bundle."""
    from scorista.viewer import compare

    c = Counter({s: 0 for s in compare.STATUSES})
    score = {p["id"]: p["score"] for p in prediction}
    for p in prediction:
        if p["score"] >= threshold:
            c[p["status"]] += 1
    for t in truth:
        status = t["status"]
        if t["match"] is not None and score[t["match"]] < threshold:
            status = "missed"
        if status in ("missed", "not-comparable"):
            c[status] += 1
    return c


def report_bundle(folder) -> None:
    """Per page and in total: items per layer, and per match status at SCORE_DEFAULT, for
    symbols and layout boxes; then the bundle's size."""
    folder = Path(folder)
    meta = json.loads((folder / "bundle.json").read_text())
    totals = {"symbols": Counter(), "layout": Counter()}
    for entry in meta["pages"]:
        labels = json.loads((folder / entry["labels"]).read_text())
        for kind, t_key, p_key in (
            ("symbols", "truth", "prediction"),
            ("layout", "layout_truth", "layout_prediction"),
        ):
            truth, pred = labels[t_key], labels[p_key]
            line = f"{entry['image']} {kind}: {len(truth or [])} true, {len(pred or [])} predicted"
            shown = sum(p["score"] >= SCORE_DEFAULT for p in pred or [])
            line += f" ({shown} at score >= {SCORE_DEFAULT})"
            if truth is not None and pred is not None:
                c = statuses_at(truth, pred, SCORE_DEFAULT)
                totals[kind].update(c)
                line += "; " + ", ".join(f"{k} {v}" for k, v in c.items())
            else:
                totals[kind]["predicted"] += shown
            if kind == "layout" and pred:
                by_class = Counter(p["cls"] for p in pred if p["score"] >= SCORE_DEFAULT)
                line += "; predicted " + ", ".join(f"{k} {v}" for k, v in sorted(by_class.items()))
            print(line)
    for kind, c in totals.items():
        report_counts(f"bundle total, {kind}, score >= {SCORE_DEFAULT}", c)
    size = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
    print(f"{folder}: {len(meta['pages'])} pages, {size / 1e6:.2f} MB", flush=True)


# ---------------------------------------------------------------- generator renders


def rendered_page(tk, info, page_no: int, models: Models) -> dict:
    """One rendered page: image, truth (symbols and layout labels) and both models' output."""
    from scorista.generator import layout, render, svglabels
    from scorista.layout.labels import CLASSES, page_boxes, short_staves
    from scorista.viewer.bundle import export_page

    image, truth = export_page(tk, page_no, info)
    svg, zoom = render.render_page(tk, page_no)
    page = svglabels.parse_page(svg, zoom)
    lay = layout.page_layout(page, tk.getMEI())
    true_layout = [
        (CLASSES[c], box, None) for c, box in page_boxes(lay, short_staves(page, lay.staff_space))
    ]
    result = run_models(models, image)
    find = cell_finder(truth["cells"], truth["staff_space"])
    labels = {
        "width": truth["width"],
        "height": truth["height"],
        "staff_space": truth["staff_space"],
        "systems": truth["systems"],
        "cells": truth["cells"],
        "truth": truth["symbols"],
        "prediction": prediction_symbols(result["symbols"], find),
        "layout_truth": layout_items(
            [(c, clip(b, truth["width"], truth["height"]), s) for c, b, s in true_layout], "T"
        ),
        "layout_prediction": layout_items(
            [(b["cls"], b["box"], b["score"]) for b in result["layout"]], "L"
        ),
    }
    print(f"  measured staff space {result['space']:.1f} px, {len(result['staves'])} staves read")
    return {"image": image, "labels": labels}


def cmd_rendered(args) -> None:
    from scorista.layout.labels import CLASSES
    from scorista.viewer import compare
    from scorista.viewer.bundle import open_score, write_bundle_v1

    models = Models(args.layout, args.reader)
    pages, names = [], []
    for spec in args.score:
        path, _, page_no = spec.rpartition(":")
        tk, info = open_score(Path(path))
        names.append(f"{info['title']}, p. {page_no}")
        print(names[-1], flush=True)
        pages.append({"number": len(pages) + 1, **rendered_page(tk, info, int(page_no), models)})
    write_bundle_v1(
        args.out,
        "OpenScore quartets, validation renders",
        "; ".join(names),
        len(pages),
        pages,
        models=models.names,
        truth_covers=[*CLASSES, "symbols"],
        truth_class=compare.generator_class,
        prediction_class=compare.deepscores_to_generator,
    )
    report_bundle(args.out)


# ---------------------------------------------------------------- DeepScoresV2


def deepscores_val_pages(source: Path) -> list[dict]:
    """The DeepScoresV2 pages of the strip dataset's validation pieces that have a usable
    staff, in file-name order, with their used staff boxes and their annotations."""
    pages, _, _ = ds.load_pages(source)
    val = ds.split_pieces(ds.piece_id(p["filename"]) for p in pages)
    out = []
    for p in sorted(pages, key=lambda p: p["filename"]):
        if ds.piece_id(p["filename"]) not in val:
            continue
        image = source / "images" / p["filename"]
        staves, _ = ds.usable_staves(p["staves"])
        if not staves or not image.exists():
            continue
        out.append({**p, "image": str(image), "staves": staves})
    return out


def deepscores_truth(page: dict, find_cell) -> list[dict]:
    """True symbols of a DeepScoresV2 page, noteheads named by type with their position."""
    out = []
    for ann_id, name, box, rel in page["symbols"]:
        ntype = ds.notehead_type(name)
        box = clip(box, page["width"], page["height"])
        out.append(
            {
                "id": f"t{ann_id}",
                "cls": ds.type_prefix(ntype) if ntype else name,
                "box": r1(box),
                "cell": find_cell((box[0] + box[2]) / 2, (box[1] + box[3]) / 2),
                "position": rel if ntype else None,
                "position_from_pitch": None,
            }
        )
    return out


def deepscores_page(page: dict, models: Models) -> dict:
    from scorista.reader.predict import Staff

    with Image.open(page["image"]) as im:
        image = grey(im)
    true_staves = [Staff.from_box(b) for b in page["staves"]]
    systems, cells = staff_cells(true_staves)
    space = round(statistics.median((b[3] - b[1]) / 4 for b in page["staves"]), 2)
    find = cell_finder(cells, space)
    result = run_models(models, image)
    labels = {
        "width": page["width"],
        "height": page["height"],
        "staff_space": space,
        "systems": systems,
        "cells": cells,
        "truth": deepscores_truth(page, find),
        "prediction": prediction_symbols(result["symbols"], find),
        "layout_truth": layout_items([("staff", b, None) for b in page["staves"]], "T"),
        "layout_prediction": layout_items(
            [(b["cls"], b["box"], b["score"]) for b in result["layout"]], "L"
        ),
    }
    print(f"  measured staff space {result['space']:.1f} px, {len(result['staves'])} staves read")
    return {"image": image, "labels": labels}


def cmd_deepscores(args) -> None:
    from scorista.viewer.bundle import write_bundle_v1

    all_pages = deepscores_val_pages(Path(args.source))
    chosen = sorted(random.Random(SEED).sample(range(len(all_pages)), args.pages))
    models = Models(args.layout, args.reader)
    vocab = {n.split("_")[0] for n in models.reader.names.values()}
    pages = []
    for i in chosen:
        print(Path(all_pages[i]["image"]).name, flush=True)
        pages.append({"number": len(pages) + 1, **deepscores_page(all_pages[i], models)})
    write_bundle_v1(
        args.out,
        "DeepScoresV2 validation pages",
        "DeepScoresV2 dense, "
        + ", ".join(Path(all_pages[i]["image"]).stem for i in chosen)
        + "; truth for staves and symbols only",
        len(pages),
        pages,
        models=models.names,
        truth_covers=["staff", "symbols"],
        truth_class=lambda c: c if c in vocab else None,
    )
    report_bundle(args.out)


def cmd_deepscores_pages(args) -> None:
    pages = deepscores_val_pages(Path(args.source))
    listing = [
        {"image": p["image"], "staves": [{"box": list(b)} for b in p["staves"]]} for p in pages
    ]
    Path(args.out).write_text(json.dumps(listing) + "\n")
    print(f"wrote {len(listing)} pages to {args.out}")


# ---------------------------------------------------------------- scans


def cmd_scan_staves(args) -> None:
    """Staves, systems and barlines of scan pages from the geometry prototype, found on the
    page scaled by SCAN_SCALE (the scale the bundle shows); coordinates at that scale."""
    import numpy as np

    sys.path.insert(0, str(GEOMETRY))
    import layout_geo  # the prototype, used as it is

    out = []
    for path in args.page:
        with Image.open(path) as im:
            full = im.convert("L")
        size = (round(full.width * SCAN_SCALE), round(full.height * SCAN_SCALE))
        small = full.resize(size, Image.Resampling.LANCZOS)
        result = layout_geo.analyse(np.asarray(small))
        staves = [
            {"x0": s["x0"], "x1": s["x1"], "xs": s["x"], "lines": s["lines"]}
            for s in result["staves"]
        ]
        systems = [s["staves"] for s in result["systems"]]
        bars = [[b["xsys"] for b in s["bars"]] for s in result["systems"]]
        out.append(
            {
                "image": str(path),
                "width": small.width,
                "height": small.height,
                "space": result["space"],
                "staves": staves,
                "systems": systems,
                "bars": bars,
            }
        )
        shape = [len(s) for s in systems], [len(b) for b in bars]
        print(f"{path}: {len(staves)} staves, systems {shape[0]}, bars {shape[1]}", flush=True)
    Path(args.out).write_text(json.dumps(out) + "\n")


def reference_image(data: Path, scan: Path) -> Image.Image:
    """The clean engraving LEGATO ships for the page of a scan (`image_mscore`), found through
    `real_pages/validation/pages.tsv`. Only the two validation works are read: rows and LEGATO
    entries of any other work are refused before a file is opened."""
    rows = list(csv.DictReader(open(data / "real_pages/validation/pages.tsv"), delimiter="\t"))
    row = next(r for r in rows if (data / r["image"]).resolve() == scan.resolve())
    if WORKS.get(row["imslp_file"]) != row["work"] or not row["legato_file"].startswith(
        f"{row['imslp_file']}_{row['work']} "
    ):
        raise ValueError(f"{scan} is not a page of the validation works")
    legato = data / "legato_quartets"
    with open(legato / "pages.jsonl") as f:
        for line in f:
            if not line.startswith('{"filename": "' + row["legato_file"] + '"'):
                continue  # other entries are skipped unparsed
            entry = json.loads(line)
            if entry["filename"] == row["legato_file"]:
                return Image.open(legato / entry["image_mscore"]).convert("L")
    raise ValueError(f"no LEGATO page {row['legato_file']}")


def cmd_scans(args) -> None:
    from scorista.reader.predict import Staff
    from scorista.viewer.bundle import write_bundle_v1

    models = Models(args.layout, args.reader)
    found_pages = json.loads(Path(args.staves).read_text())
    pages, names = [], []
    for found in found_pages:
        scan = Path(found["image"])
        with Image.open(scan) as im:
            full = im.convert("L")
        k = full.width / found["width"]  # full-resolution pixels per bundle pixel
        prototype = [Staff.from_dict(s).scaled(k) for s in found["staves"]]
        result = run_models(models, full, prototype)
        width, height = found["width"], found["height"]
        systems, cells = predicted_structure(result, 1 / k, width, height)
        space = statistics.median(s.space() for s in result["staves"]) / k
        find = cell_finder(cells, space)
        labels = {
            "width": width,
            "height": height,
            "staff_space": round(space, 2),
            "systems": systems,
            "cells": cells,
            "truth": None,
            "prediction": prediction_symbols(result["symbols"], find, 1 / k),
            "layout_truth": None,
            "layout_prediction": layout_items(
                [
                    (b["cls"], clip([v / k for v in b["box"]], width, height), b["score"])
                    for b in result["layout"]
                ],
                "L",
            ),
        }
        small = full.resize((width, height), Image.Resampling.LANCZOS)
        reference = grey(reference_image(data_root(), scan))
        pages.append(
            {
                "number": len(pages) + 1,
                "image": grey(small),
                "reference": reference,
                "labels": labels,
            }
        )
        names.append(f"{scan.parent.name} {scan.stem}")
        print(
            f"{names[-1]}: measured staff space {result['space']:.1f} px, "
            f"{len(result['staves'])} staves read, {result['fitted']} with the prototype's lines",
            flush=True,
        )
    write_bundle_v1(
        args.out,
        "Validation scans",
        "; ".join(names) + "; reference: LEGATO engraving of the same page, not box truth",
        len(pages),
        pages,
        models=models.names,
    )
    report_bundle(args.out)


# ---------------------------------------------------------------- command line


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m scorista.viewer.samples", description=__doc__.splitlines()[0]
    )
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("rendered", help="bundle of rendered validation quartet pages")
    p.add_argument("--score", action="append", required=True, help="SCORE:PAGE, repeatable")
    p = sub.add_parser("deepscores", help="bundle of DeepScoresV2 validation pages")
    p.add_argument("--source", default=None)
    p.add_argument("--pages", type=int, default=3)
    p = sub.add_parser("scan-staves", help="staves of scan pages from the geometry prototype")
    p.add_argument("--page", action="append", required=True, type=Path)
    p.add_argument("--out", required=True)
    p = sub.add_parser("scans", help="bundle of scan pages, no box truth")
    p.add_argument("--staves", required=True, type=Path)
    p = sub.add_parser("deepscores-pages", help="staves of the DeepScoresV2 validation pages")
    p.add_argument("--source", default=None)
    p.add_argument("--out", required=True)
    for name, sp in sub.choices.items():
        if name in ("deepscores", "rendered", "scans"):
            sp.add_argument("--reader", required=True, type=Path, help="symbol reader checkpoint")
            sp.add_argument("--layout", required=True, type=Path, help="layout checkpoint")
            sp.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)
    if getattr(args, "source", "") is None:
        args.source = str(deepscores_source())
    commands = {
        "deepscores-pages": cmd_deepscores_pages,
        "deepscores": cmd_deepscores,
        "rendered": cmd_rendered,
        "scan-staves": cmd_scan_staves,
        "scans": cmd_scans,
    }
    commands[args.command](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
