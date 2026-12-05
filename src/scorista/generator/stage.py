"""The ground-truth stage files of one rendered page (docs/formats.md): layout.json, symbols.json,
text.json, truth.json and events.json.

Inputs are the parsed SVG page (`svglabels.parse_page`), its layout (`layout.page_layout`), the
MEI it was rendered from and the walked score (`source.walk`). Every drawn primitive becomes
part of exactly one object: a staff line, a barline, a group, a text block or a mark. Anything
that does not fit raises `StageError` with the page and the place on it.

Ids: layout objects, events and notes get prefixed counters (`sy`, `st`, `b`, `g`, `c`, `t`,
`e`, `n`), marks random ids drawn from the page id after the marks are sorted, so that an id
carries nothing (docs/formats.md, section 2).
"""

from __future__ import annotations

import hashlib
import itertools
import math
import random
from collections import Counter
from dataclasses import dataclass, field

import svgelements
from lxml import etree

from scorista import __version__, formats
from scorista.formats import geometry as geo
from scorista.formats.schema import BARLINE_KINDS, family

from . import layout as layout_mod
from . import staffpos, svglabels, vocabulary
from .source import MEI, XMLID, Score

GT = "ground-truth"
PRODUCER = {"kind": "generator", "name": "scorista.generator", "version": __version__}
ROLES = {"instrument_name_abbreviated": "instrument_name"}
# labels whose glyphs and frames are part of their text block, not marks
TEXT_LABELS = {*layout_mod.TEXT_ROLES, "other:pgHead", "other:pgFoot", "other:reh"}
LAYOUT_LABELS = {"other:systemStartLine", "other:grpSym", "keySig"}  # keySig: its accidentals


class StageError(ValueError):
    """A drawn object the stage files cannot hold, or a broken assumption about the page."""


def r2(v: float) -> float:
    return round(float(v), 2)


def pt(p) -> list:
    return [r2(p[0]), r2(p[1])]


def _local(el) -> str:
    return etree.QName(el).localname


def _base(label_id: str) -> str:
    return label_id.split("-cont")[0]


# ---- SVG geometry ------------------------------------------------------------------------------
class Geometry:
    """Page-pixel matrices of SVG elements, built as `svglabels.parse_page` builds them."""

    def __init__(self, root, zoom: float):
        self.root, self.zoom, self._cache = root, zoom, {}
        self.defs = {
            g.get("id"): g
            for g in root.iter(f"{{{svglabels.SVG_NS}}}g")
            if g.getparent().tag == f"{{{svglabels.SVG_NS}}}defs"
        }

    def matrix(self, el) -> svgelements.Matrix:
        if el is None:
            return svgelements.Matrix(f"scale({self.zoom})")
        key = el  # the element itself: lxml keeps one proxy per node while it is referenced
        if key not in self._cache:
            m = self.matrix(el.getparent())
            tag = _local(el)
            if el.get("transform") and tag != "use":
                m = svgelements.Matrix(el.get("transform")) * m
            if tag == "svg" and el.get("viewBox") is not None and el is not self.root:
                vb = [float(v) for v in el.get("viewBox").split()]
                sx = float(self.root.get("width").rstrip("px")) / vb[2]
                sy = float(self.root.get("height").rstrip("px")) / vb[3]
                m = (
                    svgelements.Matrix(f"translate({-vb[0]},{-vb[1]})")
                    * svgelements.Matrix(f"scale({sx},{sy})")
                    * m
                )
            self._cache[key] = m
        return self._cache[key]

    def width(self, el) -> float:
        m = self.matrix(el)
        return float(el.get("stroke-width", "0")) * math.sqrt(abs(m.a * m.d - m.b * m.c))

    def segments(self, el) -> list:
        """Drawn segments of a <path>, <polyline> or <polygon>, in page pixels."""
        tag = _local(el)
        if tag == "path":
            path = svgelements.Path(el.get("d")) * self.matrix(el)
            return [s for s in path.segments() if not isinstance(s, svgelements.Move)]
        nums = [float(v) for v in el.get("points").replace(",", " ").split()]
        m = self.matrix(el)
        pts = [m.point_in_matrix_space((x, y)) for x, y in zip(nums[0::2], nums[1::2], strict=True)]
        if tag == "polygon":
            pts.append(pts[0])
        return [svgelements.Line(a, b) for a, b in itertools.pairwise(pts)]

    def line(self, el):
        """End points (left end first, then top) and width of a one-line path."""
        (seg,) = self.segments(el)
        if not isinstance(seg, svgelements.Line):
            raise StageError(f"a curved path {el.get('d')!r} where a line was expected")
        a, b = sorted([(seg.start.x, seg.start.y), (seg.end.x, seg.end.y)])
        return a, b, self.width(el)

    def use(self, el):
        """Origin (page px) and em size (px) of a glyph <use>."""
        um = svgelements.Matrix(el.get("transform") or "") * self.matrix(el)
        o = um.point_in_matrix_space((0, 0))
        return (o.x, o.y), 1000 * math.sqrt(abs(um.a * um.d - um.b * um.c))

    def beam_strokes(self, el):
        """Centre line and vertical thickness of a beam polygon (vertical ends)."""
        m = self.matrix(el)
        nums = [float(v) for v in el.get("points").replace(",", " ").split()]
        pts = sorted(
            (p.x, p.y)
            for p in (
                m.point_in_matrix_space((x, y)) for x, y in zip(nums[0::2], nums[1::2], strict=True)
            )
        )
        if len(pts) != 4:
            raise StageError(f"a beam polygon with {len(pts)} points")
        (l1, l2), (q1, q2) = pts[:2], pts[2:]
        width = (abs(l1[1] - l2[1]) + abs(q1[1] - q2[1])) / 2
        return [l1[0], (l1[1] + l2[1]) / 2], [q1[0], (q1[1] + q2[1]) / 2], width

    def curve(self, el):
        """Centre Bezier (left end first) and thickness of a slur or tie: a filled lens (outer
        curve, then the inner one back) or a single stroked curve."""
        segs = self.segments(el)
        if len(segs) == 2 and all(isinstance(s, svgelements.CubicBezier) for s in segs):
            outer, inner = segs
            p0, a1, a2, p3 = outer.start, outer.control1, outer.control2, outer.end
            b2, b1 = inner.control1, inner.control2
            c1 = ((a1.x + b1.x) / 2, (a1.y + b1.y) / 2)
            c2 = ((a2.x + b2.x) / 2, (a2.y + b2.y) / 2)
            o, i = outer.point(0.5), inner.point(0.5)
            width = math.hypot(o.x - i.x, o.y - i.y) + self.width(el)
            pts = [(p0.x, p0.y), c1, c2, (p3.x, p3.y)]
        elif len(segs) == 1 and isinstance(segs[0], svgelements.CubicBezier):
            s = segs[0]
            pts = [(q.x, q.y) for q in (s.start, s.control1, s.control2, s.end)]
            width = self.width(el)
        else:
            raise StageError(f"a slur or tie drawn as {[type(s).__name__ for s in segs]}")
        return (pts if pts[0] <= pts[3] else pts[::-1]), width


