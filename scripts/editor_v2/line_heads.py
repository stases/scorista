"""Stress the deployed reader with matched open and filled noteheads on lines and spaces.

Run on a compute node with the existing generator and inference dependencies.
Render a fresh single staff each time, supply the true staff lines to the reader,
and report head type separately from staff position. No scan or reference score
is used. The widest lines and largest ink spread are deliberate stress cases.
"""

import argparse
import csv
import random
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

import cv2
import numpy as np
from PIL import Image

from scorista import engraving, infer
from scorista.generator import render, svglabels
from scorista.pipeline.marks import decode
from scorista.reader.predict import Staff


def music(order, kind):
    duration = 2 if kind == "half" else 1
    meter = f"<time><beats>{2 * duration}</beats><beat-type>4</beat-type></time>"
    attributes = (
        f"<attributes><divisions>1</divisions>{meter}"
        "<clef><sign>G</sign><line>2</line></clef></attributes>"
    )
    bars = []
    for i in range(0, len(order), 2):
        notes = []
        for position in order[i : i + 2]:
            octave, step = divmod(6 + position, 7)  # treble clef middle line is B4
            notes.append(
                f"<note><pitch><step>{'CDEFGAB'[step]}</step><octave>{4 + octave}</octave>"
                f"</pitch><duration>{duration}</duration><type>{kind}</type></note>"
            )
        bars.append(f'<measure number="{i // 2 + 1}">{attributes}{"".join(notes)}</measure>')
        attributes = ""
    return (
        '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name/>'
        f'</score-part></part-list><part id="P1">{"".join(bars)}</part></score-partwise>'
    )


def draw(font, order, kind, thickness):
    tk = render.make_toolkit(
        font,
        dict(
            breaks="none",
            pageWidth=1800,
            pageHeight=600,
            adjustPageHeight=True,
            pageMarginTop=80,
            pageMarginBottom=80,
            header="none",
        ),
    )
    if not tk.loadData(music(order, kind)):
        raise ValueError(tk.getLog())
    root = ElementTree.fromstring(tk.renderToSVG(1))
    units = engraving.units_per_space(root)
    zoom = 20 / (units / 10)  # the reader sees 20 pixels per staff space
    for group in root.iter():
        if group.get("class", "").split(" ")[0] in ("staff", "ledgerLines"):
            for path in group.findall("{http://www.w3.org/2000/svg}path"):
                path.set("stroke-width", str(round(thickness * units)))
    page = svglabels.parse_page(ElementTree.tostring(root, encoding="unicode"), zoom)
    rows = list(page.staves.values())
    ys = rows[0].line_ys
    staff = Staff.from_box([rows[0].x0, ys[0], rows[-1].x1, ys[-1]])
    heads = sorted([h for h in page.labels if h.note_id and h.box], key=lambda h: h.box[0])
    for pos, head in zip(order, heads, strict=True):
        if abs((head.box[1] + head.box[3]) / 2 - ys[2] + pos * 10) > 2.5:
            raise ValueError("Engraved positions differ from the requested scale")
    return np.asarray(render.rasterise(page.svg(), zoom).convert("L")), staff, heads


def measure(reader, image, staff, heads, order, spread):
    if spread:
        size = 2 * spread + 1
        image = cv2.erode(image, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size)))
    detections = reader.read(Image.fromarray(image), [staff])
    found = [d for d in detections if d["cls"].startswith("notehead.")]
    for pos, head in zip(order, heads, strict=True):
        x = (head.box[0] + head.box[2]) / 2
        nearby = [d for d in found if abs(x - (d["box"][0] + d["box"][2]) / 2) < 10]
        best = max(nearby, key=lambda d: d["score"], default=None)
        zone = "space" if pos % 2 else "line"
        cls = decode(best["cls"])[0] if best else "missing"
        yield pos, zone, cls, best


def run(reader, output):
    totals = Counter()
    for font in ("Bravura", "Leipzig", "Leland", "Gootville"):
        for seed in range(3):
            order = list(range(-6, 8))
            random.Random(seed).shuffle(order)
            for kind in ("half", "quarter"):
                wanted = "notehead.half" if kind == "half" else "notehead.black"
                for width in (0.08, 0.20, 0.32):
                    image, staff, heads = draw(font, order, kind, width)
                    for spread in range(4):
                        for pos, zone, cls, best in measure(
                            reader, image, staff, heads, order, spread
                        ):
                            placed = best is not None and best["position"] == pos
                            totals[width, spread, zone, wanted, cls, placed] += 1
    writer = csv.writer(output)
    writer.writerow(["line_width", "spread_px", "placement", "wanted", "read", "position_ok", "n"])
    for row, count in sorted(totals.items()):
        writer.writerow([*row, count])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path)
    args = parser.parse_args()
    run(infer.load(args.models, provider="cpu", threads=2), sys.stdout)
