"""Layout geometry of a rendered page: systems and their staves, barlines as objects, bars
bounded by the printed barlines, trailing regions after the last barline of a system, and
text runs with their roles.  All coordinates are PNG pixels, as in `svglabels`.

Conventions:

* A bar's left and right borders are the x of the printed barlines (the centre of the
  barline's ink).  The first bar of a system starts at the system's start line, or where
  the staff lines start when there is none.  Where Verovio draws no barline between two
  bars (the right barline before a repeat start is invisible), the border is the next
  printed barline.
* A courtesy clef, key or time signature printed after the last barline of a system is
  not part of the last bar: Verovio extends that bar's staff lines over it, and that
  stretch, from the barline to the end of the staff lines, is the system's `Trailing`
  region.
* Barline kinds are read from the drawing (strokes, their widths, dashes and repeat dots),
  so they are what is printed after Verovio combines neighbouring barlines (a repeat end
  followed by a repeat start becomes one "repeat_both").  Names follow MEI
  `data.BARRENDITION`, spelled out.  The line that joins the staves at the start of a
  system is a barline of kind "start".
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field

from lxml import etree

from . import staffpos
from .svglabels import Box, Page

# Owner label class -> text role.  The title block (`pgHead`, `pgFoot`) is split by the
# `@label` of each of its <rend>s: Verovio's own header labels them "title", "composer",
# "lyricist"; `pagesettings.edit_score` copies MusicXML `credit-type`s into them.
TEXT_ROLES = {
    "other:label": "instrument_name",
    "other:labelAbbr": "instrument_name_abbreviated",
    "other:tempo": "tempo",
    "other:dynam": "dynamic",
    "other:dir": "direction",
    "other:syl": "lyric",
    "other:mNum": "bar_number",
}
HEAD_ROLES = {"title": "title", "subtitle": "title", "composer": "composer"}
ROLES = (
    "title",
    "composer",
    "tempo",
    "instrument_name",
    "instrument_name_abbreviated",
    "dynamic",
    "direction",
    "lyric",
    "bar_number",
    "other",
)
GROUP_KINDS = {"brace": "brace", "bracket": "bracket", "bracketsq": "square", "line": "line"}
GAP_PX = 1.0  # strokes closer than this vertically are one stroke
# Barline strokes: Verovio draws thin ones 0.15 staff spaces wide by default and up to 0.32
# under the heaviest engraving (`scorista.engraving.RANGES["barline"]`), thick ones 0.5 by
# default but 0.34 seen. Widths inside these bands are ambiguous: the encoded barline (MEI
# measure @left / @right, barLine @form) decides, and a barline it cannot settle raises.
LONE_AMBIGUOUS = (0.25, 0.45)  # staff spaces: a lone stroke below is thin, above heavy
RATIO_AMBIGUOUS = (1.15, 2.0)  # of several strokes, width over the thinnest: below thin
# MEI barline forms -> kinds; "invis" draws nothing
MEI_FORMS = {
    "single": "single",
    "dbl": "double",
    "end": "final",
    "rptstart": "repeat_start",
    "rptend": "repeat_end",
    "rptboth": "repeat_both",
    "heavy": "heavy",
    "dblheavy": "double_heavy",
    "dashed": "dashed",
    "dotted": "dotted",
    "dbldashed": "double_dashed",
    "dbldotted": "double_dotted",
}
# kind -> (strokes, dots left of them, dots right of them) of the plain-stroke kinds
STRUCTURE = {
    "single": (1, False, False),
    "heavy": (1, False, False),
    "double": (2, False, False),
    "double_heavy": (2, False, False),
    "final": (2, False, False),
    "heavy_light": (2, False, False),
    "repeat_end": (2, True, False),
    "repeat_start": (2, False, True),
    "repeat_both": (3, True, True),
}


@dataclass
class Staff:
    """One staff of a system (a row): its five line centres and their extent."""

    n: int  # MEI staff @n
    line_ys: list
    x0: float
    x1: float


@dataclass
class System:
    index: int
    box: Box  # staff-line extent
    ink: Box  # all ink of the system, names and brackets included
    start_x: float  # the start line (centre) or, without one, where the staff lines start
    staves: list  # Staff, top to bottom: the five-line staves drawn in this system
    hidden: list  # MEI staff @n of the score's staves not drawn in this system
    groups: list = field(default_factory=list)  # Group, outermost first


@dataclass
class Barline:
    id: str
    system: int
    measure: str  # MEI measure id
    side: str  # "right", or "left" (at the start of its measure, and the "start" line)
    kind: str  # start, single, double, final, heavy, repeat_start, repeat_end, ...
    x: float  # centre of the ink
    box: Box
    spans: list  # vertical ink spans [(y0, y1)], top to bottom, each one unbroken stroke
    connects: list  # per span, the staff @n it runs through
    separates: list  # staff @n on which it is drawn inside the staff lines
    mark_spans: list  # connected marks, including gaps left clear for crossing text


@dataclass
class Bar:
    system: int
    measure: str  # MEI measure id
    n: str  # MEI measure @n (the printed bar number, as encoded)
    x0: float
    x1: float
    left: str | None  # id of the barline at x0 (None: the start of the staff lines)
    right: str | None  # id of the barline at x1 (None: no barline is printed there)


@dataclass
class Trailing:
    """The end of a system after its last barline: courtesy clef, key or time signature."""

    system: int
    x0: float  # the last barline
    x1: float  # the end of the staff lines
    symbols: list  # label ids drawn there


@dataclass
class Group:
    """A brace or bracket at the left edge of a system."""

    kind: str  # brace, bracket, square, line; "other" when the score names none that fits
    staves: list  # staff @n it spans, top to bottom
    box: Box


@dataclass
class TextRun:
    role: str  # one of ROLES
    text: str
    box: Box
    id: str | None  # id of the owning element (MEI id where the score has one)
    system: int | None
    measure: str | None
    staves: list  # staff @n the text belongs to ([] for the title block)


@dataclass
class PageLayout:
    width: int
    height: int
    staff_space: float  # median, px
    systems: list
    bars: list
    barlines: list
    trailing: list
    texts: list
    fits: bool  # every label and text box lies on the page
    settings: dict = field(default_factory=dict)  # the page layout settings it was made with

    @property
    def staff_spaces_across(self) -> float:
        return self.width / self.staff_space


def _text(el) -> str:
    return " ".join("".join(el.itertext()).split())


def _score_index(mei_root) -> tuple[dict, dict, list, set, list]:
    """From the MEI: staff id -> @n; element id -> element; the instrument names as
    (label class, text without spaces, staff @n list); every staff @n of the score; the
    staff groups with a symbol as (nesting depth, kind, staff @n set)."""
    ns, xid = staffpos.MEI, staffpos.XMLID
    staff_n = {s.get(xid): int(s.get("n")) for s in mei_root.iter(f"{ns}staff")}
    by_id = {el.get(xid): el for el in mei_root.iter() if el.get(xid)}
    names = []
    for lab in mei_root.iter(f"{ns}label", f"{ns}labelAbbr"):
        parent = lab.getparent()
        if parent.tag not in (f"{ns}staffDef", f"{ns}staffGrp"):
            continue
        defs = [parent] if parent.tag == f"{ns}staffDef" else parent.iter(f"{ns}staffDef")
        ns_ = sorted(int(d.get("n")) for d in defs if d.get("n"))
        names.append(("other:" + etree.QName(lab).localname, "".join(_text(lab).split()), ns_))
    all_n = {int(d.get("n")) for d in mei_root.iter(f"{ns}staffDef") if d.get("n")}
    groups = []  # (nesting depth, kind, staff @n set)
    for grp in mei_root.iter(f"{ns}staffGrp"):
        sym = grp.find(f"{ns}grpSym")
        sym = grp.get("symbol") or (sym.get("symbol") if sym is not None else None)
        if sym in GROUP_KINDS:
            ns_ = {int(d.get("n")) for d in grp.iter(f"{ns}staffDef") if d.get("n")}
            depth = sum(1 for _ in grp.iterancestors(f"{ns}staffGrp"))
            groups.append((depth, GROUP_KINDS[sym], ns_))
    return staff_n, by_id, names, all_n, groups


def _groups(page, index: int, rows: list, score_groups: list) -> list:
    """The drawn group symbols of a system: the staves each spans (rows whose middle line
    lies within its box) and its kind, from the score's group with those visible staves.
    Nested groups over the same staves are paired in order: the outer group is drawn
    further left."""
    drawn = {}
    for lab in page.labels:
        if lab.cls == "other:grpSym" and lab.system == index:
            spanned = tuple(r.n for r in rows if lab.box[1] <= r.line_ys[2] <= lab.box[3])
            drawn.setdefault(spanned, []).append(lab)
    visible = {r.n for r in rows}
    out = []
    for spanned, labs in drawn.items():
        kinds = [
            k
            for _, k, ns_ in sorted(score_groups, key=lambda g: g[0])
            if ns_ & visible == set(spanned)
        ]
        for i, lab in enumerate(sorted(labs, key=lambda lab: lab.box[0])):
            out.append(Group(kinds[i] if i < len(kinds) else "other", list(spanned), lab.box))
    return sorted(out, key=lambda g: g.box[0])


def _name_staves(cls, text, box, rows, names) -> list:
    """Staff @n of a drawn instrument name: the score's name with the same text whose
    staves lie nearest, else the staff nearest to it.  (Verovio draws names with ids of
    its own, so they cannot be looked up by id.)"""
    yc = (box[1] + box[3]) / 2
    centre = {r.n: (r.line_ys[0] + r.line_ys[-1]) / 2 for r in rows}

    def dist(ns_):
        ys = [centre[n] for n in ns_ if n in centre]
        return abs(statistics.mean(ys) - yc) if ys else math.inf

    key = "".join(text.split())
    cands = [ns_ for c, t, ns_ in names if c == cls and t == key]
    if cands:
        return min(cands, key=dist)
    return [min(centre, key=lambda n: abs(centre[n] - yc))] if centre else []


def _merge(intervals: list, gap: float = GAP_PX) -> list:
    out = []
    for a, b in sorted(intervals):
        if out and a <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [tuple(v) for v in out]


def _through_groups(score):
    """Staff number to its connected barline group. Nested groups inherit bar.thru."""
    ns = staffpos.MEI
    groups = {}

    def visit(group, through):
        if group.get("bar.thru") == "false":
            through = None
        elif group.get("bar.thru") == "true" and through is None:
            through = group
        for child in group:
            if child.tag == f"{ns}staffGrp":
                visit(child, through)
            elif child.tag == f"{ns}staffDef" and child.get("n"):
                groups[int(child.get("n"))] = through

    for group in score.findall(f"{ns}scoreDef/{ns}staffGrp"):
        visit(group, None)
    return groups


def _mark_spans(spans, rows, groups, measure):
    """Fill the connector between full staff strokes in the same bar.thru group."""
    if len(spans) < 2:
        return spans
    visible = {
        int(st.get("n"))
        for st in measure.findall(f"{staffpos.MEI}staff")
        if st.get("visible") != "false"
    }
    joined = list(spans)
    previous_group, previous_bottom = None, None
    for n, group in groups.items():
        if n not in visible:  # an omitted or explicitly hidden staff breaks the connector
            previous_group = None
            continue
        if n not in rows:  # an empty staff condensed by the engraver takes up no row
            continue
        top, bottom = rows[n].line_ys[0], rows[n].line_ys[-1]
        if group is None or not any(
            y0 <= top + GAP_PX and y1 >= bottom - GAP_PX for y0, y1 in spans
        ):
            previous_group = None
            continue
        if group is previous_group:
            joined.append((previous_bottom, top))
        previous_group, previous_bottom = group, bottom
    return _merge(joined)


def _strokes(label) -> list:
    """(primitive, box) of a barline's strokes: everything but its repeat-dot glyphs."""
    return [
        (el, b)
        for el, b in zip(label.elems, label.part_boxes, strict=True)
        if etree.QName(el).localname != "use"
    ]


