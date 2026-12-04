"""The app's sample bundles with the reader's predictions (bundle format version 1).

Three kinds of page, each written as one bundle:

- `deepscores`: DeepScoresV2 pages of the strip dataset's validation pieces, the data closest
  to the reader's training. Staves from the annotations; truth and prediction in DeepScoresV2
  classes, compared class by class.
- `rendered`: our generator's renders of OpenScore quartets of the validation split. Staves
  from the generator; truth in generator classes, compared through the class map of
  `scorista.viewer.compare`.
- `scans`: real scans of the two validation works. Staves, systems and bars from the
  geometry prototype of docs/layout/04-geometry-and-hybrid.md; prediction only.

    python -m scorista.viewer.samples deepscores-pages --out PAGES.json
    python -m scorista.viewer.samples deepscores --weights W.pt --out DIR [--pages 3]
    python -m scorista.viewer.samples rendered --weights W.pt --out DIR --score S.mxl:PAGE ...
    python -m scorista.viewer.samples scan-staves --out STAVES.json --page IMAGE ...
    python -m scorista.viewer.samples scans --weights W.pt --staves STAVES.json --out DIR

Every command that writes a bundle also prints the counts per match status over the bundle's
pages and, for `deepscores`, over all validation pages.
"""

from __future__ import annotations

import argparse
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
SCORE_DEFAULT = 0.25  # the reader's usual working threshold; the bundle keeps lower scores
QUARTET_PARTS = ("Violin 1", "Violin 2", "Viola", "Cello")
SCAN_SCALE = 0.5  # scans are shown at half their 600 dpi resolution
GEOMETRY = Path.home() / ".cache" / "scorista-agents" / "layout" / "geometry" / "frozen_v3"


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
        edges = sorted({x0, x1, *[x for x in (bars[k] if bars else []) if x0 + 1 < x < x1 - 1]})
        cell_boxes = []
        for part, (i, staff) in enumerate(zip(idx, members, strict=True), start=1):
            for b, (a, z) in enumerate(zip(edges, edges[1:], strict=False)):
                a, z = max(a, staff.x0), min(z, staff.x1)
                if z - a < 1:
                    continue
                mid = (a + z) / 2
                ys = r1(staff.line_y(n, mid) for n in range(5))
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
                        "_staff": i,
                    }
                )
                cell_boxes.append(cells[-1]["box"])
        top = min(b[1] for b in cell_boxes) if cell_boxes else min(s.lines[0][0] for s in members)
        bottom = (
            max(b[3] for b in cell_boxes) if cell_boxes else max(s.lines[4][0] for s in members)
        )
        lo = min(b[0] for b in cell_boxes) if cell_boxes else x0
        hi = max(b[2] for b in cell_boxes) if cell_boxes else x1
        out_systems.append({"box": [lo, top, hi, bottom]})
    return out_systems, cells


def cell_at(cells, staff: int, x: float) -> str | None:
    """Id of the cell of `staff` whose x range holds x, else of its nearest cell."""
    own = [c for c in cells if c["_staff"] == staff]
    if not own:
        return None
    return min(own, key=lambda c: max(c["box"][0] - x, x - c["box"][2], 0))["id"]


def strip_private(cells) -> list[dict]:
    return [{k: v for k, v in c.items() if not k.startswith("_")} for c in cells]


def prediction_symbols(symbols, cells, scale: float = 1.0) -> list[dict]:
    """Bundle symbols from `predict` output: noteheads named by type (`noteheadBlack`) with
    the position apart, boxes scaled by `scale`, each in the cell of its staff under it."""
    out = []
    for k, s in enumerate(symbols):
        box = [v * scale for v in s["box"]]
        cls = s["cls"] if ds.kind_of(s["cls"])[0] == "other" else s["cls"].split("_")[0]
        out.append(
            {
                "id": f"p{k + 1}",
                "cls": cls,
                "box": r1(box),
                "cell": cell_at(cells, s["staff"], (box[0] + box[2]) / 2),
                "position": s["position"],
                "score": s["score"],
            }
        )
    return out


