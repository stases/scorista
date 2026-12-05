"""Predicted stage files of rendered pages, as a run folder for the round trip's mode
`predicted-to-musicxml` (`scorista.eval.round_trip --predictions RUN_DIR`).

`--layout truth`: the reader on the strips of the page's true staves; writes symbols.json.
`--layout predicted`: the whole pipeline (`scorista.pipeline.read_page`: layout model, line
fit, barlines, reader); writes page.json, layout.json and symbols.json, and the round trip
then uses the predicted layout.

    python scripts/pipeline_check/predict_rendered.py --layout truth|predicted \
        --layout-weights L.pt --reader-weights R.pt --out RUN_DIR [--scores ID ...] \
        [--split render_validation] [--set m1-quartets-v2] [--max-minutes M]

RUN_DIR/<score>/<variant>/pages/<page>/ mirrors the rendered set; RUN_DIR/timing.json says
how long each page took. With --max-minutes the run stops between scores when the time is up
(the scores done are complete).
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

from scorista import formats
from scorista.eval.round_trip import score_variants
from scorista.pipeline.layout import all_ids
from scorista.pipeline.read import Models, read_page, read_staves, symbols_file
from scorista.pipeline.staves import ink_mask


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--layout", choices=("truth", "predicted"), required=True)
    ap.add_argument("--layout-weights", required=True)
    ap.add_argument("--reader-weights", required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--set", default="m1-quartets-v2")
    ap.add_argument("--split", default="render_validation")
    ap.add_argument("--scores", nargs="*")
    ap.add_argument("--max-minutes", type=float)
    args = ap.parse_args(argv)
    models = Models(args.layout_weights, args.reader_weights)
    set_dir = Path(os.environ["SCORISTA_DATA"]) / "rendered" / args.set
    start, timing = time.time(), []
    for variant in score_variants(set_dir, args.split, args.scores):
        if args.max_minutes and time.time() - start > 60 * args.max_minutes:
            print("time is up", flush=True)
            break
        for page in sorted(p for p in (variant / "pages").iterdir() if p.is_dir()):
            out = args.out / variant.parent.name / variant.name / "pages" / page.name
            out.mkdir(parents=True, exist_ok=True)
            truth_page = formats.load(page / "page.json")
            with Image.open(page / "page.png") as im:
                gray = im.convert("L")
            t = time.time()
            if args.layout == "predicted":
                files = read_page(gray, models, truth_page["id"], truth_page["page_number"])
                files["page.json"] = truth_page
            else:
                layout = formats.load(page / "layout.json")
                staves = [st["id"] for s in layout["systems"] for st in s["staves"]]
                ink = ink_mask(np.asarray(gray))
                marks = read_staves(
                    gray, ink, layout, staves, models, all_ids(layout), random.Random(0)
                )
                files = {"symbols.json": symbols_file(truth_page["id"], marks, models.names)}
            for name, obj in files.items():
                formats.dump(obj, out / name)
            timing.append({"page": str(out), "seconds": round(time.time() - t, 2)})
            print(out, timing[-1]["seconds"], flush=True)
    (args.out / "timing.json").write_text(json.dumps(timing, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
