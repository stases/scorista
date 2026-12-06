"""Paired fitted bar counts on full-resolution guarded scans, with and without straightening."""

import argparse
import json
import multiprocessing as mp
import os
from pathlib import Path

import measure_layout
from deskew import undo_rotation
from PIL import Image
from real_check import realguard
from summarize import structural

from scorista.layout import counts
from scorista.pipeline import read


def compare(task):
    key, manifest = task
    p = manifest[key]
    original = realguard.read_real(p.full, manifest, lambda file: Image.open(file).convert("L"))
    true = realguard.read_real(p.xml, manifest, counts.musicxml_counts)
    upright, angle = undo_rotation(original, [], estimate=True)
    models = measure_layout.models
    result = {"work": key[0], "page": key[1], "degrees": angle}
    for mode, gray in (("app", original), ("straightened", upright)):
        boxes, space, flags = read.detect_layout_boxes(gray, models, lambda *_: None)
        _, fit, error = measure_layout.fit_page(
            gray, boxes, "real", models.names["layout"], space, flags
        )
        result[mode] = {"error": error, **structural(fit, true)}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    root = Path(os.environ["SCORISTA_DATA"])
    pages = realguard.manifest(root)
    if len(pages) != 70:
        raise ValueError("the real validation manifest must contain 70 pages")
    with mp.Pool(8, measure_layout.init, (root / "models/layout-v1-reader-v2-a-e033", 2)) as pool:
        args.out.write_text(json.dumps(list(pool.imap(compare, ((k, pages) for k in pages)))))
