"""Why the layout detector's count scores are below its box scores.

    python scripts/layout_counts_analysis.py predict --weights W --data D --out O
        Detections (score >= 0.01) on the clean and damaged validation pages and on the 70
        real validation scans, with the references, to O/predictions.json (GPU if present).
    python scripts/layout_counts_analysis.py analyse --out O [--draw N]
        Count scores per score threshold and post-processing (O/scores.json), the causes of
        every wrong count on the rendered pages (O/causes.json), the count differences on the
        real scans, and overlays of N failing pages per set in O/failures/.

Counting is `scorista.layout.counts`: systems, then staff rows inside each system, then bars
inside each row, with boxes of one object counted once. Causes are found by matching the
counted predicted objects to the references in one dimension: in a row, a predicted bar that
covers two true bars is a merge (a missed barline), two predicted bars inside one true bar a
split (an extra barline); the same for staff rows in a system and systems on a page.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
from pathlib import Path

import numpy as np

from scorista.layout import counts
from scorista.layout.labels import CLASS_ID, CLASSES

SETS = ("val", "val_damaged", "real")
STRUCTURE = ("system", "staff", "bar", "barline", "bracket", "brace")
THRESHOLDS = [0.01, 0.02, 0.03] + [round(t, 2) for t in np.arange(0.05, 0.81, 0.05)]


def read_yolo(path: Path, w: int, h: int) -> list:
    out = []
    for line in path.read_text().splitlines():
        c, cx, cy, bw, bh = line.split()
        cx, cy, bw, bh = float(cx) * w, float(cy) * h, float(bw) * w, float(bh) * h
        out.append([int(c), cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2])
    return out


def predict(weights: Path, data: Path, out: Path, batch: int = 4) -> None:
    import cv2
    import torch
    from ultralytics.utils.patches import torch_load

    from scorista.layout import real
    from scorista.reader.train import eval_inference

    ckpt = torch_load(weights, map_location="cpu")
    model = (ckpt.get("ema") or ckpt["model"]).float().eval()
    model.set_head_attr(max_det=800)
    if torch.cuda.is_available():
        model = model.cuda()
    end2end = getattr(model, "end2end", False)
    pages = {s: [] for s in SETS}  # (name, grey image, reference)
    for s in ("val", "val_damaged"):
        for img in sorted((data / "images" / s).glob("*.png")):
            g = cv2.imread(str(img), cv2.IMREAD_GRAYSCALE)
            ref = read_yolo(data / "labels" / s / f"{img.stem}.txt", g.shape[1], g.shape[0])
            pages[s].append((img.stem, g, ref))
    pages["real"] = real.load(Path(os.environ["SCORISTA_DATA"]))
    result = {"weights": str(weights), "epoch": ckpt.get("epoch"), "sets": {}}
    for s, items in pages.items():
        rows = []
        for i in range(0, len(items), batch):
            chunk = items[i : i + batch]
            rgb = [cv2.cvtColor(g, cv2.COLOR_GRAY2RGB) for _, g, _ in chunk]
            for (name, g, ref), d in zip(
                chunk, eval_inference(model, rgb, end2end, 800, conf=0.01), strict=True
            ):
                d = d[d[:, 4].argsort()[::-1]]
                rows.append(
                    {
                        "name": name,
                        "size": [g.shape[1], g.shape[0]],
                        "pred": [[int(r[5]), *map(float, r[:4]), float(r[4])] for r in d],
                        "ref": ref,
                    }
                )
        result["sets"][s] = rows
        print(s, len(rows), "pages", flush=True)
    (out / "predictions.json").write_text(json.dumps(result))


# ---------------------------------------------------------------------------------------------


def boxes_at(pred: list, t: float, nms: float | None = None) -> list:
    """[(class, box)] of detections with score >= t, by descending score; with `nms`, a
    per-class non-maximum suppression at that IoU first."""
    kept = [(p[0], tuple(p[1:5])) for p in pred if p[5] >= t]
    if nms is None:
        return kept
    out = []
    for c, b in kept:
        if all(c2 != c or iou(b, b2) < nms for c2, b2 in out):
            out.append((c, b))
    return out


def iou(a, b) -> float:
    w = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-9)


def raw_counts(boxes) -> list:
    """The counting without its merging of overlapping boxes (every box counts)."""
    of = {c: [b for k, b in boxes if k == CLASS_ID[c]] for c in ("system", "staff", "bar")}
    out = []
    for sb in sorted(of["system"], key=lambda b: b[1]):
        rows = sorted((b for b in of["staff"] if counts._inside(b, sb)), key=lambda b: b[1])
        bars = [0] * len(rows)
        for b in of["bar"]:
            if counts._inside(b, sb) and rows:
                k = max(
                    range(len(rows)),
                    key=lambda i: counts._overlap(b[1], b[3], rows[i][1], rows[i][3]),
                )
                bars[k] += 1
        out.append(bars)
    return out


def rows_from_bars(boxes) -> list:
    """The counting, with staff rows also taken from bar boxes: a row of bars whose staff box
    is missing still counts as a staff row."""
    sid, bid = CLASS_ID["staff"], CLASS_ID["bar"]
    systems = [b for c, b in boxes if c == CLASS_ID["system"]]
    extra = []
    for c, b in boxes:
        if c == bid:
            for sb in systems:
                if counts._inside(b, sb):
                    extra.append((sid, (sb[0], b[1], sb[2], b[3])))
                    break
    return counts.page_counts(boxes + extra)  # staff boxes first: they win the merge


def bars_from_barlines(boxes) -> list:
    """The counting, with the bars of a row counted as the distinct barline boxes crossing
    the row (the system's start line included) minus one."""
    out = []
    lines = [b for c, b in boxes if c == CLASS_ID["barline"]]
    for sb, rows, _ in structure(boxes):
        row_bars = []
        for r in rows:
            xs = counts._distinct(
                [
                    b
                    for b in lines
                    if counts._inside(b, sb)
                    and counts._overlap(b[1], b[3], r[1], r[3]) > counts.SAME
                ],
                lambda a, b: counts._overlap(a[0], a[2], b[0], b[2]) > counts.SAME,
            )
            row_bars.append(max(len(xs) - 1, 0))
        out.append(row_bars)
    return out


def truth(row: dict, set_name: str):
    if set_name == "real":
        return row["ref"]
    return counts.page_counts([(r[0], tuple(r[1:])) for r in row["ref"]])


def scores_for(rows, set_name, t, nms=None, rule=counts.page_counts) -> dict:
    pred = [rule(boxes_at(r["pred"], t, nms)) for r in rows]
    return counts.count_scores(pred, [truth(r, set_name) for r in rows])


def conditional(rows, set_name, t, nms=None) -> dict:
    """Staves right among systems compared (page system count right) and bars right among
    rows compared (system staff count right): what the chained scores hide."""
    sys_cmp = sys_ok = row_cmp = row_ok = 0
    diffs = collections.Counter()
    for r in rows:
        p, q = counts.page_counts(boxes_at(r["pred"], t, nms)), truth(r, set_name)
        diffs[f"systems {len(p) - len(q):+d}"] += 1
        if len(p) != len(q):
            continue
        for a, b in zip(p, q, strict=True):
            sys_cmp += 1
            diffs[f"staves {len(a) - len(b):+d}"] += 1
            if len(a) != len(b):
                continue
            sys_ok += 1
            for x, y in zip(a, b, strict=True):
                row_cmp += 1
                row_ok += x == y
                diffs[f"bars {x - y:+d}"] += 1
    return {
        "staves_right_given_systems_right": sys_ok / max(sys_cmp, 1),
        "systems_compared": sys_cmp,
        "bars_right_given_staves_right": row_ok / max(row_cmp, 1),
        "rows_compared": row_cmp,
        "differences": dict(sorted(diffs.items())),
    }


def interval_causes(pred: list, ref: list, lo: int, hi: int) -> collections.Counter:
    """Causes of a count difference between predicted and true objects along one axis
    (coordinates lo, hi of the boxes): merge, split, missed, extra."""
    c = collections.Counter()

    def covers(a, b):  # a covers more than half of b
        return counts._overlap(a[lo], a[hi], b[lo], b[hi]) * min(
            a[hi] - a[lo], b[hi] - b[lo]
        ) > 0.5 * (b[hi] - b[lo])

    used_p, used_r = set(), set()
    for i, p in enumerate(pred):
        inside = [j for j, r in enumerate(ref) if covers(p, r)]
        if len(inside) >= 2:
            c["merge"] += len(inside) - 1
            used_p.add(i)
            used_r.update(inside)
    for j, r in enumerate(ref):
        inside = [i for i, p in enumerate(pred) if i not in used_p and covers(r, p)]
        if len(inside) >= 2:
            c["split"] += len(inside) - 1
            used_r.add(j)
            used_p.update(inside)
    for j, r in enumerate(ref):
        if j not in used_r and not any(covers(p, r) or covers(r, p) for p in pred):
            c["missed"] += 1
    for i, p in enumerate(pred):
        if i not in used_p and not any(covers(p, r) or covers(r, p) for r in ref):
            c["extra"] += 1
    return c


def structure(boxes):
    """Systems top to bottom, each with its staff rows and each row's bar boxes, as counted."""
    of = {c: [b for k, b in boxes if k == CLASS_ID[c]] for c in ("system", "staff", "bar")}
    systems = sorted(counts._distinct(of["system"], counts._same_box), key=lambda b: b[1])
    out = []
    for sb in systems:
        staves = [b for b in of["staff"] if counts._inside(b, sb)]
        rows = sorted(
            counts._distinct(
                staves, lambda a, b: counts._overlap(a[1], a[3], b[1], b[3]) > counts.SAME
            ),
            key=lambda b: b[1],
        )
        bars = [[] for _ in rows]
        for b in of["bar"]:
            if not counts._inside(b, sb) or not rows:
                continue
            k = max(
                range(len(rows)), key=lambda i: counts._overlap(b[1], b[3], rows[i][1], rows[i][3])
            )
            if counts._overlap(b[1], b[3], rows[k][1], rows[k][3]) > counts.SAME and not any(
                counts._overlap(b[0], b[2], o[0], o[2]) > counts.SAME for o in bars[k]
            ):
                bars[k].append(b)
        out.append((sb, rows, bars))
    return out


def causes(rows, t, nms=None) -> dict:
    """Causes of the wrong counts on rendered pages, per level."""
    out = {
        "systems": collections.Counter(),
        "staves": collections.Counter(),
        "bars": collections.Counter(),
    }
    staff_outside = 0
    for r in rows:
        ref = [(x[0], tuple(x[1:])) for x in r["ref"]]
        pred = boxes_at(r["pred"], t, nms)
        P, Q = structure(pred), structure(ref)
        if len(P) != len(Q):
            out["systems"] += interval_causes([s for s, _, _ in P], [s for s, _, _ in Q], 1, 3)
            continue
        for (ps, prows, pbars), (_, qrows, qbars) in zip(P, Q, strict=True):
            if len(prows) != len(qrows):
                out["staves"] += interval_causes(prows, qrows, 1, 3)
                staff_outside += sum(
                    1
                    for c, b in pred
                    if c == CLASS_ID["staff"]
                    and not counts._inside(b, ps)
                    and counts._overlap(b[1], b[3], ps[1], ps[3]) > 0.5
                )
                continue
            for pb, qb in zip(pbars, qbars, strict=True):
                if len(pb) != len(qb):
                    out["bars"] += interval_causes(pb, qb, 0, 2)
    res = {k: dict(v) for k, v in out.items()}
    res["staves"]["staff boxes outside their system box (centre)"] = staff_outside
    return res


def draw_failure(row, set_name, t, path: Path, data: Path | None) -> None:
    import cv2
    from PIL import Image, ImageDraw

    from scorista.layout.look import draw

    if set_name == "real":
        from scorista.layout import real

        img = None
        for p in real.validation_pages(Path(os.environ["SCORISTA_DATA"])):
            if p["name"] == row["name"]:
                g = cv2.imread(str(p["image"]), cv2.IMREAD_GRAYSCALE)
                img = cv2.resize(g, tuple(row["size"]), interpolation=cv2.INTER_AREA)
    else:
        img = cv2.imread(
            str(data / "images" / set_name / f"{row['name']}.png"), cv2.IMREAD_GRAYSCALE
        )
    boxes = [(c, b) for c, b in boxes_at(row["pred"], t) if CLASSES[c] in STRUCTURE]
    im = draw(Image.fromarray(img), boxes)
    d = ImageDraw.Draw(im)
    p, q = counts.page_counts(boxes_at(row["pred"], t)), truth(row, set_name)
    d.text((10, 10), f"pred {p}", fill=(200, 0, 0))
    d.text((10, 26), f"true {q}", fill=(0, 120, 0))
    im.save(path)


def analyse(out: Path, n_draw: int, data: Path | None) -> None:
    pred = json.loads((out / "predictions.json").read_text())
    sets = pred["sets"]
    report = {"weights": pred["weights"], "epoch": pred["epoch"], "scores": {}}
    variants = {
        "counting as in training": dict(rule=counts.page_counts, nms=None),
        "every box counts (no merging)": dict(rule=raw_counts, nms=None),
        "per-class NMS 0.5, then counting": dict(rule=counts.page_counts, nms=0.5),
        "staff rows also from bar boxes": dict(rule=rows_from_bars, nms=None),
        "bars from barline boxes": dict(rule=bars_from_barlines, nms=None),
    }
    for s, rows in sets.items():
        report["scores"][s] = {
            v: {str(t): scores_for(rows, s, t, kw["nms"], kw["rule"]) for t in THRESHOLDS}
            for v, kw in variants.items()
        }
    # the threshold chosen on the clean rendered validation pages only
    chosen = {}
    for v in variants:
        tab = report["scores"]["val"][v]
        chosen[v] = max(THRESHOLDS, key=lambda t, tab=tab: sum(tab[str(t)].values()))
    report["thresholds_chosen_on_val"] = chosen
    best_t = chosen["per-class NMS 0.5, then counting"]
    report["summary"] = {
        s: {"training rule, t=0.25": report["scores"][s]["counting as in training"]["0.25"]}
        | {f"{v}, t={chosen[v]}": report["scores"][s][v][str(chosen[v])] for v in variants}
        for s in sets
    }
    report["conditional"] = {
        s: {
            "t=0.25": conditional(rows, s, 0.25),
            f"t={best_t} NMS": conditional(rows, s, best_t, 0.5),
        }
        for s, rows in sets.items()
    }
    report["causes"] = {
        s: {"t=0.25": causes(sets[s], 0.25), f"t={best_t} NMS": causes(sets[s], best_t, 0.5)}
        for s in ("val", "val_damaged")
    }
    (out / "analysis.json").write_text(json.dumps(report, indent=1))
    print(
        json.dumps(
            {
                k: report[k]
                for k in ("thresholds_chosen_on_val", "summary", "conditional", "causes")
            },
            indent=1,
        )
    )
    fail = out / "failures"
    fail.mkdir(exist_ok=True)
    for s, rows in sets.items():
        wrong = [
            r
            for r in rows
            if counts.count_scores([counts.page_counts(boxes_at(r["pred"], 0.25))], [truth(r, s)])[
                "bars_exact"
            ]
            < 1
        ]
        print(s, "pages with a wrong count at t=0.25:", len(wrong), "of", len(rows))
        for r in wrong[:: max(1, len(wrong) // n_draw)][:n_draw]:
            draw_failure(r, s, 0.25, fail / f"{s}_{r['name']}.png", data)


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("cmd", choices=["predict", "analyse"])
    ap.add_argument("--weights", type=Path)
    ap.add_argument("--data", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--draw", type=int, default=4)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    if a.cmd == "predict":
        predict(a.weights, a.data, a.out)
    else:
        analyse(a.out, a.draw, a.data)


if __name__ == "__main__":
    main()
