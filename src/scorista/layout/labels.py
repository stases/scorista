"""Training boxes of the layout detector, derived from a page's layout (`generator.layout`).

Classes and their boxes, in the pixels of the rendered page:

* `system`: the staff-line extent of all staves of a system (top line of its first staff to
  the bottom line of its last, left end to right end of the staff lines).
* `staff`: one staff of a system, from its top line to its bottom line (line centres), over
  the staff's whole width in the system.
* `bar`: one staff in one bar, from printed barline to printed barline, staff height. A
  courtesy signature after the last barline of a system is outside the last bar.
* `barline`: one box per stroke of a printed barline, with its vertical ink span, widened
  about its centre to at least `BARLINE_WIDTH` staff spaces. Pieces of one barline less than
  `BARLINE_JOIN` staff spaces apart (where a word or a dashed line crosses it) are one stroke,
  so a barline drawn through a group is one box; barlines drawn per staff are one box per
  staff. The line that joins the staves at the start of a system is a barline too.
* `bracket`, `brace`: the group symbols (a square bracket is a bracket; a plain line is not
  labelled).
* `text_<kind>`: text runs by role (`ROLE_CLASS`). Dynamics and directions are one class,
  `text_expression`: the scores encode the same words ("cresc.", "espress.") either way.
  Expression runs on one line less than `EXPRESSION_JOIN` staff spaces apart are one box
  ("f" and "p" printed as "fp").
* Staves of fewer than five lines (a one-line percussion staff) get a staff box of the
  nominal height of four staff spaces about their lines' centre, and bars, when the page is
  given (`short_staves`).

All boxes are upright: on a tilted page a staff box is the box that encloses the tilted staff.
"""

from __future__ import annotations

CLASSES = (
    "system",
    "staff",
    "bar",
    "barline",
    "bracket",
    "brace",
    "text_title",
    "text_composer",
    "text_tempo",
    "text_instrument",
    "text_expression",
    "text_lyric",
    "text_bar_number",
    "text_other",
)
CLASS_ID = {name: i for i, name in enumerate(CLASSES)}
ROLE_CLASS = {
    "title": "text_title",
    "composer": "text_composer",
    "tempo": "text_tempo",
    "instrument_name": "text_instrument",
    "instrument_name_abbreviated": "text_instrument",
    "dynamic": "text_expression",
    "direction": "text_expression",
    "lyric": "text_lyric",
    "bar_number": "text_bar_number",
    "other": "text_other",
}
GROUP_CLASS = {"bracket": "bracket", "square": "bracket", "brace": "brace"}
BARLINE_WIDTH = 1.0  # staff spaces
BARLINE_JOIN = 1.0  # staff spaces
EXPRESSION_JOIN = 0.5  # staff spaces


def staff_box(staff) -> tuple:
    return (staff.x0, staff.line_ys[0], staff.x1, staff.line_ys[-1])


def barline_boxes(barline, space: float) -> list[tuple]:
    """One box per stroke (spans less than BARLINE_JOIN staff spaces apart joined): the
    stroke's vertical span, the barline's ink extent widened about its centre to at least
    BARLINE_WIDTH staff spaces."""
    half = BARLINE_WIDTH * space / 2
    x0 = min(barline.box[0], barline.x - half)
    x1 = max(barline.box[2], barline.x + half)
    strokes = []
    for y0, y1 in sorted(barline.spans):
        if strokes and y0 - strokes[-1][1] < BARLINE_JOIN * space:
            strokes[-1][1] = max(strokes[-1][1], y1)
        else:
            strokes.append([y0, y1])
    return [(x0, y0, x1, y1) for y0, y1 in strokes]


def join_on_line(boxes: list, gap: float) -> list:
    """Boxes that overlap vertically by more than half the smaller height and lie less than
    `gap` apart horizontally, joined into one."""
    out = []
    for b in sorted(boxes):
        for k, o in enumerate(out):
            overlap = min(b[3], o[3]) - max(b[1], o[1])
            near = b[0] - o[2] < gap and o[0] - b[2] < gap
            if near and overlap > 0.5 * min(b[3] - b[1], o[3] - o[1]):
                out[k] = (min(b[0], o[0]), min(b[1], o[1]), max(b[2], o[2]), max(b[3], o[3]))
                break
        else:
            out.append(tuple(b))
    return out


def short_staves(page, space: float) -> dict[int, list]:
    """{system index: [layout.Staff]} of the staves drawn with fewer than five lines on a
    parsed page (`svglabels.Page`): five nominal lines one staff space apart about the
    drawn lines' centre, over the staff's extent in the system."""
    from scorista.generator.layout import Staff

    rows = {}
    for si in page.staves.values():
        if len(si.line_ys) in (0, 5):
            continue
        yc = sum(si.line_ys) / len(si.line_ys)
        key = (si.system, round(yc))
        r = rows.get(key)
        if r is None:
            rows[key] = Staff(-1, [yc + (k - 2) * space for k in range(5)], si.x0, si.x1)
        else:
            r.x0, r.x1 = min(r.x0, si.x0), max(r.x1, si.x1)
    out = {}
    for (system, _), staff in sorted(rows.items(), key=lambda t: (t[0][0], t[0][1])):
        out.setdefault(system, []).append(staff)
    return out


def page_boxes(layout, short: dict | None = None) -> list[tuple[int, tuple]]:
    """[(class id, (x0, y0, x1, y1))] of every training box of a `PageLayout`, with the
    staves of fewer than five lines in `short` (`short_staves`) as staff rows."""
    out = []

    def add(name, box):
        out.append((CLASS_ID[name], tuple(float(v) for v in box)))

    space = layout.staff_space
    rows = {}
    for system in layout.systems:
        drawn = system.staves + (short or {}).get(system.index, [])
        staves = sorted((staff_box(s) for s in drawn), key=lambda b: b[1])
        rows[system.index] = staves
        add(
            "system",
            (
                min(b[0] for b in staves),
                staves[0][1],
                max(b[2] for b in staves),
                staves[-1][3],
            ),
        )
        for b in staves:
            add("staff", b)
        for g in system.groups:
            if g.kind in GROUP_CLASS:
                add(GROUP_CLASS[g.kind], g.box)
    for bar in layout.bars:
        for _, y0, _, y1 in rows.get(bar.system, []):
            add("bar", (bar.x0, y0, bar.x1, y1))
    for barline in layout.barlines:
        for box in barline_boxes(barline, space):
            add("barline", box)
    expression = []
    for t in layout.texts:
        if ROLE_CLASS[t.role] == "text_expression":
            expression.append(t.box)
        else:
            add(ROLE_CLASS[t.role], t.box)
    for box in join_on_line(expression, EXPRESSION_JOIN * space):
        add("text_expression", box)
    return out