def segments(pairs, offset) -> dict:
    return {
        "kind": "segments",
        "segments": [[pt(a), pt(b)] for a, b in pairs],
        "offset": [r2(offset[0]), r2(offset[1])],
    }


def owner_event(g, cls: str) -> str | None:
    """MEI id of the note, chord or rest an SVG group sits in: the innermost one, except that a
    stem, flag or articulation of a chord belongs to the chord."""
    found = None
    for a in [g, *g.iterancestors()]:
        c = (a.get("class") or "").split()[:1]
        if c and c[0] in ("note", "chord", "rest", "mRest", "multiRest"):
            found = found or a.get("id")
            if c[0] == "chord" and cls in ("stem", "flag", "other:artic"):
                return a.get("id")
            if c[0] != "note":
                return found
    return found


def event_json(e, new_id, event_of=None, note_of=None, sources=None) -> dict:
    """An event of events.json or score.json, with fresh ids from `new_id(prefix)`; the maps
    given collect MEI id -> event or note id and event or note id -> MEI id."""
    event_of = {} if event_of is None else event_of
    note_of = {} if note_of is None else note_of
    sources = {} if sources is None else sources
    eid = new_id("e")
    event_of[e.source] = eid
    sources[eid] = e.source
    notes = []
    for nt in e.notes:
        nid = new_id("n")
        sources[nid] = nt.sources[0]
        for s in nt.sources:
            note_of[s] = nid
        notes.append(
            {"id": nid, "step": nt.step, "alter": nt.alter, "octave": nt.octave, "tie": nt.tie}
        )
    return {
        "id": eid,
        "kind": e.kind,
        "onset": str(e.onset),
        "duration": str(e.duration),
        "voice": e.voice,
        "grace": e.grace,
        "visible": e.visible,
        "notes": notes,
        "articulations": e.articulations,
    }


# ---- the page ----------------------------------------------------------------------------------
@dataclass
class Context:
    """What the page builder needs beyond the page itself."""

    score: Score
    mei: etree._Element  # the MEI the page was rendered from (ids as in the score file)
    source_ids: set  # every xml:id of the score file
    measure_system: dict  # MEI measure id -> global system number (over all pages)
    font: str
    by_id: dict = field(init=False)  # xml:id -> MEI element
    staff_n: dict = field(init=False)  # MEI staff id -> staff @n
    sym: dict = field(init=False)  # note id -> staffpos.symbolic_positions row

    def __post_init__(self):
        text = etree.tostring(self.mei, encoding="unicode")
        self.by_id = {el.get(XMLID): el for el in self.mei.iter() if el.get(XMLID)}
        self.staff_n = staffpos.staff_ids_by_n(text)
        self.sym = staffpos.symbolic_positions(text)


@dataclass
class _Mark:
    mark: dict
    label: object
    kind: str  # glyph, stem, beam, curve, hairpin, line, ...
    extra: object = None  # beam: (a, b, width, element); span: base id


