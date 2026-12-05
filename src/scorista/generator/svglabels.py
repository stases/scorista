"""Pixel bounding boxes for every drawn symbol on a Verovio SVG page.

Walk the SVG tree, accumulate the affine transform, and compute the exact
geometric extent of every drawing primitive:

* `<use>` glyph references: bbox of the glyph outline in `<defs>` (computed once
  per glyph with svgelements, exact Bezier extrema), mapped through the use
  transform.
* `<path>`, `<polygon>`, `<polyline>`, `<rect>`, `<ellipse>`: their own geometry,
  widened by half the stroke width (only across the line for axis-aligned
  butt-capped strokes such as stems and staff lines).
* `<text>`: Verovio's own text boxes are off by up to ~10 px and lyric syllables
  get none, so each `<text>` is rasterised alone in a small crop with the same
  renderer and its ink box is measured (`text_ink_box`).

Each primitive is owned by its innermost labelled ancestor group (a notehead,
stem, beam, ...).  Primitives under `visibility="hidden"` (inherited through
groups; MusicXML `print-object="no"` and MEI `@visible="false"` become this) draw
nothing and are skipped, so hidden elements get no label and no staff position.
A visible element whose parts are hidden is labelled by what is drawn: a beam
whose notes are all hidden is a beam label with no noteheads or stems under it.
The segments of a tie, slur, hairpin or extender (of a dynamic or a lyric) broken
across systems are labelled `<id>`, `<id>-cont`, `<id>-cont-2`, ...; the class token
`id-<id>` joins them.  The divider between two systems is labelled
`<system id>-divider`.

Verovio's own bounding boxes (`g.bounding-box > rect`) are kept alongside for
comparison.  All output coordinates are PNG pixels; `Page.width` and
`Page.height` are the size of the image `render.rasterise` returns.

Two SVG patches make resvg render Verovio's text correctly: `font-size="0px"` is
removed from `<text>` (otherwise lyrics are dropped), and the bounding-box groups
and label `<title>`s Verovio nests inside `<text>` are removed (otherwise text is
misplaced).  `Page.svg()` returns the patched SVG.
"""

from __future__ import annotations

import copy
import io
import math
import re
from dataclasses import dataclass, field

import numpy as np
import resvg_py
import svgelements
from lxml import etree
from PIL import Image

from .render import pixel_size, resvg_fonts

SVG_NS = "http://www.w3.org/2000/svg"
XLINK = "{http://www.w3.org/1999/xlink}href"

# Verovio group class -> label class.  Groups listed here own the primitives
# drawn inside them (unless a nested labelled group claims them first).
LABEL_CLASSES = {
    "notehead": "notehead",
    "rest": "rest",
    "mRest": "rest",
    "multiRest": "rest",
    "accid": "accidental",
    "keyAccid": "keyAccidental",
    "clef": "clef",
    "meterSig": "timeSig",
    "barLine": "barline",
    "stem": "stem",
    "beam": "beam",
    "beamSpan": "beam",  # a beam across a barline
    "flag": "flag",
    "bTrem": "tremolo",
    "fTrem": "tremolo",
    "dots": "dot",
    "tie": "tie",
    "slur": "slur",
    "ledgerLines": "ledgerLine",  # split into one label per line
}
# Groups that only structure the page; they never own primitives directly
# (except staff lines, handled specially).
CONTAINERS = {
    "page-margin",
    "definition-scale",
    "mdiv",
    "score",
    "system",
    "section",
    "measure",
    "staff",
    "layer",
    "note",
    "chord",
    "keySig",
    "tuplet",
    "graceGrp",
    "ligature",
    "pageMilestone",
    "systemMilestone",
    "pb",
    "sb",
    "pageMilestoneEnd",
    "systemMilestoneEnd",
    "verse",
    "rend",
    "lb",
    "space",
    "mSpace",
}

Box = tuple  # (x0, y0, x1, y1)
# Verovio writes coordinates it never set as VRV_UNSET (-2**31 + 1): the frame of an empty
# direction text, or the strings after it, are drawn there. Nothing that far out reaches the
# page (checked for texts: `drop_unset_runs`).
UNSET = 2**30


