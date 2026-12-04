"""Tiny synthetic strip dataset in the converter's layout, for wiring tests of the trainer.

    python -m scorista.reader.train_smoke_data <out dir> [--train 200] [--val 40]

Strips are 400 px high with five staff lines at rows 160..240 (staff space 20 px). Noteheads are
filled (black) or hollow (half) ellipses on line and space positions -9..+9, with ledger lines
beyond the staff; sharps and rests are plain rectangles. Labels are exact. Most strips are 1280 px
wide, every fifth is 800 px, so narrow strips are exercised too. Not a benchmark.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

HEIGHT = 400
MIDDLE = 200  # y of the middle staff line, position 0
STEP = 10  # pixels per staff position (half a staff space)
POSITIONS = range(-9, 10)
HEAD_W, HEAD_H = 24, 18
TYPES = ("black", "half")
OTHER = {"accidentalSharp": (12, 34), "restQuarter": (14, 40)}  # name: (w, h)
DS_NAME = {"black": "noteheadBlack", "half": "noteheadHalf"}


def class_tables() -> tuple[dict[int, str], dict[int, str], list[dict]]:
    """Names of the `classes` and `positions` label sets and positions/meta.json rows."""
    classes = {}
    for t in TYPES:
        classes[len(classes)] = f"{DS_NAME[t]}OnLine"
        classes[len(classes)] = f"{DS_NAME[t]}InSpace"
    for name in OTHER:
        classes[len(classes)] = name
    meta = []
    for t in TYPES:
        for p in POSITIONS:
            name = f"{DS_NAME[t]}_p{p:+03d}"
            meta.append(
                {"id": len(meta), "name": name, "kind": "notehead", "type": t, "position": p}
            )
    for name in OTHER:
        meta.append(
            {"id": len(meta), "name": name, "kind": "other", "type": None, "position": None}
        )
    return classes, {m["id"]: m["name"] for m in meta}, meta


def draw_strip(rng: random.Random, width: int):
    """One strip image and its symbols as (kind, type or name, position, x1, y1, x2, y2)."""
    im = Image.new("L", (width, HEIGHT), 255)
    d = ImageDraw.Draw(im)
    for k in range(-2, 3):
        y = MIDDLE + 2 * STEP * k
        d.line([(0, y), (width - 1, y)], fill=0, width=2)
    symbols = []
    x = 30
    while x < width - 40:
        if rng.random() < 0.8:
            t, p = rng.choice(TYPES), rng.choice(POSITIONS)
            cy = MIDDLE - STEP * p
            box = (x, cy - HEAD_H // 2, x + HEAD_W, cy + HEAD_H // 2)
            if t == "black":
                d.ellipse(box, fill=0)
            else:
                d.ellipse(box, outline=0, width=3)
            for lp in range(6, abs(p) + 1, 2):  # ledger lines at |position| 6, 8, ...
                ly = MIDDLE - STEP * lp * (1 if p > 0 else -1)
                d.line([(x - 5, ly), (x + HEAD_W + 5, ly)], fill=0, width=2)
            symbols.append(("notehead", t, p, *box))
            x += HEAD_W + rng.randint(6, 20)
        else:
            name = rng.choice(list(OTHER))
            w, h = OTHER[name]
            cy = MIDDLE + rng.randint(-30, 30)
            box = (x, cy - h // 2, x + w, cy + h // 2)
            d.rectangle(box, fill=0 if name == "restQuarter" else 90)
            symbols.append(("other", name, None, *box))
            x += w + rng.randint(6, 20)
    return im, symbols


def yolo_line(cls: int, box, width: int) -> str:
    x1, y1, x2, y2 = box
    return (
        f"{cls} {(x1 + x2) / 2 / width:.6f} {(y1 + y2) / 2 / HEIGHT:.6f} "
        f"{(x2 - x1) / width:.6f} {(y2 - y1) / HEIGHT:.6f}"
    )


def build(out: Path, n_train: int = 200, n_val: int = 40, seed: int = 0) -> None:
    """Write the dataset into a fresh staging folder next to `out`, then rename it to `out`.

    An existing `out` is refused, so a smaller rerun cannot leave stale strips behind.
    """
    if out.exists():
        raise FileExistsError(f"{out} exists; remove it or choose another folder")
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = out.parent / f".{out.name}.tmp-{os.getpid()}"
    try:
        _write(stage, out, n_train, n_val, seed)
        stage.rename(out)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def _write(out: Path, final: Path, n_train: int, n_val: int, seed: int) -> None:
    classes, positions, meta = class_tables()
    cls_id = {v: k for k, v in classes.items()}
    pos_id = {v: k for k, v in positions.items()}
    rng = random.Random(seed)
    counts = {}
    for label_set, names in (("classes", classes), ("positions", positions)):
        (out / label_set).mkdir(parents=True)
        spec = (
            f"path: {final / label_set}\ntrain: images/train\nval: images/val\nnames:\n"
            + "".join(f"  {k}: {v}\n" for k, v in names.items())
        )
        (out / label_set / "data.yaml").write_text(spec)
    (out / "positions" / "meta.json").write_text(json.dumps({"classes": meta}, indent=1))

    for split, n in (("train", n_train), ("val", n_val)):
        for ls in ("classes", "positions"):
            for sub in ("images", "labels"):
                (out / ls / sub / split).mkdir(parents=True)
        boxes = 0
        for i in range(n):
            width = 800 if i % 5 == 4 else 1280
            im, symbols = draw_strip(rng, width)
            stem = f"smoke_{split}_{i:04d}"
            img = out / "classes" / "images" / split / f"{stem}.png"
            im.save(img)
            os.link(img, out / "positions" / "images" / split / f"{stem}.png")
            cls_lines, pos_lines = [], []
            for kind, what, p, *box in symbols:
                if kind == "notehead":
                    variant = "OnLine" if p % 2 == 0 else "InSpace"
                    cls_lines.append(yolo_line(cls_id[f"{DS_NAME[what]}{variant}"], box, width))
                    pos_lines.append(yolo_line(pos_id[f"{DS_NAME[what]}_p{p:+03d}"], box, width))
                else:
                    cls_lines.append(yolo_line(cls_id[what], box, width))
                    pos_lines.append(yolo_line(pos_id[what], box, width))
            for ls, lines in (("classes", cls_lines), ("positions", pos_lines)):
                (out / ls / "labels" / split / f"{stem}.txt").write_text("\n".join(lines) + "\n")
            boxes += len(symbols)
        counts[split] = {"strips": n, "boxes": boxes}
    report = {"dataset": "synthetic smoke strips", "seed": seed, "splits": counts}
    (out / "REPORT.json").write_text(json.dumps(report, indent=2))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--train", type=int, default=200)
    ap.add_argument("--val", type=int, default=40)
    a = ap.parse_args(argv)
    build(a.out, a.train, a.val)
    print(json.loads((a.out / "REPORT.json").read_text()))


if __name__ == "__main__":
    main()
