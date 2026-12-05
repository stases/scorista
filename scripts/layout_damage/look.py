"""Pictures and timings of the printed layout versions (scorista.layout.versions).

    python scripts/layout_damage/look.py --data <dataset> --out <folder>

Writes to <out>:
  overlays/<nn>_<page>_<version>_s<staff space>.png  a training page as the loader gives it
      (version, print, geometry drawn as in training), with its boxes; the version of page nn
      cycles through the mix in proportion (10 pages: 5 inked_full, 2 inked_low, 2 clean,
      1 scan_low).
  overlays/<nn>_..._zoom.png  the top left of the same picture, 2x (nearest neighbour).
  overlays/val_<view>_<page>.png  the baked validation views with their boxes.
  sheets/real9_<k>.png  a real validation page at the layout model's input scale (9 px per
      staff space, `layout.real`), next to rendered pages at 9 px: inked_full (print reduced
      to grey, as stored), the same thresholded at 128 after the reduction (the alternative),
      inked_low and clean (both with the loader's geometry).
  sheets/legato_<k>.png  a 1024 px LEGATO page of a validation work (about 7.1 px per staff
      space) next to the same rendered versions at 7.1 px.
  timing.json  the loader's milliseconds per sample on one core, per version and for the mix.

Real pages are opened only through `layout.real` and the scan-look guard (two validation
works); nothing else of the scans is read.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from scorista.layout import real, versions
from scorista.layout.look import draw, read_yolo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scan_look"))
import realguard  # noqa: E402

CYCLE = ["engraved_inked_full"] * 5 + ["engraved_inked_low"] * 2 + ["clean"] * 2 + ["scan_low"]
CROP = (640, 420)  # px of a sheet panel
REAL_PAGES = 6
LEGATO_SPACE = 7.14  # px per staff space of the 1024 px LEGATO pages (docs/scan-look.md)


def labels(data: Path, folder: str, name: str, shape) -> tuple[np.ndarray, np.ndarray]:
    rows = (data / "labels" / folder / f"{name}.txt").read_text().split()
    arr = np.array(rows, float).reshape(-1, 5)
    return arr[:, :1], arr[:, 1:]


def loader_view(data, meta, name, version, rng, mix=versions.MIX_DAMAGE):
    image = data / "images/train" / f"{name}.png"
    raw = np.load(data / "raw/train" / f"{name}.npy")
    cls, xywhn = labels(data, "train", name, raw.shape)
    out, boxes, keep, recipe, v = mix.sample(
        raw, image, cls, xywhn, meta["staff_space"][name], rng, version
    )
    boxes = [(int(c), tuple(b)) for c, b, k in zip(cls.ravel(), boxes, keep, strict=True) if k]
    return out, boxes, recipe


def overlays(data: Path, meta: dict, out: Path) -> None:
    (out / "overlays").mkdir(parents=True, exist_ok=True)
    train = sorted(n for n, p in meta["pages"].items() if p["split"] == "train")
    for i, name in enumerate(train):
        version = CYCLE[i % len(CYCLE)]
        img, boxes, recipe = loader_view(data, meta, name, version, np.random.default_rng(i))
        target = recipe.geometry.scale_xy[1] * meta["staff_space"][name]
        tag = f"{i:02d}_{name}_{version}_s{target:.1f}"
        picture = draw(Image.fromarray(img), boxes)
        picture.save(out / "overlays" / f"{tag}.png")
        plain = draw(Image.fromarray(img), boxes, legend=False).crop((0, 0, 700, 500))
        plain.resize((1400, 1000), Image.NEAREST).save(out / "overlays" / f"{tag}_zoom.png")
    for view in ("val_inked_full", "val_inked_low", "val_scan_low"):
        for path in sorted((data / "images" / view).glob("*.png")):
            image = Image.open(path)
            boxes = read_yolo(data / "labels" / view / f"{path.stem}.txt", *image.size)
            draw(image, boxes).save(out / "overlays" / f"{view}_{path.stem}.png")


def first_ink_row(gray: np.ndarray, space: float) -> int:
    rows = (gray < 128).mean(1) > 0.05
    y = int(np.argmax(rows)) if rows.any() else 0
    return max(0, int(y - 2 * space))


def crop(gray: np.ndarray, space: float) -> np.ndarray:
    y = first_ink_row(gray, space)
    x = int(0.04 * gray.shape[1])
    piece = np.full(CROP[::-1], 255, np.uint8)
    window = gray[y : y + CROP[1], x : x + CROP[0]]
    piece[: window.shape[0], : window.shape[1]] = window
    return piece


def sheet(panels: list[tuple[str, np.ndarray]], path: Path) -> None:
    """Panels in rows of two at native scale, each with a caption above it."""
    font = ImageFont.load_default(16)
    cap, gap = 24, 12
    cols, rows = 2, -(-len(panels) // 2)
    w, h = CROP
    canvas = Image.new("RGB", (cols * w + gap, rows * (h + cap + gap)), (235, 235, 235))
    d = ImageDraw.Draw(canvas)
    for k, (caption, gray) in enumerate(panels):
        x, y = (k % cols) * (w + gap), (k // cols) * (h + cap + gap)
        d.text((x + 4, y + 3), caption, fill=(0, 0, 0), font=font)
        canvas.paste(Image.fromarray(gray).convert("RGB"), (x, y + cap))
    canvas.save(path)


def rendered_panels(data, meta, name, space: float, seed: int) -> list:
    mix = replace(versions.MIX_DAMAGE, staff_space=(space, space))
    panels = []
    for version in ("engraved_inked_full", "engraved_inked_low", "clean"):
        img, _, _ = loader_view(data, meta, name, version, np.random.default_rng(seed), mix)
        panels.append((f"rendered {version} ({name[:28]})", crop(img, space)))
        if version == "engraved_inked_full":
            after = np.where(img < 128, 0, 255).astype(np.uint8)
            panels.append(("same, thresholded at 128 after the reduction", crop(after, space)))
    return panels


def sheets(data: Path, meta: dict, out: Path) -> None:
    (out / "sheets").mkdir(parents=True, exist_ok=True)
    root = Path(os.environ["SCORISTA_DATA"])
    pages = real.validation_pages(root)
    rng = np.random.default_rng(0)
    picks = [pages[i] for i in sorted(rng.choice(len(pages), REAL_PAGES, replace=False))]
    quartets = sorted(
        n for n, p in meta["pages"].items() if p["split"] == "train" and p["kind"] == "quartet"
    )
    manifest = realguard.manifest(root)
    for k, p in enumerate(picks):
        gray = cv2.imread(str(p["image"]), cv2.IMREAD_GRAYSCALE)  # a validation-work page
        f = real.STAFF_SPACE / p["staff_space"]
        size = (round(gray.shape[1] * f), round(gray.shape[0] * f))
        small = cv2.resize(gray, size, interpolation=cv2.INTER_AREA)
        name = quartets[k % len(quartets)]
        panels = [(f"real {p['name']} at 9 px/sp", crop(small, real.STAFF_SPACE))]
        panels += rendered_panels(data, meta, name, real.STAFF_SPACE, k)
        sheet(panels, out / "sheets" / f"real9_{k}.png")
        if k < 3:
            work, page = p["name"].rsplit("_p", 1)
            low = manifest[(work, int(page))].low
            legato = realguard.read_real(low, manifest, lambda s: cv2.imread(s, 0))
            panels = [(f"LEGATO 1024 px {p['name']}", crop(legato, LEGATO_SPACE))]
            panels += rendered_panels(data, meta, name, LEGATO_SPACE, k)
            sheet(panels, out / "sheets" / f"legato_{k}.png")


def timing(data: Path, meta: dict, out: Path, n: int = 120) -> dict:
    """Milliseconds per loader sample on one core (file reads included), per version and for
    the mix."""
    cv2.setNumThreads(1)
    train = sorted(n for n, p in meta["pages"].items() if p["split"] == "train")
    res = {}
    for version in [*versions.MIX, None]:
        times = []
        for i in range(n):
            name = train[i % len(train)]
            t0 = time.perf_counter()
            loader_view(data, meta, name, version, np.random.default_rng([7, i]))
            times.append(1000 * (time.perf_counter() - t0))
        res[version or "mix"] = {"median": float(np.median(times)), "mean": float(np.mean(times))}
    (out / "timing.json").write_text(json.dumps(res, indent=1))
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    meta = json.loads((args.data / "meta.json").read_text())
    overlays(args.data, meta, args.out)
    sheets(args.data, meta, args.out)
    print(json.dumps(timing(args.data, meta, args.out), indent=1))


if __name__ == "__main__":
    main()