def union(a: Box | None, b: Box | None) -> Box | None:
    if a is None:
        return b
    if b is None:
        return a
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


@dataclass
class Label:
    cls: str
    id: str
    box: Box | None = None  # geometric ink box (px)
    vrv_box: Box | None = None  # Verovio's svgBoundingBoxes box (px)
    glyph: str | None = None  # SMuFL code point of the (first) glyph
    measure: str | None = None
    staff: str | None = None  # SVG staff group id (encoded staff)
    system: int | None = None
    text_only: bool = False  # box comes from an isolated text render
    note_id: str | None = None  # for noteheads: the MEI/SVG note id
    elems: list = field(default_factory=list)  # lxml primitives (for pixel checks)
    part_boxes: list = field(default_factory=list)  # ink box (px) of each primitive in `elems`
    _g: object = field(default=None, repr=False)  # the owning SVG group

    def as_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k not in ("elems", "part_boxes", "_g")}
        for k in ("box", "vrv_box"):
            if d[k] is not None:
                d[k] = [round(v, 2) for v in d[k]]
        return d


@dataclass
class StaffInstance:
    """One staff inside one measure: its five line y-coordinates (px)."""

    id: str
    measure: str
    system: int
    line_ys: list  # top to bottom, line centres
    x0: float
    x1: float
    line_box: Box  # extent of the lines incl. stroke


@dataclass
class TextPiece:
    """One line of a drawn `<text>` element: its ink box (px), its string, the label that
    owns it and the `@label` of the text's first `<rend>` (Verovio writes it as
    `<title class="labelAttr">`)."""

    owner: Label | None
    box: Box
    text: str
    rend_label: str | None = None


@dataclass
class Page:
    width: int
    height: int
    labels: list
    staves: dict  # staff id -> StaffInstance
    measures: dict  # measure id -> {"box", "ink", "system", "staves"}
    systems: list  # [{"id", "box", "ink"}]
    tree: etree._ElementTree
    unlabelled: list = field(default_factory=list)  # drawn primitives no label owns
    texts: list = field(default_factory=list)  # TextPiece per line of text, in drawing order
    undrawn: int = 0  # music-font characters of texts that draw nothing (no SMuFL text font)
    unplaced: int = 0  # primitives Verovio left at its unset position, far off the page

    def svg(self) -> str:
        """The patched SVG (no bounding-box helpers) used for rasterising."""
        return etree.tostring(self.tree.getroot(), encoding="unicode")


def _local(tag) -> str:
    return tag.split("}")[-1] if isinstance(tag, str) else ""


def _classes(el) -> list:
    return (el.get("class") or "").split()


def _is_lb(e) -> bool:
    return _local(e.tag) == "tspan" and "lb" in _classes(e)


def _lines(el) -> list:
    """The <text> element's drawn strings, one per line (Verovio starts a line after each
    `<tspan class="lb">`), whitespace collapsed; <title> text is not drawn."""
    lines = [[]]
    for e in el.iter():
        if _is_lb(e):
            lines.append([])
        elif _local(e.tag) != "title" and e.text:
            lines[-1].append(e.text)
    return [" ".join("".join(parts).split()) for parts in lines]


def _map_box(m: svgelements.Matrix, box: Box) -> Box:
    xs, ys = [], []
    for x, y in ((box[0], box[1]), (box[2], box[1]), (box[0], box[3]), (box[2], box[3])):
        p = m.point_in_matrix_space((x, y))
        xs.append(p.x)
        ys.append(p.y)
    return (min(xs), min(ys), max(xs), max(ys))


def _glyph_bbox(defs_g, cache: dict) -> Box:
    """Exact outline bbox of a glyph <g> in <defs> (glyph-local units)."""
    key = defs_g.get("id")
    if key not in cache:
        box = None
        for p in defs_g.iter(f"{{{SVG_NS}}}path"):
            path = svgelements.Path(p.get("d"))
            if p.get("transform"):
                path *= svgelements.Matrix(p.get("transform"))
            bb = path.bbox()
            if bb is not None:
                box = union(box, tuple(float(v) for v in bb))
        cache[key] = box
    return cache[key]


