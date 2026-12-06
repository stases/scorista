"""Diagnostic control: undo only the recorded rotation on fixed scan_low views before inference."""

import argparse
import math
import multiprocessing as mp
import os
import sys
from pathlib import Path

import measure_layout
import numpy as np
from PIL import Image
from summarize import structural, write_tsv

from scorista.layout import counts
from scorista.layout.look import read_yolo
from scorista.pipeline import read

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "real_pages"))
import staffgeom  # noqa: E402


def undo_rotation(im, steps, estimate=False):
    if estimate:
        stats, _ = staffgeom.measure(np.asarray(im))
        degrees = stats["skew_deg"]
        if not math.isfinite(degrees):
            return im, None
    else:
        degrees = sum(s["degrees"] for s in steps if s["op"] == "Rotate")
    # Recipe degrees are clockwise. PIL degrees are anticlockwise.
    return im.rotate(degrees, Image.Resampling.BICUBIC, expand=False, fillcolor=255), degrees


def diagnose(task):
    dataset, name, row, estimate = task
    with Image.open(dataset / "images/val_scan_low" / (name + ".png")) as im:
        gray, degrees = undo_rotation(im.convert("L"), row["damaged_view"]["steps"], estimate)
    truth = counts.page_counts(read_yolo(dataset / "labels/val" / (name + ".txt"), *row["size"]))
    models = measure_layout.models
    boxes, space, flags = read.detect_layout_boxes(gray, models, lambda *_: None)
    _, result, error = measure_layout.fit_page(
        gray, boxes, name, models.names["layout"], space, flags
    )
    return dict(
        name=name,
        kind=row["kind"],
        degrees=degrees,
        error=error,
        pages=1,
        pages_exact=0,
        systems=0,
        systems_exact=0,
        rows=0,
        bars_exact=0,
    ) | structural(result, truth)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--estimate", action="store_true", help="measure tilt from the pixels")
    args = parser.parse_args()
    root = Path(os.environ["SCORISTA_DATA"])
    ds = root / "derived/layout_pages_v1"
    tasks = [
        (ds, n, r, args.estimate)
        for n, r in measure_layout.selection(ds, measure_layout.split_ids())
        if r["damaged_view"]
    ]
    with mp.Pool(8, measure_layout.init, (root / "models/layout-v1-reader-v2-a-e033", 2)) as pool:
        write_tsv(args.out, list(pool.imap(diagnose, tasks)))
