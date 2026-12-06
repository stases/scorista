"""Aggregate the page measurements. All rates are ratios of sums within a stratum."""

import argparse
import csv
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from scorista.layout import counts
from scorista.layout.labels import CLASS_ID, CLASSES
from scorista.pipeline import layout


def structural(pred, true):
    result = Counter(pages=1, systems=len(true), rows=sum(map(len, true)))
    if len(pred) == len(true):
        result["pages_exact"] = 1
        for p, t in zip(pred, true, strict=True):
            if len(p) == len(t):
                result["systems_exact"] += 1
                result["bars_exact"] += sum(a == b for a, b in zip(p, t, strict=True))
    return result


def matches(boxes, truth):
    """Greedy by score, matching the best still-unmatched same-class box at IoU >= .5."""
    reference = np.asarray(truth, dtype=float).reshape(-1, 4)
    used = np.zeros(len(reference), dtype=bool)
    for box in boxes:
        if np.all(used):
            break
        lo = np.maximum(reference[:, :2], box[:2])
        hi = np.minimum(reference[:, 2:], box[2:])
        intersection = np.prod(np.maximum(hi - lo, 0), axis=1)
        union = (
            np.prod(reference[:, 2:] - reference[:, :2], axis=1)
            + ((box[2] - box[0]) * (box[3] - box[1]))
            - intersection
        )
        iou = intersection / np.maximum(union, 1e-12)
        iou[used] = -1
        best = iou.argmax()
        if iou[best] >= 0.5:
            used[best] = True
    return int(used.sum())


def matched_staves(staves, truth):
    """One fitted staff per reference, near its centre and spanning half its width."""
    pairs = []
    for j, st in enumerate(staves):
        a, b = layout.x_range(st)
        for i, (x0, y0, x1, y1) in enumerate(truth):
            if min(b, x1) - max(a, x0) < (x1 - x0) / 2:
                continue
            d = abs(layout.middle(st, (x0 + x1) / 2) - (y0 + y1) / 2) / st["staff_space"]
            if d <= 1.5:
                pairs.append((d, j, i))
    used, found = set(), set()
    for _, j, i in sorted(pairs):
        if j not in used and i not in found:
            used.add(j)
            found.add(i)
    return len(found)


def strata(record):
    true = record["structure"]
    n = max(map(len, true), default=0)
    b = max((max(s, default=0) for s in true), default=0)
    px = record["model_space"]
    return [
        ("all", "all"),
        ("staves/system", "1-4" if n <= 4 else "5-12" if n <= 12 else "13+"),
        ("px/space", "<7" if px < 7 else "7-<8.5" if px < 8.5 else "8.5-<10" if px < 10 else "10+"),
        ("bars/system", "1-4" if b <= 4 else "5-8" if b <= 8 else "9+"),
    ]


def metrics(r):
    pred = [b for b in sorted(r["boxes"], key=lambda b: -b["score"]) if b["score"] >= 0.25]
    true, boxes = defaultdict(list), defaultdict(list)
    for cls, box in r["truth"]:
        true[CLASSES[cls]].append(box)
    for box in pred:
        boxes[box["cls"]].append(box["box"])
    detector = {
        c: Counter(labels=len(true[c]), detections=len(boxes[c]), tp=matches(boxes[c], true[c]))
        for c in CLASSES
    }
    raw = structural(
        counts.page_counts([(CLASS_ID[b["cls"]], b["box"]) for b in pred]),
        counts.page_counts(r["truth"]),
    )
    fitted = structural(r["fitted"], r["structure"])
    fitted.update(
        found=matched_staves(r["staves"], true["staff"]),
        labelled_staves=len(true["staff"]),
        fit_errors=int(bool(r.get("error"))),
        tiled=int("layout, tiles" in r["stages"]),
    )
    return detector, raw, fitted


def rate(row, num, den):
    return round(row.get(num, 0) / row[den], 6) if row[den] else ""


def write_tsv(path, rows):
    with path.open("w") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def summarize(paths, out):
    det, struct = defaultdict(Counter), defaultdict(Counter)
    for path in paths:
        with gzip.open(path, "rt") as f:
            r = json.load(f)
        detector, raw, fit = metrics(r)
        for dimension, bucket in strata(r):
            key = (r["kind"], r["view"], dimension, bucket)
            for c, v in detector.items():
                det[(*key, c)].update(v)
            for stage, v in (("boxes", raw), ("fit", fit)):
                struct[(*key, stage)].update(v)
    keys = ("kind", "view", "dimension", "bin")
    rows = []
    for key, d in sorted(det.items()):
        rows.append(
            dict(zip((*keys, "class"), key, strict=True))
            | dict(d)
            | {"precision": rate(d, "tp", "detections"), "recall": rate(d, "tp", "labels")}
        )
    write_tsv(out / "run2-detector.tsv", rows)
    rows = []
    for key, d in sorted(struct.items()):
        row = dict(zip((*keys, "stage"), key, strict=True))
        for field in (
            "pages",
            "pages_exact",
            "systems",
            "systems_exact",
            "rows",
            "bars_exact",
            "found",
            "labelled_staves",
            "fit_errors",
            "tiled",
        ):
            row[field] = (
                d[field]
                if key[-1] == "fit"
                or field not in ("found", "labelled_staves", "fit_errors", "tiled")
                else ""
            )
        for num, den, metric in (
            ("pages_exact", "pages", "systems_per_page_exact"),
            ("systems_exact", "systems", "staves_per_system_exact"),
            ("bars_exact", "rows", "bars_per_row_exact"),
            ("found", "labelled_staves", "staff_recall"),
        ):
            row[metric] = rate(d, num, den)
        rows.append(row)
    write_tsv(out / "run2-counts.tsv", rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    summarize(sorted(args.records.glob("val*/*.json.gz")), args.out)