def _float(el, name, default=0.0):
    v = el.get(name)
    return float(v) if v not in (None, "") else default


def _primitive_box(el) -> Box | None:
    """Local-coordinate ink box of a single drawing primitive."""
    tag = _local(el.tag)
    sw = _float(el, "stroke-width", 0.0)
    h = sw / 2
    if tag == "path":
        path = svgelements.Path(el.get("d"))
        bb = path.bbox()
        if bb is None:
            return None
        x0, y0, x1, y1 = (float(v) for v in bb)
        segs = [s for s in path.segments() if not isinstance(s, svgelements.Move)]
        cap = el.get("stroke-linecap", "butt")
        if len(segs) == 1 and isinstance(segs[0], svgelements.Line) and cap == "butt":
            if x0 == x1:  # vertical line: widen horizontally only
                return (x0 - h, y0, x1 + h, y1)
            if y0 == y1:  # horizontal line
                return (x0, y0 - h, x1, y1 + h)
        return (x0 - h, y0 - h, x1 + h, y1 + h)
    if tag in ("polygon", "polyline"):
        nums = [float(v) for v in re.split(r"[ ,]+", el.get("points").strip())]
        xs, ys = nums[0::2], nums[1::2]
        return (min(xs) - h, min(ys) - h, max(xs) + h, max(ys) + h)
    if tag == "rect":
        x, y = _float(el, "x"), _float(el, "y")
        return (x - h, y - h, x + _float(el, "width") + h, y + _float(el, "height") + h)
    if tag in ("ellipse", "circle"):
        cx, cy = _float(el, "cx"), _float(el, "cy")
        rx = _float(el, "rx", _float(el, "r"))
        ry = _float(el, "ry", _float(el, "r"))
        return (cx - rx - h, cy - ry - h, cx + rx + h, cy + ry + h)
    return None


def _text_alone(text_el, keep=None):
    """An SVG with only `text_el` (its ancestors' transforms, classes and the page CSS kept),
    and its copy of the text. With `keep`, a set of (element, "text" or "tail") runs of
    `text_el`, every other run of the copy is blanked."""
    root = text_el.getroottree().getroot()
    runs = list(_runs(text_el))
    t = copy.deepcopy(text_el)
    if keep is not None:
        for (e, part), (c, _) in zip(runs, _runs(t), strict=True):
            if (e, part) not in keep:
                setattr(c, part, None)
    for sub in list(t.iter(f"{{{SVG_NS}}}g", f"{{{SVG_NS}}}title")):
        if _local(sub.tag) == "title" or "bounding-box" in _classes(sub):
            sub.getparent().remove(sub)
    if t.get("font-size") == "0px":
        del t.attrib["font-size"]
    mini = etree.Element(root.tag, dict(root.attrib), nsmap=root.nsmap)
    st = root.find(f"{{{SVG_NS}}}style")
    if st is not None:
        mini.append(copy.deepcopy(st))
    parent = mini
    for anc in reversed(list(text_el.iterancestors())[:-1]):
        c = etree.SubElement(parent, anc.tag, dict(anc.attrib))
        if _local(anc.tag) == "svg":
            c.set("width", root.get("width"))
            c.set("height", root.get("height"))
        parent = c
    parent.append(t)
    return mini, t


def _alpha(mini, zoom: float, X0: int, Y0: int, Wc: int, Hc: int) -> np.ndarray:
    """Alpha of the pixel window (X0, Y0, Wc, Hc) of the page, drawn from `mini`."""
    mini.set("width", f"{Wc}px")
    mini.set("height", f"{Hc}px")
    mini.set("viewBox", f"{X0 / zoom} {Y0 / zoom} {Wc / zoom} {Hc / zoom}")
    png = resvg_py.svg_to_bytes(
        svg_string=etree.tostring(mini, encoding="unicode"), **resvg_fonts()
    )
    return np.asarray(Image.open(io.BytesIO(bytes(png))).convert("RGBA"))[:, :, 3]


def _page_px(root, zoom: float) -> tuple:
    return pixel_size(
        float(root.get("width").rstrip("px")), float(root.get("height").rstrip("px")), zoom
    )