def clip(box, width, height) -> list[float]:
    x0, y0, x1, y1 = box
    return [
        min(max(x0, 0), width),
        min(max(y0, 0), height),
        min(max(x1, 0), width),
        min(max(y1, 0), height),
    ]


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


def deepscores_truth(page: dict, staves, cells) -> list[dict]:
    """True symbols of a DeepScoresV2 page, noteheads named by type with their position."""
    from scorista.reader.predict import nearest_staff

    out = []
    for ann_id, name, box, rel in page["symbols"]:
        ntype = ds.notehead_type(name)
        box = clip(box, page["width"], page["height"])
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        out.append(
            {
                "id": f"t{ann_id}",
                "cls": ds.type_prefix(ntype) if ntype else name,
                "box": r1(box),
                "cell": cell_at(cells, nearest_staff(staves, x, y), x),
                "position": rel if ntype else None,
                "position_from_pitch": None,
            }
        )
    return out


def deepscores_page(page: dict, symbols: list[dict]) -> dict:
    from scorista.reader.predict import Staff

    staves = [Staff.from_box(b) for b in page["staves"]]
    systems, cells = staff_cells(staves)
    return {
        "width": page["width"],
        "height": page["height"],
        "staff_space": round(statistics.median((b[3] - b[1]) / 4 for b in page["staves"]), 2),
        "systems": systems,
        "cells": strip_private(cells),
        "truth": deepscores_truth(page, staves, cells),
        "prediction": prediction_symbols(symbols, cells),
    }


def reader_vocabulary(names) -> set[str]:
    """Comparison classes the reader can output: its class names, noteheads by type."""
    return {n.split("_")[0] for n in names if ds.kind_of(n)[0] != "notehead_other_staff"}


def status_counts(labels: list[dict], truth_class, prediction_class, score_min: float) -> Counter:
    """Counts per match status over pages, with predictions below `score_min` left out."""
    from scorista.viewer import compare

    total = Counter({s: 0 for s in compare.STATUSES})
    for page in labels:
        truth = [dict(t) for t in page["truth"]]
        pred = [dict(p) for p in page["prediction"] if p["score"] >= score_min]
        compare.match(truth, pred, truth_class, prediction_class)
        total.update(compare.counts(truth, pred))
    return total


def print_counts(title: str, counts: Counter) -> None:
    print(f"{title}: " + ", ".join(f"{k} {v}" for k, v in counts.items()), flush=True)


def cmd_deepscores_pages(args) -> None:
    pages = deepscores_val_pages(Path(args.source))
    listing = [
        {"image": p["image"], "staves": [{"box": list(b)} for b in p["staves"]]} for p in pages
    ]
    Path(args.out).write_text(json.dumps(listing) + "\n")
    print(f"wrote {len(listing)} pages to {args.out}")


def cmd_deepscores(args) -> None:
    from scorista.reader.predict import Reader, Staff
    from scorista.viewer.bundle import write_bundle_v1

    pages = deepscores_val_pages(Path(args.source))
    reader = Reader(args.weights)
    vocab = reader_vocabulary(reader.names.values())
    truth_class = lambda c: c if c in vocab else None  # noqa: E731
    labels = []
    for p in pages:
        staves = [Staff.from_box(b) for b in p["staves"]]
        with Image.open(p["image"]) as im:
            symbols = reader.read_page(im, staves, args.score_min)
        labels.append(deepscores_page(p, symbols))
    print(f"{len(pages)} validation pages, {sum(len(x['truth']) for x in labels)} true symbols")
    for t in (args.score_min, SCORE_DEFAULT):
        print_counts(
            f"all validation pages, score >= {t}",
            status_counts(labels, truth_class, lambda c: c, t),
        )
    chosen = sorted(random.Random(SEED).sample(range(len(pages)), args.pages))
    out_pages = [
        {"number": n, "image": grey(Image.open(pages[i]["image"])), "labels": labels[i]}
        for n, i in enumerate(chosen, start=1)
    ]
    print("bundle pages: " + ", ".join(Path(pages[i]["image"]).name for i in chosen))
    write_bundle_v1(
        args.out,
        "DeepScoresV2 validation pages",
        "DeepScoresV2 dense, " + ", ".join(Path(pages[i]["image"]).stem for i in chosen),
        len(chosen),
        out_pages,
        reader={"name": Path(args.weights).stem, "score_min": args.score_min},
        truth_class=truth_class,
    )
    report_bundle(args.out)


