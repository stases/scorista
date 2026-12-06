"""Measure the app layout and its detector on fixed v1 views without reading source scores."""

import argparse
import csv
import gzip
import json
import multiprocessing as mp
import os
import subprocess
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

from scorista import infer
from scorista.layout import counts, predict
from scorista.layout.look import read_yolo
from scorista.pipeline import layout, read
from scorista.pipeline.staves import ink_mask

SPLIT_COMMIT = "97028dcb1683e2cbf413e21eb259c73dab6ae742"
TABLES = {"quartet": "quartets", "song": "songs", "orchestra": "orchestra"}
VIEWS = ("val", "val_scan_low", "val_inked_full", "val_inked_low")
ALLOWED = {"render_train", "render_validation"}


def split_ids():
    result = {}
    for kind, table in TABLES.items():
        data = subprocess.check_output(["git", "show", f"{SPLIT_COMMIT}:splits/{table}.tsv"])
        result[kind] = {
            r["score_id"]: r["split"]
            for r in csv.DictReader(data.decode().splitlines(), delimiter="\t")
        }
    return result


def selection(dataset, splits):
    pages = json.loads((dataset / "meta.json").read_text())["pages"]
    allowed = []
    for name, row in sorted(pages.items()):
        if row["split"] != "val":
            continue
        sid = Path(row["score"]).stem
        if splits[row["kind"]].get(sid) not in ALLOWED:
            continue
        if Path(name).name != name or not name.startswith(
            row["kind"] + "_" + sid.replace(" ", "_") + "_k"
        ):
            raise ValueError(f"page ID does not match score ID: {name}")
        allowed.append((name, row))
    return allowed


def audit(dataset, splits):
    groups = {}
    overlap = {}
    with (dataset / "scores.tsv").open() as f:
        for r in csv.DictReader(f, delimiter="\t"):
            n = int(r["pages_rendered"])
            if not n:
                continue
            sid = Path(r["score"]).stem
            pin = splits[r["kind"]][sid]
            key = "/".join([r["kind"], r["split"], pin])
            d = groups.setdefault(key, {"pages": 0, "scores": 0})
            d["pages"] += n
            d["scores"] += 1
            if r["split"] == "train" and pin != "render_train":
                overlap.setdefault(key, []).append(sid)
    return {"by_split": groups, "training_overlap_ids": {k: sorted(v) for k, v in overlap.items()}}


def generator_coverage(root, splits):
    """Count complete full-score renders in the published checks, intersecting score IDs only."""
    base = root / "tmp/v3"
    manifests = {
        "quartet": [root / "rendered/m1-quartets-v2", base / "gen-lead/quartets-failed"],
        "song": [base / "generator-check/songs400"],
        "orchestra": [base / "generator-check/orchestra86"],
    }
    with (root / "derived/layout_pages_v1/scores.tsv").open() as f:
        used = {
            (r["kind"], Path(r["score"]).stem)
            for r in csv.DictReader(f, delimiter="\t")
            if int(r["pages_rendered"])
        }
    result = {}
    for kind, folders in manifests.items():
        scores = Counter()
        for folder in folders:
            with (folder / "manifest.jsonl").open() as records:
                for line in records:
                    row = json.loads(line)
                    sid = row["score"]
                    if splits[kind].get(sid) in ALLOWED and row.get("done"):
                        scores[sid] += row["pages"]
        result[kind] = dict(
            pages=sum(scores.values()),
            scores=len(scores),
            used_in_v1=sum((kind, sid) in used for sid in scores),
        )
    return result


def init(folder, threads):
    global models
    models = infer.load(folder, threads=threads, provider="cpu")


def fit_page(gray, boxes, name, producer, space, flags=()):
    """Preserve the deployed fitter and count a failed page against its entire reference."""
    error = None
    try:
        fitted = layout.build_layout(
            ink_mask(np.asarray(gray)),
            boxes,
            name,
            layout.producer(producer),
            space,
            flags,
        )
    except (ValueError, IndexError) as exc:
        # Keep the page in every denominator if the deployed fit fails.
        fitted = {"systems": [], "cells": []}
        error = f"{type(exc).__name__}: {exc}"
    by_staff = Counter(c["staff"] for c in fitted["cells"])
    systems = [[by_staff[st["id"]] for st in s["staves"]] for s in fitted["systems"]]
    return fitted, systems, error


def measure(task):
    dataset, out, name, row, view = task
    dest = out / view / (name + ".json.gz")
    with Image.open(dataset / "images" / view / (name + ".png")) as source:
        gray = source.convert("L")
    truth = read_yolo(dataset / "labels" / view / (name + ".txt"), *gray.size)
    clean = read_yolo(dataset / "labels/val" / (name + ".txt"), *row["size"])
    stages = []
    boxes, space, flags = read.detect_layout_boxes(
        gray, models, lambda stage, *_: stages.append(stage)
    )
    fitted, systems, error = fit_page(gray, boxes, name, models.names["layout"], space, flags)
    staves = [st for s in fitted["systems"] for st in s["staves"]]
    recorded = row["staff_space"]
    if view.startswith("val_inked"):
        steps = row["print_views"][view]["scan"]["steps"]
        recorded = next(s["target_staff_space"] for s in steps if s["op"] == "Scale")
    result = dict(
        name=name,
        score=Path(row["score"]).stem,
        kind=row["kind"],
        view=view,
        size=gray.size,
        model_space=recorded * predict.scale_for(*gray.size, space) if space else 0,
        stages=stages,
        error=error,
        truth=truth,
        structure=counts.page_counts(clean),
        boxes=boxes,
        fitted=systems,
        staves=staves,
        flags=fitted.get("flags", []),
        system_flags=[s.get("flags", []) for s in fitted["systems"]],
        barlines=[[b["crossings"] for b in s["barlines"]] for s in fitted["systems"]],
    )
    with gzip.open(dest.with_suffix(".tmp"), "wt") as f:
        json.dump(result, f, separators=(",", ":"))
    dest.with_suffix(".tmp").replace(dest)
    return name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--views", nargs="+", choices=VIEWS, default=VIEWS)
    parser.add_argument(
        "--inventory", action="store_true", help="write the v1 audit and generator coverage only"
    )
    args = parser.parse_args()
    root = Path(os.environ["SCORISTA_DATA"])
    ds = root / "derived/layout_pages_v1"
    splits = split_ids()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.inventory:
        inventory = audit(ds, splits) | {"generator": generator_coverage(root, splits)}
        (args.out / "inventory.json").write_text(json.dumps(inventory, indent=2))
        return
    tasks = []
    selected = selection(ds, splits)
    for view in args.views:
        (args.out / view).mkdir(exist_ok=True)
        for name, row in selected:
            if view == "val_scan_low" and not row["damaged_view"]:
                continue
            if not (args.out / view / (name + ".json.gz")).exists():
                tasks.append((ds, args.out, name, row, view))
    if not tasks:
        return
    with mp.Pool(
        args.workers, init, (root / "models/layout-v1-reader-v2-a-e033", args.threads)
    ) as pool:
        for i, _ in enumerate(pool.imap_unordered(measure, tasks), 1):
            if i % 25 == 0:
                print(f"{i}/{len(tasks)}", flush=True)


if __name__ == "__main__":
    main()
