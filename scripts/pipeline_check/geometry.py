"""How the geometry of predicted strokes and curves changes assembly: cells read exactly on
rendered validation pages with the ground-truth layout and the reader's marks.

1. `detect` (one GPU): the reader runs on the strips of the true staves of PAGES
   render_validation pages of m1-quartets-v2 (seeded sample); its detections (score at least
   0.25, each kept by its nearest staff) are cached as JSON.
2. `measure` (CPU): the detections become marks with `--geometry box` (the rule on the box
   alone) or `--geometry pixels` (measured on the page's ink: `scorista.pipeline.marks`);
   noteheads matched to a true notehead (same class, box overlap at least 0.5) take its id so
   that notes can be compared; assembly and checks run on them and each cell is compared with
   the true events by the assembly task's measure (`scorista.assemble.measure`).

`--assembly-src` points at a checkout whose `src/scorista/assemble` and `src/scorista/checks`
are used (the assembly task's worktree, before its branch is merged).

    python scripts/pipeline_check/geometry.py detect --reader-weights R.pt --cache C.json
    python scripts/pipeline_check/geometry.py measure --cache C.json --geometry pixels \
        --assembly-src ../m2-assembly --out DIR
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import random
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

from scorista import formats
from scorista.formats import geometry as geo
from scorista.formats.schema import family

SET = "m1-quartets-v2"
PAGES = 40
SCORE_MIN = 0.25


def data_root() -> Path:
    return Path(os.environ["SCORISTA_DATA"])


def validation_pages() -> list[Path]:
    root = data_root() / "rendered" / SET
    out = []
    for line in (root / "manifest.jsonl").read_text().splitlines():
        rec = json.loads(line)
        if rec.get("split") == "render_validation" and rec.get("done"):
            folder = root / rec["score"] / rec["variant"] / "pages"
            out += sorted(p for p in folder.iterdir() if p.is_dir())
    return random.Random(0).sample(out, PAGES)


def detect(args) -> None:
    from scorista.pipeline.read import detect_staves
    from scorista.reader.predict import Reader

    class ReaderOnly:
        def __init__(self, weights):
            self.reader = Reader(weights)

        def read(self, gray, staves):
            return self.reader.read_page(gray, staves, SCORE_MIN)

    models = ReaderOnly(args.reader_weights)
    out = {}
    for folder in validation_pages():
        layout = formats.load(folder / "layout.json")
        with Image.open(folder / "page.png") as im:
            gray = im.convert("L")
        staves = [st["id"] for s in layout["systems"] for st in s["staves"]]
        out[str(folder)] = detect_staves(gray, layout, staves, models)
        print(folder, len(out[str(folder)]), flush=True)
    args.cache.write_text(json.dumps(out))


def use_assembly(src: Path) -> None:
    """Load scorista.assemble and scorista.checks from another checkout."""
    for name in ("assemble", "checks"):
        pkg = src / "src" / "scorista" / name
        spec = importlib.util.spec_from_file_location(
            f"scorista.{name}", pkg / "__init__.py", submodule_search_locations=[str(pkg)]
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[f"scorista.{name}"] = module
        spec.loader.exec_module(module)


def predicted_symbols(folder: Path, dets: list[dict], geometry: str) -> dict:
    from scorista.pipeline.marks import marks_from_detections
    from scorista.pipeline.staves import ink_mask

    layout = formats.load(folder / "layout.json")
    truth = formats.load(folder / "symbols.json")
    staves = [st["id"] for s in layout["systems"] for st in s["staves"]]
    ink = None
    if geometry == "pixels":
        with Image.open(folder / "page.png") as im:
            ink = ink_mask(np.asarray(im.convert("L")))
    used = {m["id"] for m in truth["marks"]}
    marks = marks_from_detections(dets, staves, layout, ink, used, random.Random(0))
    # a predicted notehead takes the id of the true one it matches, so notes can be compared
    from scorista.pipeline.layout import iou

    free = {m["id"]: m for m in truth["marks"] if family(m["cls"]) == "notehead"}
    for m in sorted(marks, key=lambda m: -m["score"]):
        if family(m["cls"]) != "notehead":
            continue
        best = max(
            (t for t in free.values() if t["cls"] == m["cls"]),
            key=lambda t: iou(t["box"], m["box"]),
            default=None,
        )
        if best is not None and iou(best["box"], m["box"]) >= 0.5:
            m["id"] = best["id"]
            del free[best["id"]]
    return {**truth, "kind": "prediction", "marks": formats.sort_marks({"marks": marks})["marks"]}


def measure(args) -> None:
    if args.assembly_src:
        use_assembly(args.assembly_src)
    from scorista.assemble.measure import _note_scores, compare_cell, summarise
    from scorista.assemble.page import read_page

    from scorista.checks import flags

    cache = json.loads(args.cache.read_text())
    rows = []
    for page, dets in cache.items():
        folder = Path(page)
        layout = formats.load(folder / "layout.json")
        truth = formats.load(folder / "truth.json")
        want_ev = formats.load(folder / "events.json")
        truth_pos, head_of = {}, {}
        for m in formats.load(folder / "symbols.json")["marks"]:
            row = truth["marks"][m["id"]]
            if family(m["cls"]) == "notehead" and row["events"]:
                truth_pos[row["events"][0]] = m["position"]
                head_of[row["events"][0]] = m["id"]
        symbols = predicted_symbols(folder, dets, args.geometry)
        got_ev = read_page(layout, symbols).events
        fl = flags(layout, symbols, got_ev)
        flagged = Counter(f["cell"] for f in fl)
        classes: dict = {}
        for m in symbols["marks"]:
            classes.setdefault(m["cell"], []).append(m["cls"])
        got = {c["cell"]: c["events"] for c in got_ev["cells"]}
        idx = geo.LayoutIndex(layout)
        for c in want_ev["cells"]:
            cid = c["cell"]
            visible = [e for e in c["events"] if e["visible"]]
            ok, cats = compare_cell(visible, got.get(cid, []), truth_pos, classes.get(cid, []))
            rows.append(
                {
                    "page": page,
                    "cell": cid,
                    "staff": idx.cells[cid]["staff"],
                    "ok": ok,
                    "cats": cats,
                    "voices": len({e["voice"] for e in visible}),
                    "hidden": len(visible) != len(c["events"]),
                    "damaged": False,
                    "damage": [],
                    "flags": [],
                    "n_flags": flagged.get(cid, 0),
                    **_note_scores(visible, got.get(cid, []), head_of),
                }
            )
    summary = summarise(rows)
    summary["settings"] = {"geometry": args.geometry, "pages": len(cache), "score_min": SCORE_MIN}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"summary-{args.geometry}.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="step", required=True)
    d = sub.add_parser("detect")
    d.add_argument("--reader-weights", required=True)
    d.add_argument("--cache", required=True, type=Path)
    m = sub.add_parser("measure")
    m.add_argument("--cache", required=True, type=Path)
    m.add_argument("--geometry", choices=("box", "pixels"), required=True)
    m.add_argument("--assembly-src", type=Path)
    m.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)
    detect(args) if args.step == "detect" else measure(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