# ---------------------------------------------------------------- generator renders


def rendered_page(tk, info, page_no: int, reader, score_min: float):
    """(image, labels) of one rendered page with the reader's predictions."""
    from scorista.reader.predict import Staff
    from scorista.viewer.bundle import export_page

    image, truth = export_page(tk, page_no, info)
    rows: dict = {}
    for c in truth["cells"]:
        rows.setdefault((c["system"], c["part"]), []).append(c)
    staves, staff_of = [], {}
    for key in sorted(
        rows, key=lambda k: (k[0], statistics.median(c["line_ys"][2] for c in rows[k]))
    ):
        row = rows[key]
        top = statistics.median(c["line_ys"][0] for c in row)
        bottom = statistics.median(c["line_ys"][4] for c in row)
        staff_of.update({c["id"]: len(staves) for c in row})
        staves.append(
            Staff.from_box(
                (min(c["box"][0] for c in row), top, max(c["box"][2] for c in row), bottom)
            )
        )
    cells = [{**c, "_staff": staff_of[c["id"]]} for c in truth["cells"]]
    symbols = reader.read_page(image, staves, score_min)
    labels = {
        "width": truth["width"],
        "height": truth["height"],
        "staff_space": truth["staff_space"],
        "systems": truth["systems"],
        "cells": truth["cells"],
        "truth": truth["symbols"],
        "prediction": prediction_symbols(symbols, cells),
    }
    return image, labels


def cmd_rendered(args) -> None:
    from scorista.reader.predict import Reader
    from scorista.viewer import compare
    from scorista.viewer.bundle import open_score, write_bundle_v1

    reader = Reader(args.weights)
    out_pages, names = [], []
    for spec in args.score:
        path, _, page_no = spec.rpartition(":")
        tk, info = open_score(Path(path))
        image, labels = rendered_page(tk, info, int(page_no), reader, args.score_min)
        out_pages.append({"number": len(out_pages) + 1, "image": image, "labels": labels})
        names.append(f"{info['title']}, p. {page_no}")
        print(
            f"{names[-1]}: {len(labels['truth'])} true, {len(labels['prediction'])} predicted",
            flush=True,
        )
    for t in (args.score_min, SCORE_DEFAULT):
        print_counts(
            f"bundle pages, score >= {t}",
            status_counts(
                [p["labels"] for p in out_pages],
                compare.generator_class,
                compare.deepscores_to_generator,
                t,
            ),
        )
    write_bundle_v1(
        args.out,
        "OpenScore quartets, validation renders",
        "; ".join(names),
        len(out_pages),
        out_pages,
        reader={"name": Path(args.weights).stem, "score_min": args.score_min},
        truth_class=compare.generator_class,
        prediction_class=compare.deepscores_to_generator,
    )
    report_bundle(args.out)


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
        small = full.resize(
            (round(full.width * SCAN_SCALE), round(full.height * SCAN_SCALE)),
            Image.Resampling.LANCZOS,
        )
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


