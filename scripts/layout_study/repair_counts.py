"""Measure cumulative repairs with one fixed detector cache shared by the fit ablations."""

import argparse
import csv
import gzip
import importlib
import json
import math
import multiprocessing as mp
import os
import re
import subprocess
import sys
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import cv2
import measure_layout as study
import numpy as np
from PIL import Image
from real_check import realguard
from summarize import structural

from scorista.formats.validate import _check_layout
from scorista.layout import counts
from scorista.layout.look import read_yolo
from scorista.pipeline import layout, read, straighten
from scorista.pipeline.staves import ink_mask

ROOT = Path(os.environ["SCORISTA_DATA"])
DS = ROOT / "derived/layout_pages_v1"


def inputs():
    splits = {}
    for kind, table in study.TABLES.items():
        data = subprocess.check_output(
            [
                "git",
                "grep",
                "-h",
                "-E",
                "^[^\t]+\t(render_validation|render_train)\t",
                study.SPLIT_COMMIT,
                "--",
                f"splits/{table}.tsv",
            ],
            text=True,
        )
        splits[kind] = dict(row[:2] for row in csv.reader(data.splitlines(), delimiter="\t"))
    tasks = [
        (r["kind"], v, name, r["short_staves"])
        for name, r in study.selection(DS, splits)
        for v in study.VIEWS
    ]
    manifest = realguard.manifest(ROOT)
    if len(tasks) != 1200 or len(manifest) != 70:
        raise ValueError("the fixed cohort is incomplete")
    return tasks + [("real", "real", k, 0) for k in sorted(manifest)]


def init(output, mode, cache):
    global out, phase, cached, baseline, pages
    cv2.setNumThreads(1)
    out, phase, cached = output, mode, cache
    sys.path.insert(0, str(out / "base/src/scorista"))
    baseline = importlib.import_module("pipeline.read")
    pages = realguard.manifest(ROOT)
    study.init(ROOT / "models/layout-v1-reader-v2-a-e033", 1)


def outcome(build, ink, boxes, name, space, flags, truth, degrees=0, size=None, fit_size=None):
    try:
        kwargs = (
            {"to_page": straighten.inverse_map(degrees, size, fit_size)}
            if degrees and build is layout.build_layout
            else {}
        )
        fit = build(ink, boxes, name, layout.producer("layout"), space, flags, **kwargs)
        level_errors = []
        if degrees:
            _check_layout(fit, name, level_errors, fit_size)
            straighten.restore(fit, degrees, size, fit_size)
        cells = Counter(c["staff"] for c in fit["cells"])
        result = [[cells[s["id"]] for s in sys["staves"]] for sys in fit["systems"]]
        flags = fit.get("flags", []) + [f for s in fit["systems"] for f in s.get("flags", [])]
        problems = []
        if size:
            _check_layout(fit, name, problems, size)
        centers = [
            [layout.middle(st, sum(layout.x_range(st)) / 2), st["staff_space"]]
            for sys in fit["systems"]
            for st in sys["staves"]
        ]
        return dict(
            structural(result, truth),
            fitted=result,
            flags=flags,
            centers=centers,
            geometry_errors=problems,
            valid_before_restore=bool(degrees and not level_errors),
        )
    except (ValueError, IndexError) as exc:
        return dict(structural([], truth), error=f"{type(exc).__name__}: {exc}")


def short_indices(name):
    """Check all five labelled line heights on the undamaged render, independently of the fit."""
    with Image.open(DS / "images/val" / (name + ".png")) as im:
        ink = ink_mask(np.asarray(im.convert("L")))
        labels = read_yolo(DS / "labels/val" / (name + ".txt"), *im.size)
    boxes = sorted((b for cls, b in labels if cls == 1), key=lambda b: b[1] + b[3])
    short = []
    for i, (x0, y0, x1, y1) in enumerate(boxes):
        space = (y1 - y0) / 4
        votes = []
        for y in np.linspace(y0, y1, 5):
            band = ink[
                max(0, round(y - 0.25 * space)) : round(y + 0.25 * space) + 1,
                math.ceil(x0) : math.floor(x1),
            ]
            votes.append(band.any(axis=0).mean() > 0.6)
        if sum(votes) == 1:
            short.append(i)
    return short


def peer_counts(row, short, space):
    truth = [n for system in row["truth"] for n in system]
    target = row["row_y"]
    if len(target) != len(truth):
        raise ValueError(f"{row['name']}: labelled staff rows do not align")
    for stage in ("repeats", "percussion"):
        fitted = row[stage]
        bars = [n for system in fitted.get("fitted", []) for n in system]
        pairs = sorted(
            (abs(c - y) / space, i, j)
            for i, (c, space) in enumerate(fitted.get("centers", []))
            for j, y in enumerate(target)
            if abs(c - y) < 1.5 * space
        )
        used, matched = set(), {}
        for _, i, j in pairs:
            if i not in used and j not in matched:
                used.add(i)
                matched[j] = bars[i]
        peers = [j for j in range(len(target)) if j not in short]
        flags = [
            float(m[1])
            for f in fitted.get("flags", [])
            if (m := re.match(r"one-line staff at \(-?\d+, (-?\d+)\)", f))
        ]
        hits = {
            min(range(len(target)), key=lambda j: abs(target[j] - y))
            for y in flags
            if min(abs(t - y) for t in target) <= 1.5 * space
        }
        fitted["unsupported_flagged"] = len(hits & set(short))
        fitted["peer_rows"] = len(peers)
        fitted["peer_exact"] = sum(matched.get(j) == truth[j] for j in peers)


