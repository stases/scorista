"""Measure the editor's hot engine operations on the validation inputs. Run inside Slurm."""

from __future__ import annotations

import argparse
import json
import os
import random
import resource
import subprocess
import sys
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image

from scorista import infer
from scorista.assemble.cell import CellReader
from scorista.assemble.page import schedule
from scorista.eval.round_trip import score_variants
from scorista.formats.geometry import LayoutIndex
from scorista.pipeline import edit
from scorista.pipeline.read import read_page
from scorista.pipeline.staves import ink_mask

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scan_look"))
import realguard  # noqa: E402

MODELS = "layout-v1-reader-v2-a-e033"


def run_folder(data, run):
    if not run or run in (".", "..") or Path(run).name != run:
        raise ValueError("use a single directory name for the run")
    return data / "tmp/night/ed2-engine" / run


def rendered_sample(data):
    variants, _ = score_variants(data / "rendered/m1-quartets-v2", "render_validation", None)
    renders = {}
    for variant in variants:
        if variant.parent.name not in renders:
            renders[variant.parent.name] = sorted((variant / "pages").glob("*/page.png"))[0]
    return renders


def sample_ms(fn, *args):
    start = perf_counter()
    result = fn(*args)
    return (perf_counter() - start) * 1000, result


def gray_image(path):
    with Image.open(path) as im:
        return im.convert("L")


def name(page):
    return f"{page.work}_p{page.page:03d}"


def rss_mib():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024  # Linux


def prepare_cell(layout, symbols, rng):
    idx = LayoutIndex(layout)
    cell = rng.choice(layout["cells"])
    sid, cid = cell["staff"], cell["id"]
    staff_marks = [m for m in symbols["marks"] if m["staff"] == sid]
    cell_marks = [m for m in staff_marks if m["cell"] == cid]

    def read_cell():
        reading = CellReader(idx.staves[sid], cid, cell_marks, staff_marks).read()
        schedule(reading, idx, cell, None)

    return cid, sid, read_cell


def benchmark(image, page_id, number, models, rng):
    full_ms, files = sample_ms(read_page, image, models, page_id, number)
    layout, symbols = files["layout.json"], files["symbols.json"]
    page_ms, (events, flags) = sample_ms(edit.reassemble, layout, symbols, None, set())
    idx = LayoutIndex(layout)
    cid, sid, read_cell = prepare_cell(layout, symbols, rng)
    cell_ms, _ = sample_ms(read_cell)
    ink = ink_mask(np.asarray(image))
    staff_ms, _ = sample_ms(edit.reread_staff, image, ink, layout, symbols, [sid], models, rng)
    stats = dict(
        full_ms=full_ms,
        page_ms=page_ms,
        cell_ms=cell_ms,
        staff_ms=staff_ms,
        cell=cid,
        staff=sid,
        cells=len(idx.cells),
        staves=len(idx.staves),
        marks=len(symbols["marks"]),
        flags=len(flags),
        rss_mib=rss_mib(),
    )
    return stats, (layout, events, None, symbols)


def memory_probe(data, root, source, op):
    models = infer.load(data / "models" / MODELS, provider="cpu", threads=8)
    if source == "real":
        pages = realguard.manifest(data)
        p = pages[realguard.ALLOWED["IMSLP407265"], 8]
        key = name(p)
        if op == "staff":
            image = realguard.read_real(p.full, pages, gray_image)
    else:
        renders = rendered_sample(data)
        key = min(renders)
        if op == "staff":
            image = gray_image(renders[key])
    layout, _, _, symbols = json.loads((root / (key + ".json")).read_text())["stages"]
    rng = random.Random(key)
    _, sid, read_cell = prepare_cell(layout, symbols, rng)
    if op == "staff":
        ink = ink_mask(np.asarray(image))
        fn, args = edit.reread_staff, (image, ink, layout, symbols, [sid], models, rng)
    elif op == "cell":
        fn, args = read_cell, ()
    else:
        fn, args = edit.reassemble, (layout, symbols, None, set())
    before = rss_mib()
    ms, _ = sample_ms(fn, *args)
    print(
        json.dumps(
            dict(source=source, op=op, key=key, before_mib=before, peak_mib=rss_mib(), ms=ms)
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard", type=int, choices=(0, 1))
    parser.add_argument("run", help="new run name under the task scratch directory")
    parser.add_argument(
        "--memory", action="store_true", help="probe peak RSS per operation in fresh processes"
    )
    parser.add_argument("--operation", choices=("cell", "page", "staff"))
    parser.add_argument("--source", choices=("real", "render"))
    args = parser.parse_args()
    data = Path(os.environ["SCORISTA_DATA"])
    out = run_folder(data, args.run)
    out.mkdir(exist_ok=True, parents=True)
    if args.operation:
        memory_probe(data, out, args.source, args.operation)
        return
    if args.memory:
        rows = []
        for source in ("real", "render"):
            for op in ("cell", "page", "staff"):
                line = subprocess.check_output(
                    [
                        sys.executable,
                        __file__,
                        "0",
                        args.run,
                        "--source",
                        source,
                        "--operation",
                        op,
                    ],
                    text=True,
                )
                rows.append(json.loads(line))
                print(line.strip(), flush=True)
        (out / "working-memory.json").write_text(json.dumps(rows))
        return
    models = infer.load(data / "models" / MODELS, provider="cpu", threads=8)
    print("loaded", models.reader.get_outputs()[0].shape, rss_mib(), flush=True)
    real = realguard.manifest(data)
    if len(real) != 70:
        raise ValueError(f"expected 70 validation pages, found {len(real)}")
    renders = rendered_sample(data)
    rows = []
    for i, p in enumerate(sorted(real.values(), key=lambda p: (p.work, p.page))):
        if i % 2 == args.shard:
            rows.append(
                ("real", name(p), p.page, lambda p=p: realguard.read_real(p.full, real, gray_image))
            )
    for i, (sid, path) in enumerate(sorted(renders.items())):
        if i % 2 == args.shard:
            rows.append(("render", sid, 1, lambda path=path: gray_image(path)))
    for dataset, key, number, image in rows:
        path = out / (key + ".json")
        if path.exists():
            continue
        rng = random.Random(key)
        stats, stages = benchmark(image(), key, number, models, rng)
        temp = path.with_suffix(".partial")
        temp.write_text(json.dumps(dict(dataset=dataset, key=key, stats=stats, stages=stages)))
        temp.rename(path)
        print(dataset, key, stats, flush=True)


if __name__ == "__main__":
    main()
