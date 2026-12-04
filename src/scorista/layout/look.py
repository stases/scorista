"""Pictures for looking at layout boxes: one colour per class, with a legend.

python -m scorista.layout.look pages --data <dataset> --out <folder>
    12 dataset pages (quartet, song, orchestra; clean and damaged; the smallest and
    largest staff space), each whole and as 2x crops of its first system's two ends.

python -m scorista.layout.look augmented --data <dataset> --out <folder> [--n 12]
    Training pages exactly as the training loader gives them to the model (scan damage
    drawn afresh, boxes moved with it), with their boxes; and the loader's speed: time
    per page in one process, and pages per second with the training worker count.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from scorista.layout.labels import CLASSES

COLOURS = {
    "system": (255, 170, 0),
    "staff": (0, 120, 255),
    "bar": (0, 190, 90),
    "barline": (230, 0, 60),
    "bracket": (150, 0, 220),
    "brace": (255, 0, 200),
    "text_title": (120, 60, 0),
    "text_composer": (180, 100, 40),
    "text_tempo": (0, 160, 160),
    "text_instrument": (90, 90, 255),
    "text_expression": (200, 120, 0),
    "text_lyric": (160, 0, 90),
    "text_bar_number": (110, 110, 110),
    "text_other": (60, 60, 60),
}
WIDTH = {"system": 3, "staff": 2, "bar": 1, "barline": 1}


def draw(image: Image.Image, boxes, legend: bool = True) -> Image.Image:
    """`boxes`: [(class id, (x0, y0, x1, y1))] in image pixels."""
    img = image.convert("RGB")
    d = ImageDraw.Draw(img)
    order = sorted(boxes, key=lambda b: -WIDTH.get(CLASSES[b[0]], 1))  # thin boxes on top
    for c, b in order:
        name = CLASSES[c]
        d.rectangle([float(v) for v in b], outline=COLOURS[name], width=WIDTH.get(name, 1))
    if not legend:
        return img
    font = ImageFont.load_default(14)
    panel = Image.new("RGB", (190, img.height), "white")
    pd = ImageDraw.Draw(panel)
    for i, name in enumerate(CLASSES):
        y = 10 + 22 * i
        pd.rectangle([8, y, 30, y + 14], outline=COLOURS[name], width=3)
        pd.text((38, y), name, fill=COLOURS[name], font=font)
    out = Image.new("RGB", (img.width + panel.width, img.height), "white")
    out.paste(img, (0, 0))
    out.paste(panel, (img.width, 0))
    return out


def read_yolo(label_file: Path, width: int, height: int) -> list:
    out = []
    for line in label_file.read_text().splitlines():
        c, cx, cy, w, h = line.split()
        cx, cy, w, h = float(cx) * width, float(cy) * height, float(w) * width, float(h) * height
        out.append((int(c), (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)))
    return out


def choose(meta: dict) -> list[tuple[str, str]]:
    """(folder, page name) of the pages to look at."""
    pages = meta["pages"]
    picks = []

    def add(why, folder, cands):
        cands = sorted(n for n in cands if (folder, n) not in picks)
        if cands:
            picks.append((folder, cands[0]))
            print(why, folder, cands[0])

    for kind in ("quartet", "song", "orchestra"):
        add(
            kind,
            "train",
            [n for n, p in pages.items() if p["kind"] == kind and p["split"] == "train"],
        )
        val = [n for n, p in pages.items() if p["kind"] == kind and p["damaged_view"] is not None]
        add(kind, "val", val)
        add(kind, "val_damaged", val)
    by_space = sorted(pages, key=lambda n: pages[n]["staff_space"])
    add("smallest staff space", pages[by_space[0]]["split"], by_space[:1])
    add("largest staff space", pages[by_space[-1]]["split"], by_space[-1:])
    add(
        "short staves",
        "train",
        [n for n, p in pages.items() if p["short_staves"] and p["split"] == "train"][:1],
    )
    return picks


def pages_cmd(data: Path, out: Path, named: list[str]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    meta = json.loads((data / "meta.json").read_text())
    picks = [tuple(n.split("/", 1)) for n in named] or choose(meta)
    for folder, name in picks:
        image = Image.open(data / "images" / folder / f"{name}.png")
        boxes = read_yolo(data / "labels" / folder / f"{name}.txt", *image.size)
        tag = f"{folder}_{name}"
        draw(image, boxes).save(out / f"{tag}.png")
        plain = draw(image, boxes, legend=False)
        systems = sorted((b for c, b in boxes if CLASSES[c] == "system"), key=lambda b: b[1])
        if systems:
            x0, y0, x1, y1 = systems[0]
            pad = 0.15 * (y1 - y0) + 40
            for side, cx in (("left", x0), ("right", x1)):
                box = (
                    max(0, cx - 260),
                    max(0, y0 - pad),
                    min(image.width, cx + 260),
                    min(image.height, y1 + pad),
                )
                crop = plain.crop([int(v) for v in box])
                crop.resize((crop.width * 2, crop.height * 2), Image.NEAREST).save(
                    out / f"{tag}__{side}.png"
                )


def augmented_cmd(data: Path, out: Path, n: int, workers: int, count: int, clean: bool) -> None:
    """Dump `n` training samples as the model receives them; count the targets per class in
    the label files and after the whole training transform chain on `count` samples; check
    the staff space of clean draws against the drawn one; time the loader."""
    import collections
    import dataclasses
    import time

    import numpy as np
    import torch
    from ultralytics.cfg import get_cfg
    from ultralytics.data.utils import check_det_dataset

    from scorista import scanaug
    from scorista.layout import train as lt
    from scorista.layout.dataset import ink_ok
    from scorista.reader.train import label_path, raw_path, strip_classes

    damage = dataclasses.replace(lt.DAMAGE, p_clean=1.0) if clean else lt.DAMAGE
    out.mkdir(parents=True, exist_ok=True)
    args = get_cfg(overrides={"imgsz": lt.IMGSZ, "rect": True, "task": "detect", **lt.AUGMENT})
    spec = check_det_dataset(str(data / "data.yaml"))
    _, _, _, strip_dataset = strip_classes()
    spaces = json.loads((data / "meta.json").read_text())["staff_space"]
    ds = strip_dataset(
        spec["train"], args, spec, 32, "train", lt.BATCH, damage=damage, staff_spaces=spaces
    )

    def boxes_of(item):
        h, w = item["img"].shape[1:]
        return [
            (int(c), ((x - bw / 2) * w, (y - bh / 2) * h, (x + bw / 2) * w, (y + bh / 2) * h))
            for c, (x, y, bw, bh) in zip(
                item["cls"].view(-1).tolist(), item["bboxes"].tolist(), strict=True
            )
        ]

    rng = np.random.default_rng(0)
    for k, i in enumerate(rng.choice(len(ds), n, replace=False)):
        item = ds[(int(i), 0)]
        img = item["img"].numpy().transpose(1, 2, 0)[..., ::-1]  # CHW BGR -> HWC RGB
        name = Path(item["im_file"]).stem
        record = item["damage"]
        look = "clean" if record["clean"] else "damaged"
        tag = f"{k:02d}_{name}_s{record['staff_space']:.1f}_{look}"
        draw(Image.fromarray(np.ascontiguousarray(img)), boxes_of(item)).save(out / f"{tag}.png")
    before, after = collections.Counter(), collections.Counter()
    ratios, t0 = [], time.perf_counter()
    picks = rng.choice(len(ds), count, replace=False)
    for i in picks:
        item = ds[(int(i), 1)]
        lines = label_path(Path(ds.im_files[i])).read_text().splitlines()
        before.update(CLASSES[int(line.split()[0])] for line in lines)
        boxes = boxes_of(item)
        after.update(CLASSES[c] for c, _ in boxes)
        if item["damage"]["clean"]:
            h = [b[3] - b[1] for c, b in boxes if CLASSES[c] == "staff"]
            if h:
                ratios.append(float(np.median(h)) / 4 / item["damage"]["staff_space"])
    per_page = 1000 * (time.perf_counter() - t0) / count
    damaged = rejected = 0
    for i in picks:  # the ink check on the same draws (as the loader makes them)
        raw = np.load(raw_path(Path(ds.im_files[i])))
        h, w = raw.shape
        lab = ds.labels[i]
        b = lab["bboxes"] * [w, h, w, h]
        xyxy = np.column_stack([b[:, :2] - b[:, 2:] / 2, b[:, :2] + b[:, 2:] / 2])
        space = spaces[Path(ds.im_files[i]).stem]
        r = np.random.default_rng([damage.seed, int(i), 1])
        recipe = damage.draw_on_page((w, h), space, xyxy, r, space / 1.02)
        img = scanaug.apply(raw, recipe, r)
        if len(recipe.steps) > 1:
            damaged += 1
            rejected += not ink_ok(raw, img, recipe, lab["cls"].ravel().astype(int), xyxy)
    report = {
        "samples": int(count),
        "targets_per_class": {c: [before[c], after[c]] for c in CLASSES},
        "targets_lost": sum(before.values()) - sum(after.values()),
        "clean_samples_checked": len(ratios),
        "staff_space_ratio_min_max": [min(ratios), max(ratios)] if ratios else None,
        "ms_per_page_one_process": per_page,
        "ink_check": {"damaged_samples": damaged, "rejected": rejected, "floor": scanaug.INK_FLOOR},
    }
    loader = torch.utils.data.DataLoader(
        ds,
        batch_size=lt.BATCH,
        sampler=[(int(i), 2) for i in rng.permutation(len(ds))],
        num_workers=workers,
        collate_fn=ds.collate_fn,
    )
    t0, seen = None, 0
    for b, batch in enumerate(loader):
        if b == 3:  # after the workers have started
            t0, seen = time.perf_counter(), 0
        seen += batch["img"].shape[0]
        if b == 33:
            break
    report["loader_pages_per_second"] = seen / (time.perf_counter() - t0)
    report["loader_workers"] = workers
    report["batch_shape"] = list(batch["img"].shape)
    print(json.dumps(report, indent=1))
    (out / "loader_report.json").write_text(json.dumps(report, indent=1))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pages")
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--pages", nargs="*", default=[], help="<folder>/<name> instead of the choice")
    a = sub.add_parser("augmented")
    a.add_argument("--data", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--n", type=int, default=12)
    a.add_argument("--workers", type=int, default=5)
    a.add_argument("--count", type=int, default=500)
    a.add_argument("--clean", action="store_true", help="the random staff space only")
    args = ap.parse_args(argv)
    if args.cmd == "pages":
        pages_cmd(args.data, args.out, args.pages)
    else:
        augmented_cmd(args.data, args.out, args.n, args.workers, args.count, args.clean)


if __name__ == "__main__":
    main()