def barline_kind(label, space: float, encoded: set | None = None) -> str:
    """Kind of a drawn barline from its strokes (grouped into columns by x), their widths,
    dashes or dots, and the repeat-dot glyphs beside them. Widths in the ambiguous bands
    (`LONE_AMBIGUOUS`, `RATIO_AMBIGUOUS`) are settled by `encoded`, the kinds the score encodes
    for this barline: the one of them whose strokes and dots match what is drawn; none or more
    than one raises."""
    cols, dashed, dotted = {}, False, False
    for el, b in _strokes(label):
        cols.setdefault(round((b[0] + b[2]) / 2), []).append(b[2] - b[0])
        dashed = dashed or el.get("stroke-dasharray") is not None
        dotted = dotted or etree.QName(el).localname in ("circle", "ellipse")
    merged = []  # (x, width); strokes within 1 px of each other are one column
    for x in sorted(cols):
        if not merged or x - merged[-1][0] > 1:
            merged.append((x, max(cols[x])))
    dots = [
        (b[0] + b[2]) / 2
        for el, b in zip(label.elems, label.part_boxes, strict=True)
        if etree.QName(el).localname == "use"
    ]
    if not merged or (dots and (dashed or dotted)):
        return "other"
    if dashed or dotted:
        return ("double_" if len(merged) == 2 else "") + ("dashed" if dashed else "dotted")
    left_dots = any(d < merged[0][0] for d in dots)
    right_dots = any(d > merged[-1][0] for d in dots)
    thin = min(w for _, w in merged)
    lo, hi = LONE_AMBIGUOUS if len(merged) == 1 else RATIO_AMBIGUOUS
    sizes = [w / space if len(merged) == 1 else w / thin for _, w in merged]
    if any(lo <= v <= hi for v in sizes):
        shape = (len(merged), left_dots, right_dots)
        fit = sorted(k for k in encoded or () if STRUCTURE.get(k) == shape)
        if len(fit) != 1:
            raise ValueError(
                f"barline {label.id}: stroke widths {[round(w / space, 3) for _, w in merged]} "
                f"staff spaces are ambiguous, and the encoded kinds {sorted(encoded or ())} "
                f"do not settle them ({len(fit)} fit {shape[0]} strokes and these dots)"
            )
        return fit[0]
    pattern = "".join("H" if v > hi else "T" for v in sizes)
    if pattern == "THT" and left_dots and right_dots:
        return "repeat_both"
    if pattern == "TH":
        return "repeat_end" if left_dots else "final"
    if pattern == "HT":
        return "repeat_start" if right_dots else "heavy_light"
    if dots:
        return "other"
    return {"T": "single", "H": "heavy", "TT": "double", "HH": "double_heavy"}.get(pattern, "other")


