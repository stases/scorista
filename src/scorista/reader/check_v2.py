"""Look at and time the second reader's training strips (strips_v2), without training.

    python -m scorista.reader.check_v2 sheets --set m1-quartets-v1 --out DIR [--n 48] [--ignored 12]
    python -m scorista.reader.check_v2 throughput --set m1-quartets-v1 --workers 1 4 8 12

`sheets` draws the first strips of training epoch 0 (as the loader makes them) into contact
sheets of four strips each: `train_NN.png` with every target box and a short class name
(noteheads by type letter and staff position, `b+3` for notehead.black_p+03), and
`ignored_NN.png` with the ignore regions filled red and the targets thin grey, for strips that
have ignore regions. It also writes `labels.json`: per preset the ignore counts, the share of
target boxes without dark pixels, and how far each notehead's box centre lies from the row of
its staff position (rows are fixed: the middle line at row 208 of the padded strip, 10 px per
step), which is the check that positions survive the damage.

`throughput` times the training dataset (Ultralytics transforms and collation included) in a
torch DataLoader with each number of workers, for `--batches` batches of `--batch` strips.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from scorista.reader import strips_v2 as sv
from scorista.reader.diagnostics import GROUPS_V2, group_of

MIDDLE_ROW = sv.INPUT_HEIGHT // 2  # 208: the middle staff line of a padded strip
STEP = sv.PARAMS.staff_space / 2  # px per staff position
COLOURS = {
    "noteheads": (220, 0, 0),
    "stems": (0, 110, 220),
    "beams": (0, 150, 150),
    "flags": (150, 90, 0),
    "accidentals": (140, 0, 200),
    "clefs": (0, 140, 0),
    "rests": (230, 120, 0),
    "dots": (200, 0, 150),
    "curves": (90, 90, 255),
    "ledgers": (120, 120, 120),
    "time_signatures": (0, 100, 0),
    "hairpins": (160, 60, 60),
    "articulations_ornaments": (255, 0, 255),
    "other": (100, 100, 0),
}


def short(name: str) -> str:
    if name.startswith("notehead."):
        kind, _, pos = name.partition("_")
        letter = {"black": "b", "half": "h", "whole": "w", "doublewhole": "W"}.get(
            kind.split(".")[1], kind.split(".")[1][:2]
        )
        letter += "s" if kind.endswith(".small") else ""
        return letter + (pos[1:].lstrip("+0") or "0" if pos.startswith("p") else pos[:2])
    return name.replace("accidental.", "").replace("artic.", "")[:8]


def draw(strip: sv.Strip, caption: str, ignored: bool) -> Image.Image:
    im = Image.fromarray(strip.image).convert("RGB")
    d = ImageDraw.Draw(im, "RGBA")
    if ignored:
        for b in strip.ignore:
            d.rectangle(b, fill=(255, 0, 0, 70), outline=(255, 0, 0, 255))
        for _, b in strip.targets:
            d.rectangle(b, outline=(140, 140, 140, 255))
    else:
        for name, b in strip.targets:
            c = COLOURS[group_of(name, GROUPS_V2)]
            d.rectangle(b, outline=(*c, 255))
            if name not in ("stem", "beam", "ledger", "curve"):
                d.text((b[0], b[1] - 10), short(name), fill=(*c, 255))
    d.text((4, 2), caption, fill=(0, 0, 0, 255))
    return im


def sheet(images: list[Image.Image]) -> Image.Image:
    out = Image.new("RGB", (sv.INPUT_WIDTH, sum(i.height + 6 for i in images)), "white")
    y = 0
    for im in images:
        out.paste(im, (0, y))
        y += im.height + 6
    return out


def training_strips(set_folder: Path, n: int, workers: int):
    """The first `n` strips of training epoch 0, as the loader draws them."""
    from scorista.reader.train_v2 import SEED, ReaderV2Task, strips_of

    task = ReaderV2Task()
    per_page = strips_of(sv.set_pages(set_folder, "train"), "train", workers)
    flat, pages, offset = [], [], 0
    for strips in per_page:
        pages.append(list(range(offset, offset + len(strips))))
        flat += strips
        offset += len(strips)
    order = sv.epoch_order([pages], [1.0], SEED, 0)
    cache = {}
    for slot, i in enumerate(order[:n]):
        ref = flat[i]
        rng = np.random.default_rng([SEED, 0, slot])
        preset = sv.draw_preset(rng, task.mix)
        if ref.page not in cache:
            cache = {ref.page: sv.Page.load(ref.page)}
        yield slot, ref, preset, sv.make_strip(cache[ref.page], ref, preset, rng)


def sheets(set_folder: Path, out: Path, n: int, n_ignored: int, scan: int, workers: int) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    sv.widen_texture_cache()
    shown, ignored = [], []
    stats = defaultdict(Counter)
    offsets = defaultdict(list)
    for slot, ref, preset, s in training_strips(set_folder, scan, workers):
        caption = (
            f"slot {slot} {preset} {'/'.join(Path(ref.page).parts[-4:])} {ref.staff}:{ref.piece}"
        )
        stats[preset]["strips"] += 1
        stats[preset].update(s.counts)
        for name, (x0, y0, x1, y1) in s.targets:
            ink = (s.image[int(y0) : int(np.ceil(y1)), int(x0) : int(np.ceil(x1))] < 128).any()
            stats[preset]["targets_without_dark_pixels"] += not ink
            if name.startswith("notehead.") and "_p" in name:
                p = int(name.split("_p")[1])
                offsets[preset].append((y0 + y1) / 2 - (MIDDLE_ROW - STEP * p))
        if len(shown) < n:
            shown.append(draw(s, caption, False))
        if len(ignored) < n_ignored and s.ignore:
            ignored.append(draw(s, caption + f" ignored {len(s.ignore)}", True))
    for k in range(0, len(shown), 4):
        sheet(shown[k : k + 4]).save(out / f"train_{k // 4:02d}.png")
    for k in range(0, len(ignored), 4):
        sheet(ignored[k : k + 4]).save(out / f"ignored_{k // 4:02d}.png")
    report = {"strips_scanned": scan, "per_preset": {}}
    for preset, c in stats.items():
        o = np.abs(np.array(offsets[preset]))
        report["per_preset"][preset] = {
            **c,
            "notehead_centre_offset_px": {
                "n": int(len(o)),
                "median": float(np.median(o)) if len(o) else None,
                "p99": float(np.percentile(o, 99)) if len(o) else None,
                "max": float(o.max()) if len(o) else None,
                "over_half_step": int((o > STEP / 2).sum()),
            },
        }
    (out / "labels.json").write_text(json.dumps(report, indent=1))
    return report


def enlarge_pages(k: float) -> None:
    """Make Page.load return every page enlarged k times (pixels, layout and marks), to time
    the loader at a higher render resolution than the set's."""
    import cv2

    from scorista.cells import map_stage_data

    load = sv.Page.load.__func__

    def enlarged(cls, folder):
        p = load(cls, folder)
        gray = cv2.resize(p.gray, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
        layout, symbols = map_stage_data(p.layout, p.symbols, lambda xy: np.asarray(xy) * k)
        return cls(p.folder, gray, layout, symbols)

    sv.Page.load = classmethod(enlarged)


def throughput(set_folder: Path, worker_counts: list[int], batches: int, batch: int) -> dict:
    import torch
    from ultralytics.cfg import get_cfg

    from scorista.reader.train_v2 import AUGMENT, ReaderV2Task, v2_classes

    task = ReaderV2Task(sets=[(set_folder.name, 1.0)])
    task.describe_data(set_folder)
    ns = v2_classes(task)
    hyp = get_cfg(overrides={**AUGMENT, "imgsz": sv.INPUT_WIDTH})
    data = {"names": dict(enumerate(sv.CLASSES)), "nc": len(sv.CLASSES), "channels": 3}
    out = {}
    for w in worker_counts:
        ds = ns.RenderedStrips(
            task.train, None, data=data, imgsz=sv.INPUT_WIDTH, batch_size=batch, augment=True,
            hyp=hyp, rect=True, cache=None, stride=32, pad=0.0, prefix="train: ",
        )  # fmt: skip
        sampler = torch.utils.data.BatchSampler(ns.MixSampler(lambda: 0), batch, drop_last=True)
        loader = torch.utils.data.DataLoader(
            ds, batch_sampler=sampler, num_workers=w, collate_fn=ds.collate_fn, prefetch_factor=4
        )
        it = iter(loader)
        for _ in range(4 * w):  # start every worker and fill its texture cache
            next(it)
        t0 = time.perf_counter()
        for _ in range(batches):
            next(it)
        rate = batches * batch / (time.perf_counter() - t0)
        out[w] = {"strips_per_second": rate, "per_worker": rate / w}
        print(f"{w} workers: {rate:.1f} strips/s ({rate / w:.1f} per worker)", flush=True)
        del it, loader
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("sheets")
    a.add_argument("--set", default="m1-quartets-v1")
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--n", type=int, default=48)
    a.add_argument("--ignored", type=int, default=12)
    a.add_argument("--scan", type=int, default=600, help="strips drawn for the label statistics")
    b = sub.add_parser("throughput")
    b.add_argument("--set", default="m1-quartets-v1")
    b.add_argument("--workers", type=int, nargs="+", default=[1, 4, 8, 12])
    b.add_argument("--batches", type=int, default=40)
    b.add_argument("--batch", type=int, default=32)
    b.add_argument("--enlarge", type=float, default=1.0, help="enlarge every page this many times")
    args = ap.parse_args(argv)
    folder = Path(os.environ["SCORISTA_DATA"]) / "rendered" / args.set
    cpus = int(os.environ.get("SLURM_CPUS_PER_TASK", "4"))
    if args.cmd == "sheets":
        report = sheets(folder, args.out, args.n, args.ignored, args.scan, cpus)
    else:
        if args.enlarge != 1:
            enlarge_pages(args.enlarge)
        report = throughput(folder, args.workers, args.batches, args.batch)
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
