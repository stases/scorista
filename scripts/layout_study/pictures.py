"""Plot labelled and fitted boundaries on selected page failures."""

import argparse
import csv
import gzip
import json
import os
from itertools import accumulate
from pathlib import Path

from measure_layout import VIEWS, selection, split_ids
from PIL import Image, ImageDraw, ImageFont

from scorista.layout import counts
from scorista.layout.labels import CLASS_ID, CLASSES
from scorista.pipeline import layout

GREEN = (0, 130, 75)
RED = (213, 30, 59)
BLUE = (0, 105, 211)


def failure(r):
    true, fit = r["structure"], r["fitted"]
    if r.get("error"):
        return "fit-error", 0
    if len(true) != len(fit):
        return "grouping", 0
    offset = 0
    for t, p in zip(true, fit, strict=True):
        if len(t) != len(p):
            return "staff-count", offset
        for i, (a, b) in enumerate(zip(t, p, strict=True)):
            if a != b:
                return "extra-boundary" if b > a else "missing-boundary", offset + i
        offset += len(t)
    pred = counts.page_counts(
        [(CLASS_ID[b["cls"]], b["box"]) for b in r["boxes"] if b["score"] >= 0.25]
    )
    if pred != true:
        offset = 0
        for t, p in zip(true, pred, strict=False):
            if t != p:
                return "detector-only", offset
            offset += len(t)
        return "detector-only", 0
    return None, 0


def picture(r, ds, dest, group, index, number):
    with Image.open(ds / "images" / r["view"] / (r["name"] + ".png")) as im:
        im = im.convert("RGB")
    rows = sorted([b for c, b in r["truth"] if c == 1], key=lambda b: b[1] + b[3])
    if group == "staff-count":
        for i, (x0, y0, x1, y1) in enumerate(rows):
            if all(
                abs(layout.middle(st, (x0 + x1) / 2) - (y0 + y1) / 2) > 1.5 * st["staff_space"]
                for st in r["staves"]
            ):
                index = i
                break
    if group == "grouping":

        def cuts(systems):
            return set(accumulate(map(len, systems[:-1])))

        index = min(cuts(r["structure"]) ^ cuts(r["fitted"]), default=0)
    target = rows[min(index, len(rows) - 1)]
    cy = (target[1] + target[3]) / 2
    annotated = im.copy()
    d = ImageDraw.Draw(annotated)
    for c, b in r["truth"]:
        if c == 0:
            d.rectangle(b, outline=GREEN, width=3)
    for st in r["staves"]:
        d.line([tuple(p) for p in st["lines"][2]], fill=RED, width=2)
    offset = 0
    for system in r["fitted"]:
        if system:
            first, last = r["staves"][offset], r["staves"][offset + len(system) - 1]
            x = max(3, min(layout.x_range(first)[0], layout.x_range(last)[0]) - 10)
            d.line((x, layout.top(first, x), x, layout.bottom(last, x)), fill=RED, width=5)
        offset += len(system)
    for box in r["boxes"]:
        if box["cls"] == "system" and box["score"] >= 0.25:
            d.rectangle(box["box"], outline=(162, 86, 203), width=2)
    d.rectangle(
        [0, max(0, cy - 36), im.width - 1, min(im.height - 1, cy + 36)], outline=BLUE, width=3
    )
    annotated.thumbnail((390, 525))
    canvas = Image.new("RGB", (1220, 570), "white")
    canvas.paste(annotated, (5, 36))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(17)
    draw.text((5, 5), f"{number:02} {group} | {r['name']} | {r['view']}", fill="black", font=font)
    xmin, xmax = target[0], target[2]
    band = min(70, max(32, round(target[3] - target[1])))
    rect = (
        int(max(0, xmin - 12)),
        int(max(0, cy - band)),
        int(min(im.width, xmax + 12)),
        int(min(im.height, cy + band)),
    )
    detail = im.copy()
    dr = ImageDraw.Draw(detail)
    # Use the nearest labelled staff for assignment on skewed pages.
    for c, b in r["truth"]:
        if c == 2 and min(
            range(len(rows)), key=lambda i: abs(rows[i][1] + rows[i][3] - b[1] - b[3])
        ) == min(index, len(rows) - 1):
            for x in (b[0], b[2]):
                dr.line((x, cy - band, x, cy - band / 3), fill=GREEN, width=3)
    if r["staves"]:
        st = min(r["staves"], key=lambda st: abs(layout.middle(st, (xmin + xmax) / 2) - cy))
        for sy in r["barlines"]:
            for crossing in sy:
                for p in crossing:
                    if p["staff"] == st["id"]:
                        x = p["x"]
                        dr.line((x, cy + band / 3, x, cy + band), fill=RED, width=3)
    for y, base in ((67, im), (245, detail)):
        crop = base.crop(rect)
        crop.thumbnail((810, 146))
        canvas.paste(crop, (403, y))
    draw.text((402, 38), "Selected staff, original pixels", fill="black", font=font)
    draw.text(
        (402, 215),
        "Green ticks: labelled bar edges. Red ticks: fitted barlines.",
        fill="black",
        font=font,
    )
    draw.text(
        (402, 401),
        "Systems: green = label, purple = detector, red = fitted group and staves.",
        fill="black",
        font=font,
    )

    def summary(systems):
        return " / ".join(
            f"{len(s)} st, {min(s, default=0)}-{max(s, default=0)} bars" for s in systems
        )

    draw.text((402, 437), "Score: " + summary(r["structure"])[:90], fill=GREEN, font=font)
    draw.text((402, 465), "Fit: " + summary(r["fitted"])[:90], fill=RED, font=font)
    draw.text(
        (402, 497),
        f"Whole-page input: {r['model_space']:.1f} px/space; " + ", ".join(r["stages"]),
        fill="black",
        font=font,
    )
    if group == "fit-error":
        draw.text((402, 530), r["error"][:90], fill=RED, font=font)
    canvas.save(dest, quality=91)


