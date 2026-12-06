"""Measure geometry alone by running the same fitter with the labelled boxes and nominal scale."""

import argparse
import multiprocessing as mp
import os
from pathlib import Path

import numpy as np
from measure_layout import VIEWS, fit_page, selection, split_ids
from PIL import Image
from summarize import structural, write_tsv

from scorista.layout import counts
from scorista.layout.labels import CLASSES
from scorista.layout.look import read_yolo


def fit(task):
    dataset, name, row, view = task
    with Image.open(dataset / "images" / view / (name + ".png")) as im:
        gray = np.asarray(im.convert("L"))
    labels = read_yolo(dataset / "labels" / view / (name + ".txt"), *gray.shape[::-1])
    truth = counts.page_counts(read_yolo(dataset / "labels/val" / (name + ".txt"), *row["size"]))
    boxes = [{"cls": CLASSES[c], "box": b, "score": 1.0} for c, b in labels]
    space = row["staff_space"]
    if view.startswith("val_inked"):
        steps = row["print_views"][view]["scan"]["steps"]
        space = next(s["target_staff_space"] for s in steps if s["op"] == "Scale")
    _, result, error = fit_page(gray, boxes, name, "truth", space)
    return dict(
        name=name,
        kind=row["kind"],
        view=view,
        error=error,
        bars_exact=0,
        rows=0,
        systems_exact=0,
        systems=0,
    ) | dict(structural(result, truth))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    dataset = Path(os.environ["SCORISTA_DATA"]) / "derived/layout_pages_v1"
    tasks = [
        (dataset, name, row, v)
        for name, row in selection(dataset, split_ids())
        for v in VIEWS
        if v != "val_scan_low" or row["damaged_view"]
    ]
    with mp.Pool(args.workers) as pool:
        rows = list(pool.imap(fit, tasks))
    for row in rows:
        row.setdefault("pages_exact", 0)
    write_tsv(args.out, rows)