class PageBuilder:
    def __init__(self, page, lay, zoom: float, ctx: Context, page_id: str):
        self.page, self.lay, self.ctx, self.page_id = page, lay, ctx, page_id
        self.where = page_id
        self.geo = Geometry(page.tree.getroot(), zoom)
        self.counter = Counter()
        self.exceptions = Counter()  # named exceptions written on this page
        if page.undrawn:
            self.exceptions["music-font character in a text, not drawn"] += page.undrawn
        if page.unplaced:
            self.exceptions["drawn at Verovio's unset position, off the page"] += page.unplaced
        self.by_id, self.staff_n, self.sym = ctx.by_id, ctx.staff_n, ctx.sym
        self.part_of = {n: pid for pid, _, n in ctx.score.parts}

    def new_id(self, prefix: str) -> str:
        self.counter[prefix] += 1
        return f"{prefix}{self.counter[prefix]}"

    def fail(self, what: str, box=None) -> StageError:
        at = f" at box {[round(v) for v in box]}" if box is not None else ""
        return StageError(f"{self.where}: {what}{at}")

    def head(self, fmt: str) -> dict:
        return {
            "format": fmt,
            "version": formats.VERSION,
            "page": self.page_id,
            "kind": GT,
            "producer": PRODUCER,
            "edited_by": [],
        }

    # ---- layout ----
    def build_layout(self) -> dict:
        page, lay = self.page, self.lay
        self.systems, self.rows = [], {}  # rows: system index -> {staff n: staff dict}
        self.barline_id = {}  # layout barline id -> format barline id
        self.left_barlines = {}  # layout barline id -> Barline written as marks
        cells = []
        self.cell_of = {}  # (measure id, staff n) -> cell id
        instances = {}
        for si in page.staves.values():
            if len(si.line_ys) == 5:
                instances.setdefault((si.system, int(self.staff_n[si.id])), []).append(si)
        bars_of = {}
        for bar in lay.bars:
            bars_of.setdefault(bar.system, []).append(bar)
        for system in lay.systems:
            staves, rows = [], {}
            for row in system.staves:
                ps = sorted(instances[(system.index, row.n)], key=lambda si: si.x0)
                samples = [(si.x0, si.line_ys) for si in ps] + [(ps[-1].x1, ps[-1].line_ys)]
                st = {
                    "id": self.new_id("st"),
                    "part": self.part_of[str(row.n)],
                    "lines": [[[r2(x), r2(ys[k])] for x, ys in samples] for k in range(5)],
                    "staff_space": 0.0,
                    "by": "generator",
                    "score": None,
                }
                st["staff_space"] = r2(geo.staff_space(st))
                staves.append(st)
                rows[row.n] = st
            sid = self.new_id("sy")
            barlines = self._barlines(system, staves, bars_of[system.index])
            groups = []
            for g in system.groups:
                if g.kind not in ("brace", "bracket", "square", "line"):
                    raise self.fail(f"a staff group of kind {g.kind!r}", g.box)
                groups.append(
                    {
                        "id": self.new_id("g"),
                        "kind": g.kind,
                        "staves": [rows[n]["id"] for n in g.staves],
                        "box": [r2(v) for v in g.box],
                        "by": "generator",
                        "score": None,
                    }
                )
            self.systems.append(
                {
                    "id": sid,
                    "staves": staves,
                    "barlines": barlines,
                    "groups": groups,
                    "by": "generator",
                    "score": None,
                }
            )
            self.rows[system.index] = rows
            for st in staves:
                n = next(k for k, v in rows.items() if v is st)
                for bar, left in zip(bars_of[system.index], self.lefts, strict=True):
                    b = self.ctx.score.bar_of(bar.measure)
                    cid = self.new_id("c")
                    cells.append(
                        {
                            "id": cid,
                            "staff": st["id"],
                            "left": self.barline_id.get(left),
                            "right": self.barline_id[bar.right or f"invisible:{bar.measure}"],
                            "bar": {"number": b.number, "index": b.index, "count": b.count},
                        }
                    )
                    self.cell_of[(bar.measure, str(n))] = cid
        self.cell_key = {v: k for k, v in self.cell_of.items()}
        self.layout = {
            **self.head("scorista-layout"),
            "systems": self.systems,
            "cells": cells,
            "text_blocks": [],
        }
        self.idx = geo.LayoutIndex(self.layout)
        self.system_of_index = {s.index: self.systems[i] for i, s in enumerate(lay.systems)}
        return self.layout

    def _barlines(self, system, staves, bars) -> list:
        """The barlines of a system. Each bar starts where the bar before it ends (the first at
        the start line), except that a repeat start printed after that border (after the clef
        and key at a system start, or after a key change) opens the bar; the stretch before it
        belongs to no cell. Any other barline printed at the left of a bar borders no cell: it
        is written as marks (`barline_marks`) and counted. `self.lefts` gets the left border
        of each bar."""
        found = []  # (x, layout id, kind, ink, width)
        start = next(
            (b.id for b in self.lay.barlines if b.system == system.index and b.kind == "start"),
            None,
        )
        self.lefts = [start] + [bar.right or f"invisible:{bar.measure}" for bar in bars[:-1]]
        extra = {bar.left for bar, left in zip(bars, self.lefts, strict=True) if bar.left != left}
        kinds = {bl.id: bl.kind for bl in self.lay.barlines}
        self.lefts = [
            bar.left if bar.left in extra and kinds.get(bar.left) == "repeat_start" else left
            for bar, left in zip(bars, self.lefts, strict=True)
        ]
        extra -= set(self.lefts)
        for bl in self.lay.barlines:
            if bl.system != system.index:
                continue
            if bl.id in extra:
                self.left_barlines[bl.id] = bl
                self.exceptions["barline at the left of a bar, not a repeat start: marks"] += 1
                continue
            if bl.kind not in BARLINE_KINDS:
                raise self.fail(f"a barline of kind {bl.kind!r}", bl.box)
            ink = [[r2(a), r2(b)] for a, b in bl.spans]
            found.append((bl.x, bl.id, bl.kind, ink, r2(bl.box[2] - bl.box[0])))
        for bar in bars:  # a bar border without a printed barline
            if bar.right is None:
                found.append((bar.x1, f"invisible:{bar.measure}", "invisible", [], 0.0))
        out = []
        for x, lid, kind, ink, width in sorted(found, key=lambda f: (f[2] != "start", f[0])):
            bid = self.new_id("b")
            self.barline_id[lid] = bid
            out.append(
                {
                    "id": bid,
                    "kind": kind,
                    "crossings": [{"staff": st["id"], "x": r2(x)} for st in staves],
                    "ink": ink,
                    "width": width,
                    "by": "generator",
                    "score": None,
                }
            )
        return out

    def barline_marks(self, lab) -> None:
        """One mark per staff for a printed barline that is not a border: its strokes and dots
        within each staff's band, class `barline.<kind>`."""
        rows = sorted(self.rows[lab.system].values(), key=lambda st: st["lines"][0][0][1])
        space = rows[0]["staff_space"]
        kind = self.left_barlines[lab.id].kind  # settled by the layout, with the encoding
        tops = [st["lines"][0][0][1] for st in rows]
        bottoms = [st["lines"][4][0][1] for st in rows]
        for k, st in enumerate(rows):
            lo = (bottoms[k - 1] + tops[k]) / 2 if k else tops[k] - 2 * space
            hi = (bottoms[k] + tops[k + 1]) / 2 if k + 1 < len(rows) else bottoms[k] + 2 * space
            parts = [
                (b[0], max(b[1], lo), b[2], min(b[3], hi))
                for b in lab.part_boxes
                if b[1] < hi and b[3] > lo
            ]
            if parts:
                cls = f"barline.{kind.replace('_', '')}"
                self._add(lab, cls, st, "line", box=_union(parts))

    def staff_for(self, system: int | None, n, box) -> dict:
        """The staff of `system` with staff number `n`, else the staff nearest to `box`."""
        if system not in self.rows:
            raise self.fail("a mark outside every system", box)
        rows = self.rows[system]
        if n is not None and int(n) in rows:
            return rows[int(n)]
        yc = (box[1] + box[3]) / 2
        return min(
            rows.values(),
            key=lambda st: abs(
                (geo.line_y(st["lines"][0], box[0]) + geo.line_y(st["lines"][4], box[0])) / 2 - yc
            ),
        )

    def staff_n_hint(self, lab) -> str | None:
        if lab.staff in self.staff_n:
            return self.staff_n[lab.staff]
        el = self.by_id.get(_base(lab.id))
        if el is not None and el.get("staff"):
            return el.get("staff").split()[0]
        for key in ("startid", "endid"):  # a slur or tie: the staff its start note is drawn on
            target = self.by_id.get((el.get(key) or "").lstrip("#")) if el is not None else None
            if target is not None:
                note = next(target.iter(f"{MEI}note"), target)
                if note.get(XMLID) in self.sym:
                    return self.sym[note.get(XMLID)]["staff_n"]
                staff = next(target.iterancestors(f"{MEI}staff"), None)
                if staff is not None:
                    return staff.get("n")
        return None

    # ---- text ----
    def build_text(self) -> dict:
        labels = {lab.id: lab for lab in self.page.labels}
        runs = []
        for run in self.lay.texts:
            lab = labels.get(run.id)
            box = list(run.box)
            if lab is not None and not any(_local(e) == "text" for e in lab.elems):
                uses = [
                    b for e, b in zip(lab.elems, lab.part_boxes, strict=True) if _local(e) == "use"
                ]
                if not uses:
                    continue  # nothing drawn but lines: they are marks
                box = list(_union(uses))
            runs.append([run, box])
        # glyphs and frames drawn with a text join the nearest line of their label's text
        for lab in self.page.labels:
            if lab.cls not in TEXT_LABELS:
                continue
            own = [r for r in runs if r[0].id == lab.id]
            for e, b in zip(lab.elems, lab.part_boxes, strict=True):
                tag = _local(e)
                if not (tag == "use" or (tag == "rect" and lab.cls == "other:reh")):
                    continue
                if not own:
                    raise self.fail(f"{lab.cls} {lab.id} draws a {tag} but has no text", b)
                near = min(own, key=lambda r: abs((r[1][1] + r[1][3]) / 2 - (b[1] + b[3]) / 2))
                near[1] = list(_union([near[1], b]))
        blocks = []
        for run, box in runs:
            role = ROLES.get(run.role, run.role)
            box = [r2(v) for v in box]
            string, undrawn = vocabulary.text(run.text)
            if undrawn:
                self.exceptions["music-font character in a text, not drawn"] += undrawn
            blocks.append((box, role, self._text_owner(run, role, box), string))
        blocks.sort(key=lambda b: geo.text_order_key({"box": b[0]}))
        strings = []
        for box, role, owner, string in blocks:
            tid = self.new_id("t")
            self.layout["text_blocks"].append(
                {
                    "id": tid,
                    "box": box,
                    "role": role,
                    "owner": owner,
                    "by": "generator",
                    "score": None,
                }
            )
            strings.append(
                {"block": tid, "string": string, "role": role, "by": "generator", "score": None}
            )
        self.idx = geo.LayoutIndex(self.layout)
        return {**self.head("scorista-text"), "blocks": strings}

    def _text_owner(self, run, role, box):
        if role in ("title", "composer") or (run.system is None and role == "other"):
            return None
        if run.system is None:
            raise self.fail(f"a {role} text outside every system", box)
        if role == "bar_number":
            return self.system_of_index[run.system]["id"]
        st = self.staff_for(run.system, run.staves[0] if run.staves else None, box)
        if role == "instrument_name":
            return st["id"]
        return self.idx.cell_at(st["id"], (box[0] + box[2]) / 2) or st["id"]

    # ---- marks ----
    def build_marks(self) -> list:
        self.marks: list[_Mark] = []
        for lab in self.page.labels:
            if lab.id in self.left_barlines:
                self.barline_marks(lab)
                continue
            if lab.cls in LAYOUT_LABELS or (lab.cls == "barline" and lab.staff is None):
                continue
            try:
                self._label_marks(lab)
            except (StageError, KeyError) as e:
                raise self.fail(f"{lab.cls} {lab.id}: {e}", lab.box) from e
        return self.marks

    def _add(self, lab, cls, staff, kind, geometry=None, box=None, position=None, extra=None):
        box = [r2(v) for v in (geo.derived_box(geometry) if geometry else box)]
        mark = {
            "id": "",
            "cls": cls,
            "box": box,
            "geometry": geometry,
            "open": [],
            "staff": staff["id"],
            "cell": None,
            "position": position,
            "by": "generator",
            "score": None,
        }
        mark["cell"] = self.idx.cell_at(staff["id"], geo.anchor(mark)[0])
        if family(cls) == "notehead":
            mark["position"] = geo.measured_position(staff, box)
        self.marks.append(_Mark(mark, lab, kind, extra))
        return mark

    def _label_marks(self, lab) -> None:
        if lab.cls in TEXT_LABELS and all(
            _local(e) in ("text", "use") or (lab.cls == "other:reh" and _local(e) == "rect")
            for e in lab.elems
        ):
            return  # all of it is in a text block
        hint = self.staff_n_hint(lab)
        if lab.cls == "notehead":
            hint = self.sym.get(lab.note_id, {}).get("staff_n") or hint
        staff = self.staff_for(lab.system, hint, lab.box)
        space = staff["staff_space"]
        lines, rows, hairpin = [], [], []  # line boxes; rows of repeated glyphs; hairpin legs
        for el, box in zip(lab.elems, lab.part_boxes, strict=True):
            tag = _local(el)
            if tag == "use":
                if lab.cls in TEXT_LABELS:
                    continue
                code = (el.get(svglabels.XLINK) or el.get("href")).lstrip("#").split("-")[0]
                if lab.cls == "barline" and code == "E044":  # repeat dots of a barline in a bar
                    lines.append(box)
                    continue
                origin, em = self.geo.use(el)
                where = f"{self.where} {lab.cls} {lab.id} box {[round(v) for v in box]}"
                cls = vocabulary.glyph_class(code, em < vocabulary.SMALL * 4 * space, where)
                if cls.split(".small")[0] in vocabulary.ROWS:
                    if rows and rows[-1][0] == cls:
                        rows[-1][1] = _union([rows[-1][1], box])
                    else:
                        rows.append([cls, box])
                    continue
                position = None
                ornament = family(cls) == "accidental" and lab.cls not in (
                    "accidental",
                    "keyAccidental",
                )
                if family(cls) in ("accidental", "clef") and not ornament:  # the line it names
                    position = round(geo.raw_position(staff, *origin))
                self._add(lab, cls, staff, "glyph", box=box, position=position)
            elif tag == "text":
                continue  # a text block (layout.page_layout makes one run per line of text)
            elif lab.cls == "stem":
                a, b, w = self.geo.line(el)
                if abs(a[0] - b[0]) < 0.5:
                    self._add(lab, "stem", staff, "stem", segments([(a, b)], (w / 2, 0)))
                else:  # the slash through a grace note's stem
                    self._add(lab, "slash", staff, "line", box=box)
            elif lab.cls == "ledgerLine":
                a, b, w = self.geo.line(el)
                self._add(lab, "ledger", staff, "ledger", segments([(a, b)], (0, w / 2)))
            elif lab.cls in ("beam", "tremolo") and tag == "polygon":
                a, b, w = self.geo.beam_strokes(el)
                cls = "beam.tremolo" if lab.cls == "tremolo" else "beam"  # a fingered tremolo
                self._add(lab, cls, staff, "beam", segments([(a, b)], (0, w / 2)), extra=(a, b, w))
            elif lab.cls == "dot" and tag in ("ellipse", "circle"):
                self._add(lab, "dot", staff, "glyph", box=box)
            elif lab.cls in ("slur", "tie"):
                pts, w = self.geo.curve(el)
                g = {"kind": "curve", "points": [pt(q) for q in pts], "width": r2(w)}
                self._add(lab, "curve", staff, "curve", g, extra=_base(lab.id))
            elif lab.cls == "other:hairpin":  # one polyline, or one line per leg
                hairpin += [
                    sorted([(s.start.x, s.start.y), (s.end.x, s.end.y)])
                    for s in self.geo.segments(el)
                ]
                width = self.geo.width(el)
            elif lab.cls == "other:reh" and tag == "rect":
                continue  # the frame of a rehearsal mark is part of its text block
            else:
                lines.append(box)
        for cls, box in rows:
            self._add(lab, cls, staff, "glyph", box=box)
        if hairpin:
            if len(hairpin) > 2:
                raise StageError(f"a hairpin of {len(hairpin)} segments")
            form = self.by_id[_base(lab.id)].get("form")
            cls = {"cres": "hairpin.cresc", "dim": "hairpin.dim"}[form]
            g = segments(hairpin, (0, width / 2))
            self._add(lab, cls, staff, "hairpin", g, extra=_base(lab.id))
        if lines:
            if lab.cls == "barline":  # a barline inside a bar (MEI barLine in a layer)
                form = self.by_id[_base(lab.id)].get("form") or "single"
                kinds = {layout_mod.MEI_FORMS[form]} if form in layout_mod.MEI_FORMS else set()
                cls = f"barline.{layout_mod.barline_kind(lab, space, kinds).replace('_', '')}"
            elif lab.cls in vocabulary.LINES:
                cls = vocabulary.LINES[lab.cls]
            else:
                raise StageError(f"lines drawn by a {lab.cls} have no class in {vocabulary.NAME}")
            self._add(lab, cls, staff, "line", box=_union(lines))

    # ---- spans ----
    def span_sides(self) -> None:
        """`open` sides of every curve and hairpin fragment, from the systems on which its score
        element starts and ends; and its fragment index (counted from the start system)."""
        page_system = {s.index: None for s in self.lay.systems}
        for mid, m in self.page.measures.items():
            if m["system"] is not None and mid in self.ctx.measure_system:
                page_system[m["system"]] = self.ctx.measure_system[mid]
        self.fragment = {}
        for rec in self.marks:
            if rec.kind not in ("curve", "hairpin"):
                continue
            start, end = self.span_systems(rec.extra)
            here = page_system.get(rec.label.system)
            if None in (start, end, here) or not start <= here <= end:
                raise self.fail(f"cannot place fragment of {rec.extra} between its systems")
            rec.mark["open"] = (["left"] if here > start else []) + (
                ["right"] if here < end else []
            )
            self.fragment[id(rec)] = here - start

    def span_systems(self, span_id: str):
        el = self.by_id[span_id]
        ms = self.ctx.measure_system
        start_m = self.measure_of(el.get("startid")) or self.measure_of(span_id)
        if el.get("endid"):
            end_m = self.measure_of(el.get("endid"))
        elif el.get("tstamp2"):
            order = self.ctx.score.bars
            k = self.ctx.score.bar_of(start_m).index + int(el.get("tstamp2").split("m+")[0])
            end_m = order[min(k, len(order) - 1)].id
        else:
            end_m = start_m
        return ms.get(start_m), ms.get(end_m)

    def measure_of(self, ref: str | None) -> str | None:
        if not ref:
            return None
        el = self.by_id.get(ref.lstrip("#"))
        while el is not None and el.tag != f"{MEI}measure":
            el = el.getparent()
        return el.get(XMLID) if el is not None else None

    # ---- events ----
    def build_events(self) -> dict:
        self.event_of, self.note_of, self.sources = {}, {}, {}
        self.grace = set()  # ids of grace events
        self.cell_events = {}
        out = []
        for c in self.layout["cells"]:
            mid, n = self.cell_key[c["id"]]
            evs = self.ctx.score.bar_of(mid).staves[n].events
            rows = [
                event_json(e, self.new_id, self.event_of, self.note_of, self.sources) for e in evs
            ]
            self.grace |= {r["id"] for r in rows if r["grace"]}
            self.cell_events[c["id"]] = rows
            out.append({"cell": c["id"], "events": rows})
        return {**self.head("scorista-events"), "cells": out}

    # ---- symbols and truth ----
    def build_symbols(self) -> dict:
        # Ids and the order of marks that look alike carry nothing: the marks are shuffled and
        # given random ids from a seed that the public files do not hold (the score ids of
        # what the page draws), then sorted, which keeps the shuffled order among equals.
        secret = "\n".join([self.page_id, *sorted(r.label.id for r in self.marks)])
        rng = random.Random(hashlib.sha256(secret.encode()).hexdigest())
        rng.shuffle(self.marks)
        taken = set()
        for rec in self.marks:
            while (mid := f"m{rng.getrandbits(32):08x}") in taken or mid in self.ctx.source_ids:
                pass
            taken.add(mid)
            rec.mark["id"] = mid
        self.marks.sort(key=lambda r: geo.mark_order_key(r.mark))
        return {
            **self.head("scorista-symbols"),
            "vocabulary": vocabulary.NAME,
            "marks": [r.mark for r in self.marks],
        }

    def build_truth(self) -> dict:
        rows = {}
        for rec in self.marks:
            row = {"source": None, "events": [], "fragment": None, "level": None}
            row["position_from_pitch"] = None
            lab, fam = rec.label, family(rec.mark["cls"])
            if fam == "notehead":
                row["source"] = lab.note_id
                row["events"] = [self.note_of[lab.note_id]]
                sym = self.sym.get(lab.note_id, {}).get("position")
                row["position_from_pitch"] = None if sym is None else sym - 4
            elif rec.kind in ("curve", "hairpin"):
                row["source"] = rec.extra
                row["fragment"] = self.fragment[id(rec)]
                if rec.kind == "curve":
                    row["events"] = self.curve_notes(rec)
            elif rec.kind == "beam":
                row["events"], row["level"] = self.beam_link[id(rec)]
            elif fam in ("dot", "accidental"):  # at most one note (a rest's dot: its event)
                owner = owner_event(lab._g, lab.cls)
                if owner in self.note_of:
                    row["events"] = [self.note_of[owner]]
                elif fam == "dot" and owner in self.event_of:
                    row["events"] = [self.event_of[owner]]
            elif fam in ("stem", "flag", "rest", "artic"):  # exactly one event
                owner = owner_event(lab._g, lab.cls)
                if owner not in self.event_of:
                    raise self.fail(
                        f"{rec.mark['cls']} {lab.id} belongs to no event", rec.mark["box"]
                    )
                row["events"] = [self.event_of[owner]]
                if fam == "rest":
                    row["source"] = owner
            if row["source"] is None and fam != "notehead":
                base = _base(lab.id)
                row["source"] = base if base in self.ctx.source_ids else None
            rows[rec.mark["id"]] = row
        return rows

    def curve_notes(self, rec) -> list:
        el = self.by_id[rec.extra]
        out = []
        pts = rec.mark["geometry"]["points"]
        for key, p in (("startid", pts[0]), ("endid", pts[3])):
            ref = (el.get(key) or "").lstrip("#")
            target = self.by_id.get(ref)
            if target is None:
                continue
            notes = {n.get(XMLID) for n in target.iter(f"{MEI}note")}  # a note or a chord's
            heads = [r for r in self.marks if r.kind == "glyph" and r.label.note_id in notes]
            if not heads:
                continue
            near = min(heads, key=lambda r: abs((r.mark["box"][1] + r.mark["box"][3]) / 2 - p[1]))
            nid = self.note_of.get(near.label.note_id)
            if nid is not None and nid not in out:
                out.append(nid)
        return out

    def resolve_beams(self) -> None:
        """Events each beam stroke spans and its level (`beam_link`): the notes and chords of
        the beam whose stems the stroke touches, in printed order (a stroke of a beam nested in
        it, such as one over grace notes, touches only its own). A hook spans one."""
        stems = {}  # MEI note or chord id -> stem (x, top, bottom, staff)
        for rec in self.marks:
            if rec.kind == "stem":
                (top, bottom) = rec.mark["geometry"]["segments"][0]
                owner = owner_event(rec.label._g, "stem")
                stems[owner] = (top[0], top[1], bottom[1], rec.mark["staff"])
        beams = {}
        for rec in self.marks:
            if rec.kind == "beam":
                beams.setdefault(_base(rec.label.id), []).append(rec)
        self.beam_link = {}
        for src, recs in beams.items():
            for rec, events, level in self.beam_strokes(src, recs, stems):
                if not events:  # drawn apart from its stems: link the stems it spans
                    events = self.spanned(src, rec, stems)
                    self.exceptions["beam stroke touching no stem, linked by its extent"] += 1
                if not events:  # a visible beam over notes the score hides (no stems drawn)
                    el = self.by_id[src]
                    events = [
                        self.event_of[x.get(XMLID)]
                        for x in el.iter(f"{MEI}note", f"{MEI}chord")
                        if x.getparent().tag != f"{MEI}chord" and x.get(XMLID) in self.event_of
                    ]
                    self.exceptions["beam stroke over hidden notes, linked to all of them"] += 1
                if not events:
                    raise self.fail(f"a stroke of beam {src} spans no stem", rec.mark["box"])
                self.beam_link[id(rec)] = (events, level)

    def spanned(self, src, rec, stems) -> list:
        (a, b, width), el = rec.extra, self.by_id[src]
        members = [x.get(XMLID) for x in el.iter(f"{MEI}note", f"{MEI}chord")]
        inside = [
            m
            for m in members
            if m in stems and m in self.event_of and a[0] - width <= stems[m][0] <= b[0] + width
        ]
        return [self.event_of[m] for m in sorted(inside, key=lambda m: stems[m][0])]

    def beam_strokes(self, src, recs, stems):
        """(stroke, events, level) of each stroke of one beam. Level 1 is the stroke that spans
        the most; the others count on by their distance from it in units of the smallest
        stroke gap."""
        el = self.by_id.get(src)
        groups = (f"{MEI}beam", f"{MEI}beamSpan", f"{MEI}fTrem")
        if el is None or el.tag not in groups:
            raise self.fail(f"beam strokes of {src} without a beam element")
        if el.tag == f"{MEI}beamSpan":  # across a barline: every stem the stroke reaches
            members = list(stems)
        else:
            members = [
                x.get(XMLID)
                for x in el.iter(f"{MEI}note", f"{MEI}chord")
                if x.getparent().tag != f"{MEI}chord"
            ]
        primary = max(recs, key=lambda r: r.extra[1][0] - r.extra[0][0]).extra
        gaps = []
        for rec in recs:
            a, b, _ = rec.extra
            xm = (a[0] + b[0]) / 2
            gaps.append(abs((a[1] + b[1]) / 2 - geo.line_y([primary[0], primary[1]], xm)))
        unit = min([g for g in gaps if g > 1], default=1.0)
        out = []
        for rec, gap in zip(recs, gaps, strict=True):
            a, b, width = rec.extra
            if el.tag == f"{MEI}fTrem":  # the bars of a fingered tremolo join its two notes
                inside = [m for m in members if m in self.event_of]
            else:
                inside = [
                    m
                    for m in members
                    if m in stems and m in self.event_of and self._touches(rec, stems[m], width)
                ]
                inside.sort(key=lambda m: stems[m][0])
            out.append((rec, [self.event_of[m] for m in inside], 1 + round(gap / unit)))
        return out

    @staticmethod
    def _touches(rec, stem, width) -> bool:
        """The stroke reaches the stem: the stem's x within the stroke's ends and the stroke's
        centre line within the stem's extent, both up to half the stroke's width and a pixel."""
        (a, b, _), (x, top, bottom, staff) = rec.extra, stem
        tol = width / 2 + 1
        if staff != rec.mark["staff"] or not a[0] - tol <= x <= b[0] + tol:
            return False
        return top - tol <= geo.line_y([a, b], x) <= bottom + tol

    def attributes(self, symbols, events) -> dict:
        out = {}
        for c in self.layout["cells"]:
            mid, n = self.cell_key[c["id"]]
            sb = self.ctx.score.bar_of(mid).staves[n]
            own = [m for m in symbols["marks"] if m["cell"] == c["id"]]
            heads = [m["position"] for m in own if family(m["cls"]) == "notehead"]
            evs = self.cell_events[c["id"]]
            out[c["id"]] = {
                "classes": dict(sorted(Counter(m["cls"] for m in own).items())),
                "noteheads": len(heads),
                "position_min": min(heads, default=None),
                "position_max": max(heads, default=None),
                "ledger_lines_max": max([max(0, (abs(p) - 4) // 2) for p in heads], default=0),
                "chord": any(len(e["notes"]) > 1 for e in evs),
                "second_voice": any(e["voice"] > 1 for e in evs),
                "clefs": sb.clefs,
                "key": sb.key,
                "font": self.ctx.font,
            }
        return out

    def hidden(self) -> list:
        out = []
        measures = {mid for mid, _ in self.cell_of}
        for mid in sorted(measures, key=lambda m: self.ctx.score.bar_of(m).index):
            for el in self.by_id[mid].iter():
                hidden_rest = el.get(XMLID) in self.ctx.score.hidden_rests
                if not isinstance(el.tag, str) or (
                    el.get("visible") != "false" and not hidden_rest
                ):
                    continue
                staff = next((a for a in el.iterancestors(f"{MEI}staff")), None)
                if el.tag == f"{MEI}staff":
                    staff = el
                n = staff.get("n") if staff is not None else None
                out.append(
                    {
                        "source": el.get(XMLID),
                        "element": "rest" if hidden_rest else _local(el),
                        "cell": self.cell_of.get((mid, n)),
                    }
                )
        return out

    def build(self) -> dict:
        """All stage files of the page, by format name."""
        layout = self.build_layout()
        text = self.build_text()
        self.build_marks()
        self.span_sides()
        events = self.build_events()
        self.resolve_beams()
        symbols = self.build_symbols()
        truth = {
            **self.head("scorista-truth"),
            "marks": self.build_truth(),
            "sources": self.sources,
            "hidden": self.hidden(),
            "cells": self.attributes(symbols, events),
        }
        return {
            "scorista-layout": layout,
            "scorista-symbols": symbols,
            "scorista-text": text,
            "scorista-truth": truth,
            "scorista-events": events,
        }


def _union(boxes) -> tuple:
    out = None
    for b in boxes:
        out = svglabels.union(out, tuple(b))
    return out
