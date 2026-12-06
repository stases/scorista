"""Reproduce the training-time count check on the model export and guarded real validation set."""

import argparse
import csv
import json
import math
import os
import sys
from pathlib import Path

import cv2
import numpy as np

from scorista import infer
from scorista.infer.decode import nms_rows
from scorista.layout import counts, predict

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scan_look"))
import realguard  # noqa: E402


def detect(models, images, max_det):
    """Use the trainer's batch padding with the exported batch-one graph."""
    h, w = (32 * math.ceil(max(im.shape[d] for im in images) / 32) for d in (0, 1))
    for image in images:
        batch = np.full((1, h, w, 3), predict.PAD_VALUE, dtype=np.uint8)
        batch[0, : image.shape[0], : image.shape[1]] = image[:, :, None]
        (pred,) = models.layout.run(None, {"images": infer.to_input(batch)})
        rows = nms_rows(pred, 0.25, 0.7, max_det)[0]
        yield counts.page_counts([(int(r[5]), r[:4]) for r in rows])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    root = Path(os.environ["SCORISTA_DATA"])
    manifest = realguard.manifest(root)
    with realguard.pinned(root / "real_pages/validation/pages.tsv").open() as f:
        spaces = {
            (r["work"], int(r["pdf_page"])): float(r["staff_space_px"])
            for r in csv.DictReader(f, delimiter="\t")
        }
    if len(manifest) != 70 or set(spaces) != set(manifest):
        raise ValueError("the expected 70 validation pages differ from the manifest")
    rep = json.loads((root / "derived/layout_pages_v1/REPORT.json").read_text())
    max_det = 100 * math.ceil(
        1.5 * max(rep[s]["max_boxes_per_page"] for s in ("train", "val")) / 100
    )
    models = infer.load(root / "models/layout-v1-reader-v2-a-e033", provider="cpu")
    pages = list(manifest.items())
    records = []
    for i in range(0, len(pages), 4):
        chunk = pages[i : i + 4]
        images, truths = [], []
        for key, page in chunk:
            gray = realguard.read_real(
                page.full, manifest, lambda p: cv2.imread(p, cv2.IMREAD_GRAYSCALE)
            )
            height, width = gray.shape
            k = 9 / spaces[key]
            images.append(
                cv2.resize(
                    gray, (round(width * k), round(height * k)), interpolation=cv2.INTER_AREA
                )
            )
            truths.append(realguard.read_real(page.xml, manifest, counts.musicxml_counts))
        for (key, _), pred, truth in zip(
            chunk, detect(models, images, max_det), truths, strict=True
        ):
            records.append(dict(work=key[0], page=key[1], pred=pred, truth=truth))
    scores = counts.count_scores([r["pred"] for r in records], [r["truth"] for r in records])
    args.out.write_text(json.dumps({"scores": scores, "pages": records}))
    print(scores, flush=True)


if __name__ == "__main__":
    main()
