"""Draw label boxes and staff-position numbers onto a rendered page."""

from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

COLOURS = {
    "notehead": (220, 30, 30), "rest": (0, 150, 0), "accidental": (230, 120, 0),
    "keyAccidental": (180, 90, 0), "keySig": (120, 60, 0), "clef": (140, 0, 200),
    "timeSig": (0, 120, 200), "barline": (0, 170, 170), "stem": (60, 60, 255),
    "beam": (0, 90, 160), "flag": (200, 0, 140), "dot": (255, 0, 255),
    "tie": (100, 160, 0), "slur": (0, 160, 90), "ledgerLine": (255, 140, 140),
}
OTHER = (150, 150, 150)


def _font(size):
    for path in ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Helvetica.ttc",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default()


def draw_page(img: Image.Image, page, positions: dict, offset=(0, 0), show=None, structure=True):
    """positions: label id -> dict(geo=int, sym=int|None).  Returns a new RGB image."""
    out = img.convert("RGB").copy()
    d = ImageDraw.Draw(out)
    ox, oy = offset
    space = _space(page)
    f = _font(max(10, int(space * 0.9)))
    sh = lambda b: (b[0] - ox, b[1] - oy, b[2] - ox, b[3] - oy)

    if structure:
        for s in page.systems:
            if s["box"]:
                d.rectangle(sh(_pad(s["box"], space * 0.6)), outline=(255, 200, 0), width=2)
        for m in page.measures.values():
            if m["box"]:
                d.rectangle(sh(_pad(m["box"], space * 0.3)), outline=(0, 200, 255), width=1)
    for lab in page.labels:
        if show is not None and lab.cls not in show:
            continue
        col = COLOURS.get(lab.cls, OTHER)
        d.rectangle(sh(lab.box), outline=col, width=1)
        if lab.cls == "notehead" and lab.id in positions:
            p = positions[lab.id]
            ok = p.get("sym") is None or p["sym"] == p["geo"]
            txt = str(p["geo"]) if ok else f"{p['geo']}/{p['sym']}"
            if not ok:
                d.rectangle(sh(_pad(lab.box, 3)), outline=(255, 0, 0), width=3)
            x, y = lab.box[2] + 2 - ox, lab.box[1] - space * 0.9 - oy
            d.text((x, y), txt, fill=(200, 0, 0) if ok else (255, 0, 0), font=f)
    return out


def _pad(b, p):
    return (b[0] - p, b[1] - p, b[2] + p, b[3] + p)


def _space(page):
    for si in page.staves.values():
        if len(si.line_ys) == 5:
            return (si.line_ys[-1] - si.line_ys[0]) / 4
    return 20.0