def cmd_scans(args) -> None:
    from scorista.reader.predict import Reader, Staff
    from scorista.viewer.bundle import write_bundle_v1

    reader = Reader(args.weights)
    found = json.loads(Path(args.staves).read_text())
    out_pages, names = [], []
    for page in found:
        staves = [Staff.from_dict(s) for s in page["staves"]]
        systems, cells = staff_cells(staves, page["systems"], page["bars"], QUARTET_PARTS)
        with Image.open(page["image"]) as im:
            full = im.convert("L")
        k = full.width / page["width"]  # full resolution per bundle pixel
        symbols = reader.read_page(full, [s.scaled(k) for s in staves], args.score_min)
        small = full.resize((page["width"], page["height"]), Image.Resampling.LANCZOS)
        labels = {
            "width": page["width"],
            "height": page["height"],
            "staff_space": round(statistics.median(s.space() for s in staves), 2),
            "systems": systems,
            "cells": strip_private(cells),
            "truth": None,
            "prediction": prediction_symbols(symbols, cells, 1 / k),
        }
        out_pages.append({"number": len(out_pages) + 1, "image": grey(small), "labels": labels})
        p = Path(page["image"])
        names.append(f"{p.parent.name} {p.stem}")
        print(
            f"{names[-1]}: {len(staves)} staves, {len(labels['prediction'])} predicted", flush=True
        )
    write_bundle_v1(
        args.out,
        "Validation scans",
        "; ".join(names),
        len(out_pages),
        out_pages,
        reader={"name": Path(args.weights).stem, "score_min": args.score_min},
    )
    report_bundle(args.out)


# ---------------------------------------------------------------- report


def report_bundle(folder) -> None:
    """Per page and in total: symbols per layer and per status at the bundle's lowest score
    and at SCORE_DEFAULT (the app's starting threshold), and the bundle's size."""
    from scorista.viewer import compare

    folder = Path(folder)
    meta = json.loads((folder / "bundle.json").read_text())
    total = {t: Counter() for t in ("min", "default")}
    for entry in meta["pages"]:
        labels = json.loads((folder / entry["labels"]).read_text())
        truth, pred = labels["truth"] or [], labels["prediction"] or []
        line = f"{entry['image']}: {len(truth)} true, {len(pred)} predicted"
        if labels["truth"] is not None and labels["prediction"] is not None:
            for t, threshold in (("min", 0.0), ("default", SCORE_DEFAULT)):
                c = Counter({s: 0 for s in compare.STATUSES})
                for p in pred:
                    if p["score"] >= threshold:
                        c[p["status"]] += 1
                for s in truth:
                    status = s["status"]
                    if s["match"] is not None:
                        partner = next(p for p in pred if p["id"] == s["match"])
                        if partner["score"] < threshold:
                            status = "missed"
                    if status in ("missed", "not-comparable"):
                        c[status] += 1
                total[t].update(c)
        else:
            total["default"]["predicted"] += sum(p["score"] >= SCORE_DEFAULT for p in pred)
            total["min"]["predicted"] += len(pred)
        print(line)
    for t, c in total.items():
        print_counts(
            f"bundle total at {'the lowest score' if t == 'min' else f'score >= {SCORE_DEFAULT}'}",
            c,
        )
    size = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
    print(f"{folder}: {len(meta['pages'])} pages, {size / 1e6:.2f} MB")


# ---------------------------------------------------------------- command line


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m scorista.viewer.samples", description=__doc__.splitlines()[0]
    )
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("deepscores-pages", help="staves of the DeepScoresV2 validation pages")
    p.add_argument("--source", default=None)
    p.add_argument("--out", required=True)
    p = sub.add_parser("deepscores", help="bundle of DeepScoresV2 validation pages")
    p.add_argument("--source", default=None)
    p.add_argument("--pages", type=int, default=3)
    p = sub.add_parser("rendered", help="bundle of rendered validation quartet pages")
    p.add_argument("--score", action="append", required=True, help="SCORE:PAGE, repeatable")
    p = sub.add_parser("scan-staves", help="staves of scan pages from the geometry prototype")
    p.add_argument("--page", action="append", required=True, type=Path)
    p.add_argument("--out", required=True)
    p = sub.add_parser("scans", help="bundle of scan pages, prediction only")
    p.add_argument("--staves", required=True, type=Path)
    for name, sp in sub.choices.items():
        if name in ("deepscores", "rendered", "scans"):
            sp.add_argument("--weights", required=True, type=Path)
            sp.add_argument("--out", required=True, type=Path)
            sp.add_argument("--score-min", type=float, default=0.1)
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
