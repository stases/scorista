"""Milliseconds on one CPU core for the three inked steps alone (each on the input it gets in
the preset: regional inking on the clean page, joint fill and edge bumps on the printed page)
and for the inked presets against the engraved ones on the fast path, for the stress test page
(2480 x 3508) and a 400 x 1280 strip of it, at 30 px per staff space. Run on one core:

    srun -n 1 -p all -A basusers --gres=gpu:0 -c 1 --mem=8G -t 15 \\
        env OMP_NUM_THREADS=1 .venv/bin/python scripts/scan_look/time_inked.py
"""

import statistics
import time

import cv2
import numpy as np
from time_damage import page

from scorista.damage import (
    INKED,
    INKED_BASE,
    EdgeBumps,
    JointFill,
    RegionalInk,
    apply_fast,
    sample_recipe,
)
from scorista.damage.pixels import region_step

cv2.setNumThreads(1)
SPACE = 30.0


def timed(fn, *args, runs=9):
    fn(*args)  # warm the noise textures
    out = []
    for _ in range(runs):
        t = time.perf_counter()
        fn(*args)
        out.append(1000 * (time.perf_counter() - t))
    return statistics.median(out)


def mid(name):
    return sum(INKED[name]) / 2


def hi(name):
    return INKED[name][1]


def main():
    image = page()
    strip = image.crop((600, 900, 1880, 1300))  # 1280 wide, 400 high
    steps = {
        "regional inking": RegionalInk(mid("regional_sigma"), mid("regional_scale") * SPACE),
        "joint fill, radius 0.175": JointFill(
            mid("joint_radius") * SPACE, mid("joint_keep"), mid("joint_patch") * SPACE, SPACE
        ),
        "joint fill, radius 0.25": JointFill(
            hi("joint_radius") * SPACE, mid("joint_keep"), mid("joint_patch") * SPACE, SPACE
        ),
        "edge bumps": EdgeBumps(mid("bumps_sigma") * SPACE, mid("bumps_scale") * SPACE),
    }
    for name, img in (("page", image), ("strip", strip)):
        clean = np.asarray(img.convert("L"))
        base = sample_recipe("engraved_full", img.size, SPACE, 7)
        printed = clean
        for step in base.steps[:5]:  # blur, noise, threshold, spread, thinning
            printed = region_step(printed, step, 12345)
        for label, step in steps.items():
            source = clean if isinstance(step, RegionalInk) else printed
            print(f"{name} {img.size}: {label} {timed(region_step, source, step, 7):.1f} ms")
        for preset, engraved in INKED_BASE.items():
            seed = next(
                s
                for s in range(1000)
                if len(sample_recipe(preset, img.size, SPACE, s).steps)
                == len(sample_recipe(engraved, img.size, SPACE, s).steps) + 3
            )
            for p in (engraved, preset):
                recipe = sample_recipe(p, img.size, SPACE, seed)
                runs = 5 if name == "page" else 9
                ms = timed(apply_fast, img, recipe, seed, runs=runs)
                print(f"{name} {img.size}: {p} seed {seed} (all steps on) {ms:.1f} ms", flush=True)


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
