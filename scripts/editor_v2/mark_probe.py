"""Ask the exported reader for classes at a known box on a held-out rendered quartet page."""

from __future__ import annotations

import json
import math
import os
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from measure import MODELS, gray_image, rendered_sample, run_folder, sample_ms

from scorista import infer
from scorista.formats.geometry import LayoutIndex, measured_position
from scorista.pipeline.read import to_reader_staff
from scorista.reader import predict as rp
from scorista.reader.strips_v2 import training_class


def anchor_classes(output, box, names, k):
    """Select an anchor by overlap times winner score. Return nothing without region support."""
    cx, cy, w, h = output[:4]
    x0, y0, x1, y1 = box
    iw = np.maximum(0, np.minimum(cx + w / 2, x1) - np.maximum(cx - w / 2, x0))
    ih = np.maximum(0, np.minimum(cy + h / 2, y1) - np.maximum(cy - h / 2, y0))
    overlap = iw * ih / np.maximum(1e-8, w * h + (x1 - x0) * (y1 - y0) - iw * ih)
    scores = output[4:].max(axis=0)
    eligible = (scores > rp.SCORE_MIN) & (overlap >= 0.35)
    if not eligible.any():
        return []
    anchor = np.argmax(np.where(eligible, scores * overlap, -1))
    v = output[4:, anchor]
    return [(names[c], float(v[c])) for c in np.argsort(-v, kind="stable")[:k]]


def probe(models, full, strip, box, tight):
    x0, y0, x1, y1 = box
    xa = max(0, math.floor((x0 - strip.staff.x0) * strip.scale))
    xb = min(strip.width, math.ceil((x1 - strip.staff.x0) * strip.scale))
    xc = (x0 + x1) / 2
    top, bottom = strip.staff.top(xc), strip.staff.bottom(xc)
    ya, yb = [rp.STAFF_TOP_ROW + (y - top) * 80 / (bottom - top) for y in (y0, y1)]
    if not 0 <= ya < yb <= rp.STRIP_HEIGHT or not 0 < xb - xa <= rp.INPUT_WIDTH:
        return []
    margin = 0 if tight else 80  # four staff spaces at model scale
    left = max(0, xa - margin)
    right = min(strip.width, xb + margin)
    if right - left > rp.INPUT_WIDTH:
        left = min(xa, max(0, (xa + xb - rp.INPUT_WIDTH) // 2))
        right = left + rp.INPUT_WIDTH
    chip = full[:, left:right].copy()
    if tight:
        chip[: math.floor(ya), :] = 255
        chip[math.ceil(yb) :, :] = 255
    batch, [(dx, dy)] = rp.window_batch([chip])
    (pred,) = models.reader.run(None, {"images": infer.to_input(batch)})
    return anchor_classes(
        pred[0], (xa - left + dx, ya + dy, xb - left + dx, yb + dy), models.reader_classes, 3
    )


def main():
    data = Path(os.environ["SCORISTA_DATA"])
    out = run_folder(data, sys.argv[1])
    models = infer.load(data / "models" / MODELS, provider="cpu", threads=8)
    scores = rendered_sample(data)
    rows = []
    for sid, path in scores.items():
        page = path.parent
        layout = json.loads((page / "layout.json").read_text())
        idx = LayoutIndex(layout)
        symbols = json.loads((page / "symbols.json").read_text())
        groups = defaultdict(list)
        for m in symbols["marks"]:
            if m["staff"] not in idx.staves:
                continue
            cls = training_class(m["cls"], m["position"])
            if cls not in models.reader_classes.values():
                continue
            fam = m["cls"].split(".")[0]
            bucket = (
                fam
                if fam in ("notehead", "rest")
                else ("stroke" if fam in ("stem", "beam", "ledger") else "other")
            )
            groups[bucket].append(m)
        rng = random.Random(sid)
        image = gray_image(path)
        strips = {}
        for group, marks in sorted(groups.items()):
            for m in rng.sample(marks, min(3, len(marks))):
                st = idx.staves[m["staff"]]
                if st["id"] not in strips:
                    strip = rp.strip_of(to_reader_staff(st))
                    strips[st["id"]] = (np.asarray(rp.cut_strip(image, strip)), strip)
                full, strip = strips[st["id"]]
                for tight in (True, False):
                    ms, ranked = sample_ms(probe, models, full, strip, m["box"], tight)
                    rows.append(
                        dict(
                            score=sid,
                            mark=m["id"],
                            group=group,
                            tight=tight,
                            expected=training_class(m["cls"], m["position"]),
                            snap=measured_position(st, m["box"]),
                            position=m["position"],
                            ranked=ranked,
                            ms=ms,
                        )
                    )
    (out / "class-probe.json").write_text(json.dumps(rows))
    print("trials", len(rows), flush=True)


if __name__ == "__main__":
    main()