def text_ink_box(
    text_el, m: svgelements.Matrix, zoom: float, threshold: int = 128, line: int | None = None
) -> Box | None:
    """Rasterise one <text> element alone (with its ancestors' transforms,
    classes and the page CSS) in a crop around its anchor; return its ink box (px).
    With `line`, only that line of the text (see `_lines`) is drawn. The crop never
    leaves the page: ink beyond the page is not on the page image."""
    keep = None
    if line is not None:  # blank the other lines; each line has its own anchor
        k, keep = 0, set()
        for e, part in _runs(text_el):
            if part == "text":
                k += _is_lb(e)
            if k == line:
                keep.add((e, part))
    mini, t = _text_alone(text_el, keep)
    W, H = _page_px(text_el.getroottree().getroot(), zoom)
    # crop estimate from the anchor points and font size (SVG default x/y is 0)
    xs = [float(e.get("x").split()[0]) for e in t.iter() if e.get("x")]
    ys = [float(e.get("y").split()[0]) for e in t.iter() if e.get("y")]
    xs = [v for v in xs if abs(v) < UNSET] or [0.0]  # anchors of dropped strings do not count
    ys = [v for v in ys if abs(v) < UNSET] or [0.0]
    sizes = [float(e.get("font-size").rstrip("px")) for e in t.iter() if e.get("font-size")]
    fs = max(sizes or [400.0])
    nchar = max(len("".join(t.itertext()).strip()), 1)
    half = nchar * fs * 0.75 + fs
    p0 = m.point_in_matrix_space((min(xs) - half, min(ys) - 1.6 * fs))
    p1 = m.point_in_matrix_space((max(xs) + half, max(ys) + 0.8 * fs))
    for _ in range(3):
        X0, Y0 = max(0, math.floor(p0.x)), max(0, math.floor(p0.y))
        X1, Y1 = min(W, math.ceil(p1.x)), min(H, math.ceil(p1.y))
        if X1 <= X0 or Y1 <= Y0:
            return None
        a = _alpha(mini, zoom, X0, Y0, X1 - X0, Y1 - Y0)
        yy, xx = np.nonzero(a >= threshold)
        if len(xx) == 0:
            return None
        inside = (
            (xx.min() > 0 or X0 == 0)
            and (yy.min() > 0 or Y0 == 0)
            and (xx.max() < X1 - X0 - 1 or X1 == W)
            and (yy.max() < Y1 - Y0 - 1 or Y1 == H)
        )
        if inside:
            return (
                float(X0 + xx.min()),
                float(Y0 + yy.min()),
                float(X0 + xx.max() + 1),
                float(Y0 + yy.max() + 1),
            )
        # ink touches the crop border inside the page: grow the crop and retry
        dx, dy = (p1.x - p0.x), (p1.y - p0.y)
        p0 = svgelements.Point(p0.x - dx, p0.y - dy)
        p1 = svgelements.Point(p1.x + dx, p1.y + dy)
    return None


def _runs(text_el):
    """(element, "text" or "tail") for every string of a <text> in drawing order, without
    the bounding boxes and titles Verovio nests in it."""
    for e in text_el.iter():
        if _local(e.tag) == "title" or any(
            "bounding-box" in _classes(a) for a in (e, *e.iterancestors())
        ):
            continue
        yield e, "text"
        if e is not text_el:
            yield e, "tail"


def unset_runs(text_el) -> list:
    """The strings of a <text> that Verovio drew at its unset position: a <text> or <tspan>
    with an x or y that far out moves the pen there, the next one with a coordinate moves it
    back, and every non-blank string in between (also a tail) is drawn off the page."""
    pen = {"x": 0.0, "y": 0.0}
    out = []
    for e, part in _runs(text_el):
        if part == "text":
            for k in ("x", "y"):
                if e.get(k):
                    pen[k] = float(e.get(k).split()[0])
        string = getattr(e, part)
        if string and string.strip() and max(abs(pen["x"]), abs(pen["y"])) >= UNSET:
            out.append((e, part))
    return out