def encoded_kinds(measure, side: str, before, after) -> set:
    """Kinds a measure's barline on `side` may be drawn as, from the MEI measure and the ones
    `before` and `after` it: its own @left or @right (a missing @right is single), and what
    Verovio makes of repeats at a border: a right @rptboth split at a system break into a
    repeat end and a repeat start on the next measure's left, and a right @rptend merged with
    the next measure's left @rptstart into a repeat on both sides."""
    form = measure.get(side) or ("single" if side == "right" else None)
    out = {MEI_FORMS[form]} if form in MEI_FORMS else set()
    if side == "right" and form == "rptboth":
        out.add("repeat_end")
    if side == "right" and form == "rptend" and after is not None:
        if after.get("left") == "rptstart":
            out.add("repeat_both")
    if side == "left" and before is not None and before.get("right") == "rptboth":
        out.add("repeat_start")
    return out


def drawn_sides(measure) -> set:
    """Sides of an MEI measure whose encoded barline draws: @left when set and not invisible,
    @right unless invisible (single by default)."""
    out = {"right"} if measure.get("right") != "invis" else set()
    if measure.get("left") not in (None, "invis"):
        out.add("left")
    return out


def page_layout(page: Page, mei: str, settings: dict | None = None) -> PageLayout:
    """Everything about the layout of a parsed page (`svglabels.parse_page`) of the score
    whose MEI (`toolkit.getMEI()`, the one the page was rendered from) is `mei`."""
    root = etree.fromstring(mei.encode())
    staff_n, by_id, names, all_n, score_groups = _score_index(root)
    # Verovio keeps the score's staff groups through mid-score key and meter changes.
    through_by_score = {
        score: _through_groups(score) for score in root.iter(f"{staffpos.MEI}score")
    }
    measure_n = {m.get(staffpos.XMLID): m.get("n", "") for m in root.iter(f"{staffpos.MEI}measure")}
    space = statistics.median(
        (s.line_ys[-1] - s.line_ys[0]) / 4 for s in page.staves.values() if len(s.line_ys) == 5
    )
    by_measure = {}  # measure id -> {staff n: StaffInstance} of the five-line staves
    drawn = {}  # system index -> staff n drawn, whatever their number of lines
    for si in page.staves.values():
        drawn.setdefault(si.system, set()).add(staff_n[si.id])
        if len(si.line_ys) == 5:
            by_measure.setdefault(si.measure, {})[staff_n[si.id]] = si
    start_lines = {lab.system: lab for lab in page.labels if lab.cls == "other:systemStartLine"}

    systems = []
    measures_of = {}  # system index -> measure ids in drawing order
    for mid, m in page.measures.items():
        if m["system"] is not None and mid in by_measure:
            measures_of.setdefault(m["system"], []).append(mid)
    for i, s in enumerate(page.systems):
        rows = {}
        for mid in measures_of.get(i, []):
            for n, si in by_measure[mid].items():
                r = rows.setdefault(n, Staff(n, list(si.line_ys), si.x0, si.x1))
                r.x0, r.x1 = min(r.x0, si.x0), max(r.x1, si.x1)
        if not rows:
            continue
        line = start_lines.get(i)
        start = (line.box[0] + line.box[2]) / 2 if line else min(r.x0 for r in rows.values())
        staves = sorted(rows.values(), key=lambda r: r.line_ys[0])
        hidden = sorted(all_n - drawn[i])
        groups = _groups(page, i, staves, score_groups)
        systems.append(System(i, s["box"], s["ink"], start, staves, hidden, groups))

    first_measure = {i: mids[0] for i, mids in measures_of.items()}
    mei_measures = list(root.iter(f"{staffpos.MEI}measure"))
    mei_measure = {m.get(staffpos.XMLID): m for m in mei_measures}
    before = {
        m.get(staffpos.XMLID): p
        for p, m in zip([None, *mei_measures[:-1]], mei_measures, strict=True)
    }
    after = {
        m.get(staffpos.XMLID): n
        for m, n in zip(mei_measures, [*mei_measures[1:], None], strict=True)
    }
    # Verovio draws a measure's left barline before its right one: of two, the first is left
    measure_barlines = {}
    for lab in page.labels:
        if lab.cls == "barline" and lab.measure in by_measure and lab.staff is None:
            measure_barlines.setdefault(lab.measure, []).append(lab.id)
    barlines, by_side, start_ids = [], {}, {}
    for lab in page.labels:
        if lab.cls == "other:systemStartLine" and lab.system in first_measure:
            mid, side, kind = first_measure[lab.system], "left", "start"
        elif lab.cls == "barline" and lab.measure in by_measure and lab.staff is None:
            mid, ids = lab.measure, measure_barlines[lab.measure]
            m, prev, nxt = mei_measure[mid], before[mid], after[mid]
            kinds = {side: encoded_kinds(m, side, prev, nxt) for side in ("left", "right")}
            if len(ids) == 2:
                side = "left" if lab.id == ids[0] else "right"
            elif len(ids) == 1:  # the side the score encodes as drawn
                sides = drawn_sides(m)
                if prev is not None and prev.get("right") == "rptboth":
                    sides.add("left")  # the start half of a repeat split at a system break
                if len(sides) == 2:  # both encoded: the drawn kind tells which one this is
                    drawn = barline_kind(lab, space, kinds["left"] | kinds["right"])
                    sides = {k for k in sides if drawn in kinds[k]}
                if len(sides) != 1:
                    raise ValueError(
                        f"measure {mid} draws one barline, its encoding "
                        f"{dict(m.attrib)} does not say which side it is"
                    )
                (side,) = sides
            else:
                raise ValueError(f"measure {mid} draws {len(ids)} barlines: {ids}")
            kind = barline_kind(lab, space, kinds[side])
        else:
            continue
        broken = kind.endswith(("dashed", "dotted"))  # a dash or dot apart is still one stroke
        spans = _merge([(b[1], b[3]) for _, b in _strokes(lab)], space if broken else GAP_PX)
        rows = sorted(
            ((staff_n[sid], page.staves[sid]) for sid in page.measures[mid]["staves"]),
            key=lambda row: row[1].line_ys[0],
        )
        staves = [(n, st) for n, st in rows if len(st.line_ys) == 5]
        connects = [
            [
                n
                for n, st in staves
                if min(y1, st.line_ys[-1]) - max(y0, st.line_ys[0])
                > (st.line_ys[-1] - st.line_ys[0]) / 2
            ]
            for y0, y1 in spans
        ]
        x = (lab.box[0] + lab.box[2]) / 2
        score = next(mei_measure[mid].iterancestors(f"{staffpos.MEI}score"))
        marks = _mark_spans(spans, dict(rows), through_by_score[score], mei_measure[mid])
        bl = Barline(lab.id, lab.system, mid, side, kind, x, lab.box, spans, connects, [], marks)
        bl.separates = sorted({n for c in connects for n in c})
        barlines.append(bl)
        if kind == "start":
            start_ids[lab.system] = lab.id
        else:
            by_side[(mid, side)] = bl

    bars, trailing = [], []
    for system in systems:
        mids = measures_of[system.index]
        x_prev, left_id = system.start_x, start_ids.get(system.index)
        for k, mid in enumerate(mids):
            si = next(iter(by_measure[mid].values()))
            left = by_side.get((mid, "left"))
            if left is not None:
                x_prev, left_id = left.x, left.id
            right = by_side.get((mid, "right"))
            nxt = by_side.get((mids[k + 1], "left")) if k + 1 < len(mids) else None
            if right is not None:
                x1, right_id = right.x, right.id
            elif nxt is not None:
                x1, right_id = nxt.x, nxt.id
            else:
                x1, right_id = si.x1, None
            n = measure_n.get(mid, "")
            bars.append(Bar(system.index, mid, n, x_prev, x1, left_id, right_id))
            x_prev, left_id = x1, right_id
        last = by_side.get((mids[-1], "right"))
        line_end = max(si.x1 for si in by_measure[mids[-1]].values())
        if last is not None and line_end - last.box[2] > space / 2:
            symbols = [
                lab.id
                for lab in page.labels
                if lab.measure == mids[-1] and lab.cls != "barline" and lab.box[0] >= last.box[2]
            ]
            trailing.append(Trailing(system.index, last.x, line_end, symbols))

    rows_of = {s.index: s.staves for s in systems}

    def role_of(lab, rend_label=None):
        if lab is None:
            return "other"
        if lab.cls in ("other:pgHead", "other:pgFoot"):
            return HEAD_ROLES.get(rend_label, "other")
        if lab.cls in ("other:label", "other:labelAbbr") and lab.id in by_id:
            parent = by_id[lab.id].getparent().tag
            if parent == f"{staffpos.MEI}verse":
                return "lyric"
            if parent not in (f"{staffpos.MEI}staffGrp", f"{staffpos.MEI}staffDef"):
                return "other"
        return TEXT_ROLES.get(lab.cls, "other")

    def run(role, text, box, lab):
        staves = []
        if role in ("instrument_name", "instrument_name_abbreviated"):
            staves = _name_staves(lab.cls, text, box, rows_of.get(lab.system, []), names)
        elif lab is not None and lab.staff in staff_n:
            staves = [staff_n[lab.staff]]
        elif lab is not None and lab.id in by_id and by_id[lab.id].get("staff"):
            staves = [int(v) for v in by_id[lab.id].get("staff").split()]
        return TextRun(
            role,
            text,
            box,
            lab.id if lab is not None else None,
            lab.system if lab is not None else None,
            lab.measure if lab is not None else None,
            staves,
        )

    texts = [run(role_of(p.owner, p.rend_label), p.text, p.box, p.owner) for p in page.texts]
    # text drawn with music-font glyphs only (dynamics such as "p" or "ff"): one run per
    # label, its string from the score.  (Extender continuations on a new system, labelled
    # "<id>-cont", are lines, not text.)
    with_text = {id(p.owner) for p in page.texts}
    for lab in page.labels:
        if lab.cls in TEXT_ROLES and id(lab) not in with_text and lab.id in by_id:
            texts.append(run(role_of(lab), _text(by_id[lab.id]), lab.box, lab))

    boxes = [lab.box for lab in page.labels] + [s.ink for s in systems] + [t.box for t in texts]
    fits = all(
        b[0] >= 0 and b[1] >= 0 and b[2] <= page.width and b[3] <= page.height for b in boxes
    )
    return PageLayout(
        page.width,
        page.height,
        round(space, 3),
        systems,
        bars,
        barlines,
        trailing,
        texts,
        fits,
        dict(settings or {}),
    )
