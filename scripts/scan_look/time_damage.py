"""Milliseconds per page (2480 x 3508) and per strip (400 x 1280) for the engraved presets on
one CPU core: the reference `apply_recipe` and `apply_fast` (whole page, a strip given as its
own image, and a 400 x 1280 region of the page). The page is the stress test page rendered at
300 dpi. Run on one core of a compute node:

    srun -n 1 -p all -A basusers --gres=gpu:0 -c 1 --mem=8G -t 15 \\
        env OMP_NUM_THREADS=1 .venv/bin/python scripts/scan_look/time_damage.py [--reference]

With PYTHONPATH pointing at an older `src`, `--reference` times that version's apply_recipe.
"""

import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from scorista.damage import apply_recipe, sample_recipe
from scorista.generator import pagesettings, render, svglabels

cv2.setNumThreads(1)
STRESS = Path(__file__).resolve().parents[2] / "tests/data/stress.mei"


def page():
    r = pagesettings.render_page(STRESS, pagesettings.DEFAULT, 1)
    p = svglabels.parse_page(r.svg, r.zoom)
    return render.rasterise(p.svg(), r.zoom).convert("L")


def timed(fn, *args, runs=5):
    out = []
    for _ in range(runs):
        t = time.perf_counter()
        fn(*args)
        out.append(1000 * (time.perf_counter() - t))
    return statistics.median(out)


def main():
    reference_only = "--reference" in sys.argv
    image = page()
    strip = image.crop((600, 900, 1880, 1300))  # 1280 wide, 400 high
    for space in (21.0, 30.0):
        for preset in ("engraved_full", "engraved_low"):
            r_page = sample_recipe(preset, image.size, space, 7)
            r_strip = sample_recipe(preset, strip.size, space, 7)
            row = {
                "page ref": timed(apply_recipe, image, r_page, 7, runs=3),
                "strip ref": timed(apply_recipe, strip, r_strip, 7),
            }
            if not reference_only:
                from scorista.damage import apply_fast

                w, h = r_page.geometry.size
                x0, y0 = max(0, (w - 1280) // 2), max(0, (h - 400) // 2)
                region = (x0, y0, min(w, x0 + 1280), min(h, y0 + 400))
                row["page fast"] = timed(apply_fast, image, r_page, 7)
                row["strip fast"] = timed(apply_fast, strip, r_strip, 7)
                row["region of page fast"] = timed(apply_fast, image, r_page, 7, region)
            out_size = r_page.geometry.size
            print(
                f"{preset} at {space:g} px/space (page out {out_size[0]}x{out_size[1]}): "
                + ", ".join(f"{k} {v:.0f} ms" for k, v in row.items()),
                flush=True,
            )


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