def drop_unset_runs(text_el, zoom: float) -> int:
    """Blank the strings of `text_el` drawn at Verovio's unset position (`unset_runs`) and
    return how many; raises if those strings put any ink on the page."""
    runs = unset_runs(text_el)
    if not runs:
        return 0
    mini, _ = _text_alone(text_el, set(runs))
    W, H = _page_px(text_el.getroottree().getroot(), zoom)
    if (_alpha(mini, zoom, 0, 0, W, H) > 0).any():
        raise ValueError(
            f"text {text_el.getparent().get('id')}: strings at Verovio's unset position "
            f"{[getattr(e, p).strip() for e, p in runs]} draw on the page"
        )
    for e, part in runs:
        setattr(e, part, None)
    return len(runs)


def parse_page(svg_text: str, zoom: float) -> Page:
    """Parse one Verovio SVG page.  `zoom` = PNG pixels per SVG px."""
    tree = etree.ElementTree(etree.fromstring(svg_text.encode()))
    root = tree.getroot()
    width, height = pixel_size(
        float(root.get("width").rstrip("px")), float(root.get("height").rstrip("px")), zoom
    )
    defs = {
        g.get("id"): g
        for g in root.iter(f"{{{SVG_NS}}}g")
        if g.getparent().tag == f"{{{SVG_NS}}}defs"
    }
    glyph_boxes: dict = {}  # defs glyph id -> outline box

    labels: list[Label] = []
    staves: dict = {}
    measures: dict = {}
    systems: list = []
    vrv_boxes: dict = {}  # element id -> Verovio's own bounding box (px)
    to_remove: list = []  # bounding-box groups / label titles: stripped before rasterising
    unlabelled: list = []  # drawn primitives that no label owns (should be empty)
    texts: list[TextPiece] = []
    undrawn = [0]  # music-font characters of texts that draw nothing
    unplaced = [0]  # primitives at Verovio's unset position
    continuations: dict = {}  # tie/slur id -> number of continuation segments so far

    def _continuation(span: str) -> str:
        n = continuations[span] = continuations.get(span, 0) + 1
        return f"{span}-cont" if n == 1 else f"{span}-cont-{n}"

    def visit(el, m, owner, ctx):
        tag = _local(el.tag)
        if tag == "title":
            to_remove.append(el)
            return
        if tag in ("defs", "style", "desc"):
            return
        if el.get("visibility") is not None:  # inherited, a descendant may override it
            ctx = {**ctx, "hidden": el.get("visibility") != "visible"}
        if el.get("transform") and tag != "use":
            m = svgelements.Matrix(el.get("transform")) * m
        cls = _classes(el)
        c0 = cls[0] if cls else None

        if tag == "svg" and el.get("viewBox") is not None and el is not root:
            # nested definition-scale svg: viewBox -> parent viewport (same size as root)
            vb = [float(v) for v in el.get("viewBox").split()]
            sx = float(root.get("width").rstrip("px")) / vb[2]
            sy = float(root.get("height").rstrip("px")) / vb[3]
            m = (
                svgelements.Matrix(f"translate({-vb[0]},{-vb[1]})")
                * svgelements.Matrix(f"scale({sx},{sy})")
                * m
            )

        if tag == "g":
            if "placeholder" in cls:
                return
            if "bounding-box" in cls:
                r = el.find(f"{{{SVG_NS}}}rect")
                if r is not None:
                    vb = _map_box(m, _primitive_box(r))
                    if owner is not None and owner._g is el.getparent():
                        owner.vrv_box = vb  # also right for tie/slur continuations sharing an id
                    else:
                        vrv_boxes.setdefault(el.get("id", "")[len("bbox-") :], vb)
                to_remove.append(el)
                return
            ctx = dict(ctx)
            if c0 == "system":
                ctx["system"] = len(systems)
                systems.append({"id": el.get("id"), "box": None, "ink": None})
            elif c0 == "measure":
                ctx["measure"] = el.get("id")
                measures[el.get("id")] = {
                    "box": None,
                    "ink": None,
                    "system": ctx.get("system"),
                    "staves": [],
                }
            elif c0 == "staff":
                ctx["staff"] = el.get("id")
            elif c0 == "note":
                ctx["note"] = el.get("id")

            span = next((c[3:] for c in cls if c.startswith("id-")), None)
            if c0 in LABEL_CLASSES and c0 != "ledgerLines":
                lid = el.get("id")
                if lid is None and c0 == "notehead":
                    lid = f"{ctx.get('note')}-head"
                elif lid is None:  # continuation of a tie/slur across a system break
                    lid = _continuation(span or "?")
                owner = Label(
                    cls=LABEL_CLASSES[c0],
                    id=lid,
                    measure=ctx.get("measure"),
                    staff=ctx.get("staff"),
                    system=ctx.get("system"),
                    _g=el,
                )
                labels.append(owner)
                if c0 == "notehead":
                    owner.note_id = ctx.get("note")
            elif c0 == "ledgerLines":
                ctx["ledger"] = True
                owner = None
            elif (
                c0 is not None
                and c0 not in CONTAINERS
                and (el.get("id") or span or c0 == "systemDivider")
            ):
                # Without an id of its own: the continuation of a hairpin, a dynamic's or a
                # lyric's extender across a system break (named like tie continuations), or
                # the divider between two systems.
                if el.get("id"):
                    lid = el.get("id")
                elif span:
                    lid = _continuation(span)
                else:
                    lid = f"{systems[ctx['system']]['id']}-divider"
                owner = Label(
                    cls="other:" + c0,
                    id=lid,
                    measure=ctx.get("measure"),
                    staff=ctx.get("staff"),
                    system=ctx.get("system"),
                    _g=el,
                )
                labels.append(owner)
            elif c0 in ("staff", "measure", "system", "layer", "keySig", "note", "chord", "tuplet"):
                # a container resets ownership; a keySig also gets a label of its own
                if c0 == "keySig":
                    ks = Label(
                        cls="keySig",
                        id=el.get("id"),
                        measure=ctx.get("measure"),
                        staff=ctx.get("staff"),
                        system=ctx.get("system"),
                    )
                    labels.append(ks)
                    ctx["keysig"] = ks
                owner = None
            for child in el:
                visit(child, m, owner, ctx)
            return

        if tag == "svg":
            for child in el:
                visit(child, m, owner, ctx)
            return

        # ---- drawing primitives ----
        if tag == "text":
            # Verovio sets font-size="0px" on <text> and the real size on an
            # inner <tspan>; resvg then drops lyrics and garbles other text.
            if el.get("font-size") == "0px":
                del el.attrib["font-size"]
            for sub in el.iter(f"{{{SVG_NS}}}g", f"{{{SVG_NS}}}title"):
                if _local(sub.tag) == "title" or "bounding-box" in _classes(sub):
                    to_remove.append(sub)
        if ctx.get("hidden"):  # visibility="hidden" (e.g. MEI @visible="false"): no ink
            return
        box = None
        glyph = None
        text_only = False
        if tag == "use":
            ref = el.get(XLINK) or el.get("href")
            local = _glyph_bbox(defs.get(ref.lstrip("#")), glyph_boxes)
            um = svgelements.Matrix(el.get("transform")) * m if el.get("transform") else m
            box = _map_box(um, local)
            glyph = ref.lstrip("#").split("-")[0]
        elif tag == "text":
            dropped = drop_unset_runs(el, zoom)  # strings Verovio never positioned
            unplaced[0] += dropped
            if dropped and not "".join(_lines(el)).strip():
                return
            text_only = True
            box = text_ink_box(el, m, zoom)
            if box is not None:
                attr = next(
                    (t.text for t in el.iter(f"{{{SVG_NS}}}title") if "labelAttr" in _classes(t)),
                    None,
                )
                lines = _lines(el)
                if len(lines) == 1:
                    texts.append(TextPiece(owner, box, lines[0], attr))
                for k, string in enumerate(lines if len(lines) > 1 else []):
                    line_box = text_ink_box(el, m, zoom, line=k) if string else None
                    if line_box is not None:
                        texts.append(TextPiece(owner, line_box, string, attr))
        else:
            local = _primitive_box(el)
            if local is not None and max(abs(v) for v in local) >= UNSET:
                unplaced[0] += 1  # never positioned by Verovio: drawn nowhere on the page
                return
            if local is not None:
                box = _map_box(m, local)
        if box is None:
            # a text of music-font characters only draws nothing: the rasteriser has no
            # SMuFL text font (see vocabulary.text)
            string = "".join(_lines(el)).strip()
            drawn = [c for c in string if not 0xE000 <= ord(c) <= 0xF8FF]
            if text_only and "".join(drawn).strip():
                unlabelled.append(("text-not-measured", tag, None))
            elif text_only:
                undrawn[0] += len(string) - len(drawn)
            return

        parent_cls = _classes(el.getparent())
        if parent_cls[:1] == ["staff"] and tag == "path":  # a staff line
            sid = ctx["staff"]
            si = staves.get(sid)
            yc = (box[1] + box[3]) / 2
            if si is None:
                si = staves[sid] = StaffInstance(
                    sid, ctx.get("measure"), ctx.get("system"), [], box[0], box[2], box
                )
                measures[ctx["measure"]]["staves"].append(sid)
            si.line_ys.append(yc)
            si.line_box = union(si.line_box, box)
        elif ctx.get("ledger"):
            lab = Label(
                cls="ledgerLine",
                id=f"{ctx.get('staff')}-ledger{len(labels)}",
                box=box,
                measure=ctx.get("measure"),
                staff=ctx.get("staff"),
                system=ctx.get("system"),
            )
            lab.elems.append(el)
            lab.part_boxes.append(box)
            labels.append(lab)
        elif tag == "path" and parent_cls[:1] == ["system"]:
            lab = Label(
                cls="other:systemStartLine",
                id=f"{el.getparent().get('id')}-startline",
                box=box,
                system=ctx.get("system"),
            )
            lab.elems.append(el)
            lab.part_boxes.append(box)
            labels.append(lab)
        elif owner is not None:
            owner.text_only = owner.text_only or text_only
            owner.box = union(owner.box, box)
            owner.glyph = owner.glyph or glyph
            owner.elems.append(el)
            owner.part_boxes.append(box)
        else:
            unlabelled.append((parent_cls[0] if parent_cls else "?", tag, [round(v) for v in box]))
        # every primitive contributes to the measure / system ink extents
        if ctx.get("measure"):
            mm = measures[ctx["measure"]]
            mm["ink"] = union(mm["ink"], box)
        if ctx.get("system") is not None:
            systems[ctx["system"]]["ink"] = union(systems[ctx["system"]]["ink"], box)
        if ctx.get("keysig") is not None:
            ctx["keysig"].box = union(ctx["keysig"].box, box)
            if el not in ctx["keysig"].elems:
                ctx["keysig"].elems.append(el)

    visit(root, svgelements.Matrix(f"scale({zoom})"), None, {})
    # Verovio nests its bounding-box <g> inside <text>/<tspan>, which is invalid
    # SVG and makes resvg misplace text; drop them before rasterising.
    for el in to_remove:
        parent = el.getparent()
        if el.tail and el.tail.strip():
            prev = el.getprevious()
            if prev is not None:
                prev.tail = (prev.tail or "") + el.tail
            else:
                parent.text = (parent.text or "") + el.tail
        parent.remove(el)

    # Attach Verovio's boxes (a notehead has no id: use its note's box).  Groups
    # that drew nothing (e.g. Verovio's invisible <accid> for implied accidentals
    # from kern/MusicXML input) are dropped.
    for lab in labels:
        lab.vrv_box = lab.vrv_box or vrv_boxes.get(lab.note_id if lab.cls == "notehead" else lab.id)
    labels = [
        lab
        for lab in labels
        if lab.box is not None and lab.box[2] > lab.box[0] and lab.box[3] > lab.box[1]
    ]

    for si in staves.values():
        si.line_ys.sort()
    for mm in measures.values():
        for sid in mm["staves"]:
            mm["box"] = union(mm["box"], staves[sid].line_box)
        if mm["system"] is not None and mm["box"] is not None:
            systems[mm["system"]]["box"] = union(systems[mm["system"]]["box"], mm["box"])
    return Page(
        width,
        height,
        labels,
        staves,
        measures,
        systems,
        tree,
        unlabelled,
        texts,
        undrawn[0],
        unplaced[0],
    )