def text_picture(r, ds, dest, case):
    pred = [b for b in r["boxes"] if b["score"] >= 0.25]
    for cls, box in r["truth"]:
        if CLASSES[cls] != case["label"]:
            continue
        best = max(pred, key=lambda b: layout.iou(box, b["box"]), default=None)
        same = [layout.iou(box, b["box"]) for b in pred if b["cls"] == case["label"]]
        if (
            best
            and best["cls"] == case["prediction"]
            and layout.iou(box, best["box"]) >= 0.6
            and max(same, default=0) < 0.5
        ):
            break
    else:
        raise ValueError(f"text error no longer reproduced on {r['name']}")
    with Image.open(ds / "images" / r["view"] / (r["name"] + ".png")) as source:
        im = source.convert("RGB")
    ImageDraw.Draw(im).rectangle(box, outline=GREEN, width=1)
    x0, y0, x1, y1 = box
    crop = im.crop(
        (
            round(max(0, x0 - 65)),
            round(max(0, y0 - 45)),
            round(min(im.width, x1 + 65)),
            round(min(im.height, y1 + 45)),
        )
    )
    crop = crop.resize((crop.width * 2, crop.height * 2))
    crop.thumbnail((850, 330))
    sheet = Image.new("RGB", (900, 390), "white")
    sheet.paste(crop, (8, 54))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(17)
    draw.text((8, 5), f"{case['case']} {r['name']} | clean", fill="black", font=font)
    draw.text(
        (8, 27),
        f"Label {case['label']} | detector {best['cls']} ({best['score']:.2f}) "
        f"| IoU {layout.iou(box, best['box']):.2f}",
        fill="black",
        font=font,
    )
    sheet.save(dest, quality=92)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    ds = Path(os.environ["SCORISTA_DATA"]) / "derived/layout_pages_v1"
    allowed = dict(selection(ds, split_ids()))
    index = Path(__file__).resolve().parents[2] / "docs/layout/run2-inspection.tsv"
    with index.open() as f:
        for case in csv.DictReader(f, delimiter="\t"):
            name, view = case["name"], case["view"]
            if name not in allowed or view not in VIEWS:
                raise ValueError("unapproved page or view in picture index")
            with gzip.open(args.records / view / (name + ".json.gz"), "rt") as record:
                r = json.load(record)
            if (r["name"], r["view"]) != (name, view):
                raise ValueError("measurement and picture index disagree")
            folder = args.out / case["cause"]
            folder.mkdir(parents=True, exist_ok=True)
            n = int(case["case"])
            suffix = "" if case["label"] else "_" + view
            dest = folder / f"{n:02}_{name}{suffix}.jpg"
            if case["label"]:
                text_picture(r, ds, dest, case)
            else:
                group, row = failure(r)
                picture(r, ds, dest, group, row, n)


if __name__ == "__main__":
    main()
