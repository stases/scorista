"""Draw label boxes and staff-position numbers onto a rendered page.

Red noteheads with their position number (a thick red box and `geo/sym` mark a
mismatch), blue stems, dark blue beams, orange accidentals, purple clefs,
light-blue measure boxes, yellow system boxes, grey for the other classes.
"""

from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

COLOURS = {
    "notehead": (220, 30, 30),
    "rest": (0, 150, 0),
    "accidental": (230, 120, 0),
    "keyAccidental": (180, 90, 0),
    "keySig": (120, 60, 0),
    "clef": (140, 0, 200),
    "timeSig": (0, 120, 200),
    "barline": (0, 170, 170),
    "stem": (60, 60, 255),
    "beam": (0, 90, 160),
    "flag": (200, 0, 140),
    "dot": (255, 0, 255),
    "tie": (100, 160, 0),
    "slur": (0, 160, 90),
    "ledgerLine": (255, 140, 140),
}
OTHER = (150, 150, 150)


def draw_page(img: Image.Image, page, positions: dict) -> Image.Image:
    """positions: notehead label id -> dict(geo=int, sym=int|None).  Returns a new RGB image."""
    out = img.convert("RGB").copy()
    d = ImageDraw.Draw(out)
    space = _space(page)
    f = ImageFont.load_default(max(10, int(space * 0.9)))

    for s in page.systems:
        if s["box"]:
            d.rectangle(_pad(s["box"], space * 0.6), outline=(255, 200, 0), width=2)
    for m in page.measures.values():
        if m["box"]:
            d.rectangle(_pad(m["box"], space * 0.3), outline=(0, 200, 255), width=1)
    for lab in page.labels:
        d.rectangle(lab.box, outline=COLOURS.get(lab.cls, OTHER), width=1)
        if lab.cls == "notehead" and lab.id in positions:
            p = positions[lab.id]
            ok = p.get("sym") is None or p["sym"] == p["geo"]
            txt = str(p["geo"]) if ok else f"{p['geo']}/{p['sym']}"
            if not ok:
                d.rectangle(_pad(lab.box, 3), outline=(255, 0, 0), width=3)
            xy = (lab.box[2] + 2, lab.box[1] - space * 0.9)
            d.text(xy, txt, fill=(200, 0, 0) if ok else (255, 0, 0), font=f)
    return out


def _pad(b, p):
    return (b[0] - p, b[1] - p, b[2] + p, b[3] + p)


def _space(page):
    for si in page.staves.values():
        if len(si.line_ys) == 5:
            return (si.line_ys[-1] - si.line_ys[0]) / 4
    return 20.0
