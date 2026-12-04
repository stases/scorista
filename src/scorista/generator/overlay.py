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


BARLINE_COLOURS = {
    "start": (90, 90, 90),
    "single": (0, 110, 255),
    "double": (0, 180, 120),
    "final": (200, 0, 0),
    "heavy": (120, 0, 0),
    "double_heavy": (120, 0, 0),
    "repeat_start": (230, 120, 0),
    "repeat_end": (170, 0, 200),
    "repeat_both": (255, 0, 160),
    "dashed": (0, 170, 200),
    "double_dashed": (0, 170, 200),
}
ROLE_COLOURS = {
    "title": (200, 0, 0),
    "composer": (150, 0, 120),
    "tempo": (0, 120, 0),
    "instrument_name": (0, 70, 200),
    "instrument_name_abbreviated": (0, 140, 220),
    "dynamic": (230, 110, 0),
    "direction": (120, 80, 0),
    "lyric": (0, 150, 150),
    "bar_number": (110, 110, 110),
}


def draw_layout(img: Image.Image, layout) -> Image.Image:
    """Draw a `layout.PageLayout`: system boxes (yellow), staff lines (red), bars as
    alternating light-blue and light-green bands, trailing regions (magenta band),
    barlines (the system's start line included) as thick strokes along their ink spans in
    one colour per kind with the kind written above, group symbols (grey boxes), and text
    runs as boxes in one colour per role with the role written."""
    base = img.convert("RGB")
    bands = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(bands)
    tops = {s.index: (s.staves[0].line_ys[0], s.staves[-1].line_ys[-1]) for s in layout.systems}
    for i, bar in enumerate(layout.bars):
        y0, y1 = tops[bar.system]
        fill = (0, 160, 255, 45) if i % 2 == 0 else (0, 200, 90, 45)
        d.rectangle((bar.x0, y0, bar.x1, y1), fill=fill)
    for t in layout.trailing:
        y0, y1 = tops[t.system]
        d.rectangle((t.x0, y0 - 6, t.x1, y1 + 6), fill=(255, 0, 255, 70))
    out = Image.alpha_composite(base.convert("RGBA"), bands).convert("RGB")
    d = ImageDraw.Draw(out)
    space = layout.staff_space
    f = ImageFont.load_default(max(10, int(space * 0.9)))
    for s in layout.systems:
        d.rectangle(_pad(s.box, space * 0.8), outline=(255, 200, 0), width=2)
        for st in s.staves:
            for y in st.line_ys:
                d.line((st.x0, y, st.x1, y), fill=(255, 0, 0), width=1)
    for s in layout.systems:
        for g in s.groups:
            d.rectangle(_pad(g.box, 2), outline=OTHER, width=2)
    for b in layout.barlines:
        c = BARLINE_COLOURS.get(b.kind, OTHER)
        for y0, y1 in b.spans:
            d.line((b.x, y0, b.x, y1), fill=c, width=max(3, int(space * 0.3)))
        d.text((b.box[0], b.box[1] - space * 1.1), b.kind, fill=c, font=f)
    for t in layout.texts:
        c = ROLE_COLOURS.get(t.role, OTHER)
        d.rectangle(_pad(t.box, 2), outline=c, width=2)
        d.text((t.box[0], t.box[3] + 2), t.role, fill=c, font=f)
    return out


def _pad(b, p):
    return (b[0] - p, b[1] - p, b[2] + p, b[3] + p)


def _space(page):
    for si in page.staves.values():
        if len(si.line_ys) == 5:
            return (si.line_ys[-1] - si.line_ys[0]) / 4
    return 20.0
