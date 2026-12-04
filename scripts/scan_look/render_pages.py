"""Render quartet pages at the staff space of the real scans, clean and damaged, for the
scan-look comparison (docs/scan-look.md).

Scores come from split `render_train` of `splits/quartets.tsv` only. Each page gets layout
settings from `pagesettings.sample`, a staff space drawn from 29-34 px (the validation scans)
and an engraving from `engraving.sample`. Variants per page:

  clean          Verovio's default drawing
  heavy          the sampled engraving, no damage
  <preset>       a damage preset applied to the clean page (old presets: scan_full, scan_low)
  heavy+<preset> a damage preset applied to the heavy page
  <base>+downscale  reduced to about 7 px per staff space, no damage

Writes <out>/<variant>/<name>.png and <out>/labels/<variant>/<name>.json (label boxes mapped by
the recipe's single map and grown by its ink margin, the recipe, the margin).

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

from scorista import engraving
from scorista.damage import ENGRAVED_TARGET, Recipe, Scale, apply_recipe, sample_recipe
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
        if kind == "clean":
            r = pagesettings.render_page(path, settings, page_no)
        else:
            r = engraving.render_page(path, settings, page_no, engraving.sample(seed))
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
        elif preset:
            recipe = sample_recipe(preset, image.size, space, seed)
        else:
            recipe = Recipe(image.size, space, ())
        result = apply_recipe(image, recipe, seed)
        margin = recipe.ink_margin
        boxes = []
        for cls, lid, box in labelled(page):
            mapped = recipe.geometry.map_box(corners(box))
            if mapped is not None:
                x0, y0, x1, y1 = mapped
                boxes.append([cls, lid, [x0 - margin, y0 - margin, x1 + margin, y1 + margin]])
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
            "ink_margin_px": margin,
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