def measure(task):
    kind, view, key, n_short = task
    if kind == "real":
        p = pages[key]
        name = f"{p.work}_p{p.page:03d}"
        gray = realguard.read_real(p.full, pages, lambda f: Image.open(f).convert("L"))
        truth = realguard.read_real(p.xml, pages, counts.musicxml_counts)
    else:
        name = key
        with Image.open(DS / "images" / view / (name + ".png")) as im:
            gray = im.convert("L")
        # Only the order and counts of labelled rows matter here.
        truth = counts.page_counts(read_yolo(DS / "labels/val" / (name + ".txt"), 1000, 1000))
    path = Path(view) / (name + ".json.gz")
    row = dict(kind=kind, view=view, name=name, truth=truth)
    if phase == "cache":
        models = study.models
        boxes, space, flags = baseline.detect_layout_boxes(gray, models, lambda *_: None)
        row["before"] = outcome(
            baseline.build_layout,
            ink_mask(np.asarray(gray)),
            boxes,
            name,
            space,
            flags,
            truth,
            size=gray.size,
        )
        degrees = straighten.angle(gray)
        fit = (
            gray.rotate(degrees, Image.Resampling.BICUBIC, expand=True, fillcolor=255)
            if degrees
            else gray
        )
        boxes, space, flags = read.detect_layout_boxes(fit, models, lambda *_: None)
        row.update(degrees=degrees, boxes=boxes, space=space, flags=flags)
        row["rotation"] = outcome(
            baseline.build_layout,
            ink_mask(np.asarray(fit)),
            boxes,
            name,
            space,
            flags,
            truth,
            degrees,
            gray.size,
            fit.size,
        )
    else:
        with gzip.open(cached / path, "rt") as f:
            data = json.load(f)
        degrees = straighten.angle(gray)
        row.update(before=data["before"], rotation=data["rotation"], degrees=degrees)
        fit = (
            gray.rotate(degrees, Image.Resampling.BICUBIC, expand=True, fillcolor=255)
            if degrees
            else gray
        )
        ink = ink_mask(np.asarray(fit))
        if degrees != data["degrees"]:
            data["boxes"], data["space"], data["flags"] = read.detect_layout_boxes(
                fit, study.models, lambda *_: None
            )
        if degrees or degrees != data["degrees"]:
            row["rotation"] = outcome(
                baseline.build_layout,
                ink,
                data["boxes"],
                name,
                data["space"],
                data["flags"],
                truth,
                degrees,
                gray.size,
                fit.size,
            )
        # If a disabled rule returned empty for every call, enabling it cannot
        # change this page. Its previous measurement is then also the next arm.
        hooks = ("voice_over_piano", "opening_from_boxes", "single_lines")
        stages = ("windows", "grouping", "repeats", "percussion")
        triggered = set(hooks)
        for i, stage in enumerate(stages):
            if i and hooks[i - 1] not in triggered:
                row[stage] = row[stages[i - 1]]
                continue
            triggered.clear()
            with ExitStack() as stack:
                for hook in hooks[i:]:
                    actual = getattr(layout, hook)

                    def disabled(*args, call=actual, name=hook):
                        if call(*args):
                            triggered.add(name)
                        return []

                    stack.enter_context(patch.object(layout, hook, disabled))
                row[stage] = outcome(
                    layout.build_layout,
                    ink,
                    data["boxes"],
                    name,
                    data["space"],
                    data["flags"],
                    truth,
                    degrees,
                    gray.size,
                    fit.size,
                )
        if kind == "orchestra":
            labels = read_yolo(DS / "labels" / view / (name + ".txt"), *gray.size)
            row["row_y"] = sorted((b[1] + b[3]) / 2 for cls, b in labels if cls == 1)
        if n_short:
            short = short_indices(name)
            if len(short) != n_short:
                raise ValueError(f"{name}: line count disagrees with generator metadata")
            row["short_indices"] = short
            peer_counts(row, short, data["space"])
    with gzip.open(out / path, "wt") as f:
        json.dump(row, f)
    return name


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("mode", choices=["cache", "fit"])
    ap.add_argument("cache", type=Path, nargs="?")
    args = ap.parse_args()
    tasks = inputs()
    for v in {v for _, v, _, _ in tasks}:
        (args.out / v).mkdir()
    with mp.Pool(12, init, (args.out, args.mode, args.cache)) as pool:
        for i, _ in enumerate(pool.imap_unordered(measure, tasks), 1):
            if i % 50 == 0:
                print(i, "/", len(tasks), flush=True)
