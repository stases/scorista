"""Render quartet pages at the staff space of the real scans, clean and damaged, for the
scan-look comparison (docs/scan-look.md).

Scores come from split `render_train` of `splits/quartets.tsv` only. Each page gets layout
settings from `pagesettings.sample`, a staff space drawn from 29-34 px (the validation scans)
and an engraving (`pagesettings.sample` draws it with `scorista.engraving`). Variants:

  clean          Verovio's default drawing
  heavy          the sampled engraving, no damage
  <preset>       a damage preset applied to the clean page (old presets: scan_full, scan_low)
  heavy+<preset> a damage preset applied to the heavy page
  <base>+downscale  reduced to about 7 px per staff space, no damage
  <base>+bilevel    thresholded at 128, no damage (the tone control)

Writes <out>/<variant>/<name>.png and <out>/labels/<variant>/<name>.json: per label its class,
id, `box` (the clean box carried by the recipe's single map, clipped to the page), `envelope`
(that box grown by the recipe's ink margin), `cut` (part of it left the page) and `ink_px`
(ink pixels in the box grown by one pixel, 0 when a tiny symbol vanished); the recipe; the
margin. The engraved presets run through the fast path (`apply_fast`).

    .venv/bin/python scripts/scan_look/render_pages.py OUT_DIR --pages 30 --jobs 8 \
        --variants clean heavy scan_full heavy+engraved_full ...
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import zlib
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from scorista.damage import (
    ENGRAVED_TARGET,
    Recipe,
    Scale,
    Threshold,
    apply_fast,
    apply_recipe,
    sample_recipe,
)
from scorista.generator import pagesettings, render, svglabels

ROOT = Path(__file__).resolve().parents[2]
SPACE_RANGE = (29.0, 34.0)


def scores(n: int, seed: int = 0) -> list[Path]:
    rows = csv.DictReader((ROOT / "splits/quartets.tsv").open(), delimiter="\t")
    train = sorted(r["score_id"] + "\t" + r["path"] for r in rows if r["split"] == "render_train")
    picked = random.Random(seed).sample(train, n)
    data = Path(os.environ["SCORISTA_DATA"]) / "openscore/StringQuartets/scores"
    return [data / p / f"{sid}.mxl" for sid, p in (x.split("\t") for x in picked)]


def labelled(page) -> list:
    out = [("staff", s.id, s.line_box) for s in page.staves.values()]
    out += [(lab.cls, lab.id, lab.box) for lab in page.labels]
    return out


def corners(box):
    x0, y0, x1, y1 = box
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def base(variant: str) -> tuple[str, str]:
    """(clean or heavy, damage preset or '') of a variant name."""
    kind, _, preset = variant.partition("+")
    if kind not in ("clean", "heavy"):
        kind, preset = "clean", variant
    return kind, preset


def render_one(job):
    path, k, out, variants = job
    seed = zlib.crc32(f"{path.name}/{k}".encode())
    rng = random.Random(seed)
    settings = pagesettings.sample(seed)
    pages = pagesettings.load(path, settings).getPageCount()
    page_no = 1 if k == 0 else rng.randint(1, pages)
    space = rng.uniform(*SPACE_RANGE)
    name = f"{path.stem}_s{k}_p{page_no}"
    clean_pages = {}
    for kind in {base(v)[0] for v in variants}:
        # the sampled settings carry an engraving; the clean page draws Verovio's defaults
        weights = settings["engraving"] if kind == "heavy" else None
        r = pagesettings.render_page(path, {**settings, "engraving": weights}, page_no)
        native = 20 * pagesettings.unit(r.settings) * r.zoom / 10
        zoom = r.zoom * space / native
        page = svglabels.parse_page(r.svg, zoom)
        image = render.rasterise(page.svg(), zoom).convert("L")
        clean_pages[kind] = (page, image, r.settings)
    rows = []
    for variant in variants:
        kind, preset = base(variant)
        page, image, settings_used = clean_pages[kind]
        if preset == "downscale":  # the grey version of a page without damage
            target = random.Random(seed).uniform(*ENGRAVED_TARGET["engraved_low"])
            recipe = Recipe(image.size, space, (Scale(target),))
        elif preset == "bilevel":  # the clean page without its antialiasing (tone control)
            recipe = Recipe(image.size, space, (Threshold(128),))
        elif preset:
            recipe = sample_recipe(preset, image.size, space, seed)
        else:
            recipe = Recipe(image.size, space, ())
        # the engraved presets through the fast path, the old ones through the reference
        fast = preset.startswith("engraved") or preset in ("downscale", "bilevel")
        result = (apply_fast if fast else apply_recipe)(image, recipe, seed)
        ink = np.asarray(result) < 128
        boxes = []
        for cls, lid, box in labelled(page):
            label = recipe.map_label(corners(box))
            if label is None:
                continue
            bx0, by0, bx1, by1 = label["box"]
            visible = ink[
                max(0, int(by0) - 1) : int(np.ceil(by1)) + 1,
                max(0, int(bx0) - 1) : int(np.ceil(bx1)) + 1,
            ].sum()
            boxes.append({"cls": cls, "id": lid, **label, "ink_px": int(visible)})
        (out / variant).mkdir(parents=True, exist_ok=True)
        (out / "labels" / variant).mkdir(parents=True, exist_ok=True)
        result.save(out / variant / f"{name}.png")
        meta = {
            "score": path.stem,
            "page": page_no,
            "staff_space_px": space * recipe.geometry.scale_xy[1],
            "settings": settings_used,
            "recipe": recipe.to_dict(),
            "seed": seed,
            "ink_margin_px": recipe.ink_margin if np.isfinite(recipe.ink_margin) else None,
            "boxes": boxes,
        }
        (out / "labels" / variant / f"{name}.json").write_text(json.dumps(meta))
        rows.append((variant, name))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--pages", type=int, default=30)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--variants", nargs="+", default=["clean"])
    args = ap.parse_args()
    paths = scores((args.pages + 1) // 2)
    jobs = [(p, k, args.out, args.variants) for p in paths for k in range(2)][: args.pages]
    with Pool(args.jobs) as pool:
        for rows in pool.imap_unordered(render_one, jobs):
            print(*rows, flush=True)


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
