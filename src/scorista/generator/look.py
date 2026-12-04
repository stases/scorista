"""Draw a page folder's stage files onto its page image, from the files alone.

    python -m scorista.generator.look PAGE_FOLDER OUT.png [--crop X0 Y0 X1 Y1] [--scale S]

Staff lines thin teal; cells as outlines with their bar number and running index; barlines
magenta at their crossings, the boxes of their ink intervals; groups orange; text blocks blue with
their role. Marks by family colour: glyph boxes with the class (without its family) and the
staff position; strokes as their outline polygons; curves as the centre curve drawn at their
width; open sides of a span as a short bar across its end. A mark without a cell (leading or
trailing region) has a red box.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from scorista import formats
from scorista.formats import geometry as geo
from scorista.formats.schema import family

from .audit import barline_box

COLOURS = {
    "notehead": (220, 30, 30),
    "rest": (0, 150, 0),
    "accidental": (230, 120, 0),
    "clef": (140, 0, 200),
    "timesig": (0, 120, 200),
    "stem": (60, 60, 255),
    "beam": (0, 90, 160),
    "beamhook": (0, 160, 220),
    "gracebeam": (0, 160, 220),
    "flag": (200, 0, 140),
    "dot": (255, 0, 255),
    "curve": (0, 170, 80),
    "hairpin": (120, 120, 0),
    "ledger": (255, 120, 120),
    "artic": (180, 60, 0),
    "tuplet": (90, 0, 160),
}
OTHER = (110, 110, 110)


def draw(folder: Path, crop=None, scale: float = 1.0) -> Image.Image:
    folder = Path(folder)
    img = Image.open(folder / formats.IMAGE_NAME).convert("RGB")
    layout = formats.load(folder / "layout.json")
    symbols = formats.load(folder / "symbols.json")
    text = formats.load(folder / "text.json") if (folder / "text.json").exists() else None
    idx = formats.LayoutIndex(layout)
    space = min((st["staff_space"] for st in idx.staves.values()), default=20)
    d = ImageDraw.Draw(img, "RGBA")
    small = ImageFont.load_default(max(9, round(space * 0.55)))
    big = ImageFont.load_default(max(11, round(space * 0.8)))

    for system in layout["systems"]:
        for st in system["staves"]:
            for line in st["lines"]:
                d.line([tuple(p) for p in line], fill=(0, 150, 150, 200), width=1)
        for b in system["barlines"]:
            for c in b["crossings"]:
                st = idx.staves[c["staff"]]
                y0 = geo.line_y(st["lines"][0], c["x"])
                y1 = geo.line_y(st["lines"][4], c["x"])
                d.line([(c["x"], y0), (c["x"], y1)], fill=(230, 0, 230, 160), width=1)
            x = b["crossings"][0]["x"]
            for y0, y1 in b["ink"]:
                box = barline_box(b, idx, y0, y1)
                d.rectangle(box, outline=(230, 0, 230, 220), width=1)
            d.text(
                (x + 2, b["ink"][0][0] - 2.2 * space if b["ink"] else 0),
                b["kind"][:6],
                fill=(230, 0, 230),
                font=small,
            )
        for g in system["groups"]:
            d.rectangle(g["box"], outline=(255, 140, 0), width=2)
    for c in layout["cells"]:
        region = idx.cell_region(c["id"])  # the top line left to right, then the bottom line
        half = len(region) // 2
        d.polygon(region[:half] + region[half:][::-1], outline=(0, 160, 0, 220), width=2)
        x0 = idx.cell_x_range(c["id"])[0]
        top = geo.line_y(idx.staves[c["staff"]]["lines"][0], x0)
        bar = c["bar"]
        label = f"{bar['number']}#{bar['index']}" + (f"x{bar['count']}" if bar["count"] > 1 else "")
        d.text((x0 + 3, top - 1.6 * space), label, fill=(0, 120, 0), font=big)
    strings = {b["block"]: b["string"] for b in text["blocks"]} if text else {}
    for t in layout["text_blocks"]:
        d.rectangle(t["box"], outline=(30, 60, 255), width=2)
        d.text(
            (t["box"][0], t["box"][3] + 1),
            f"{t['role']}: {strings.get(t['id'], '')}"[:40],
            fill=(30, 60, 255),
            font=small,
        )

    for m in symbols["marks"]:
        fam = family(m["cls"])
        col = COLOURS.get(fam, OTHER)
        g = m["geometry"]
        if g is None:
            outline = (255, 0, 0) if m["cell"] is None and m["staff"] is not None else col
            d.rectangle(m["box"], outline=outline, width=1)
            name = m["cls"].split(".", 1)[1] if "." in m["cls"] else m["cls"]
            if m["position"] is not None:
                name += f" {m['position']}"
            if fam not in ("notehead", "dot", "stem", "ledger"):
                d.text((m["box"][0], m["box"][3]), name, fill=col, font=small)
            elif fam == "notehead":
                d.text((m["box"][2] + 1, m["box"][1] - 3), str(m["position"]), fill=col, font=small)
        elif g["kind"] == "segments":
            for p, q in g["segments"]:
                d.polygon(
                    geo.stroke_outline(p, q, g["offset"]), outline=col + (255,), fill=col + (60,)
                )
        else:
            pts = [geo.bezier_point(g["points"], t / 24) for t in range(25)]
            d.line(pts, fill=col + (110,), width=max(1, round(g["width"])))
            d.line(pts, fill=col + (255,), width=1)
            for side, p in (("left", pts[0]), ("right", pts[-1])):
                if side in m["open"]:
                    d.line([(p[0], p[1] - space), (p[0], p[1] + space)], fill=(255, 0, 0), width=3)
        if g is not None and m["cell"] is None:
            d.rectangle(m["box"], outline=(255, 0, 0), width=1)
    if crop:  # within the page: nothing of the drawing lies outside it
        x0, y0, x1, y1 = crop
        img = img.crop(
            (
                max(0, round(x0)),
                max(0, round(y0)),
                min(img.width, round(x1)),
                min(img.height, round(y1)),
            )
        )
    if scale != 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    return img


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--crop", type=float, nargs=4)
    ap.add_argument("--scale", type=float, default=1.0)
    args = ap.parse_args(argv)
    draw(args.folder, args.crop, args.scale).save(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
