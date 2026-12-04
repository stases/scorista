"""Build the end-to-end fixture tests/data/fixtures/trio from tests/data/fixture_trio.mei.

    .venv/bin/python tests/formats/build_fixture.py [--out DIR]

The generator (`scorista.generator`) renders the page and labels every drawn mark with a
box, a class, its SVG group and its staff and bar. Everything else the stage files need is
filled in here from the generator's SVG and from the score: strokes and curves, barlines,
staff polylines, cells, text blocks and strings, ownership, the evaluator-only truth, events,
the score model, provenance, cell attributes and example cuts. The fields filled here are
the list "What the generator must still produce" in docs/formats.md. This script handles
what the fixture score contains and raises on anything else; it is not the generator.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import itertools
import math
import random
import shutil
import sys
import tempfile
from collections import Counter
from fractions import Fraction
from pathlib import Path

import svgelements
from lxml import etree

from scorista import __version__, formats
from scorista.formats import geometry as geo
from scorista.formats.schema import family as geo_family
from scorista.generator import render, staffpos, svglabels

ROOT = Path(__file__).parents[2]
SCORE = ROOT / "tests" / "data" / "fixture_trio.mei"
OUT = ROOT / "tests" / "data" / "fixtures" / "trio"
SCORE_ID = "fixture_trio"
FONT = "Leland"
SEED = 1
OPTIONS = {"xmlIdSeed": SEED, "breaks": "encoded", "adjustPageHeight": True, "spacingStaff": 8}
GREY_LEVELS = 32
VOCABULARY = "glyph-0"
# glyph-0: SMuFL code point -> class. One class per glyph shape: the same glyph has the same
# class wherever it is drawn (a sharp in a key signature and before a note), and glyphs that
# look different have different classes (docs/formats.md, "Classes").
GLYPHS = {
    "E0A0": "notehead.doublewhole",
    "E0A2": "notehead.whole",
    "E0A3": "notehead.half",
    "E0A4": "notehead.black",
    "E4E2": "rest.doublewhole",
    "E4E3": "rest.whole",
    "E4E4": "rest.half",
    "E4E5": "rest.quarter",
    "E4E6": "rest.8th",
    "E4E7": "rest.16th",
    "E4E8": "rest.32nd",
    "E050": "clef.g",
    "E052": "clef.g.8vb",
    "E053": "clef.g.8va",
    "E05C": "clef.c",
    "E062": "clef.f",
    "E07A": "clef.g.change",
    "E07B": "clef.c.change",
    "E07C": "clef.f.change",
    "E260": "accidental.flat",
    "E261": "accidental.natural",
    "E262": "accidental.sharp",
    "E263": "accidental.doublesharp",
    "E264": "accidental.doubleflat",
    **{f"E08{d}": f"timesig.{d}" for d in range(10)},
    "E08A": "timesig.common",
    "E08B": "timesig.cut",
    "E240": "flag.8th.up",
    "E241": "flag.8th.down",
    "E242": "flag.16th.up",
    "E243": "flag.16th.down",
    "E4A0": "artic.accent",
    "E4A1": "artic.accent",
    "E4A2": "artic.staccato",
    "E4A3": "artic.staccato",
    "E4A4": "artic.tenuto",
    "E4A5": "artic.tenuto",
}
CUT_SPACE = 20  # px per staff space in the example cuts
CUT_ROWS = 8  # staff spaces of margin above and below the staff in the example cuts
CUT_SIDE = 2  # staff spaces of horizontal margin of the cell_margin cut

MEI = staffpos.MEI
XMLID = staffpos.XMLID
TEXT_ROLES = {
    "other:label": "instrument_name",
    "other:labelAbbr": "instrument_name",
    "other:tempo": "tempo",
    "other:dynam": "dynamic",
    "other:dir": "direction",
    "other:syl": "lyric",
    "other:mNum": "bar_number",
    "other:reh": "other",
    "other:pgHead": "title",
}
LAYOUT_CLASSES = {"barline", "other:systemStartLine", "other:grpSym"}
SPANS = {"slur", "tie", "other:hairpin"}
BARLINE_FORMS = {
    None: "single",
    "single": "single",
    "dbl": "double",
    "end": "final",
    "rptend": "repeat_end",
    "rptboth": "repeat_both",
    "dashed": "dashed",
    "dotted": "dotted",
    "invis": "invisible",
}
GROUP_KINDS = {"brace": "brace", "bracket": "bracket", "bracketsq": "square", "line": "line"}
ARTICULATIONS = {"stacc": "staccato", "acc": "accent", "ten": "tenuto", "marc": "strong-accent"}
SHARPS, FLATS = "FCGDAEB", "BEADGCF"
GT = "ground-truth"


def r2(v: float) -> float:
    return round(float(v), 2)


def pt(p) -> list[float]:
    return [r2(p[0]), r2(p[1])]


def local(tag) -> str:
    return tag.split("}")[-1] if isinstance(tag, str) else ""


def classes(el) -> list[str]:
    return (el.get("class") or "").split()


# ---- SVG geometry ---------------------------------------------------------------------------
def element_matrix(el, root, zoom: float) -> svgelements.Matrix:
    """SVG units of `el` -> page pixels, built as `svglabels.parse_page` builds it."""
    m = svgelements.Matrix(f"scale({zoom})")
    for a in [*reversed(list(el.iterancestors())), el]:
        tag = local(a.tag)
        if a.get("transform") and tag != "use":
            m = svgelements.Matrix(a.get("transform")) * m
        if tag == "svg" and a.get("viewBox") is not None and a is not root:
            vb = [float(v) for v in a.get("viewBox").split()]
            sx = float(root.get("width").rstrip("px")) / vb[2]
            sy = float(root.get("height").rstrip("px")) / vb[3]
            m = (
                svgelements.Matrix(f"translate({-vb[0]},{-vb[1]})")
                * svgelements.Matrix(f"scale({sx},{sy})")
                * m
            )
    return m


def px_width(el, m: svgelements.Matrix) -> float:
    return float(el.get("stroke-width", "0")) * math.sqrt(abs(m.a * m.d - m.b * m.c))


def path_segments(el, m):
    """The drawn segments of a <path>, mapped to pixels."""
    return [
        s
        for s in (svgelements.Path(el.get("d")) * m).segments()
        if not isinstance(s, svgelements.Move)
    ]


def line_of(el, root, zoom):
    """End points (sorted left to right, then top to bottom) and width of a one-line path."""
    m = element_matrix(el, root, zoom)
    (seg,) = path_segments(el, m)
    assert isinstance(seg, svgelements.Line), el.get("d")
    a, b = sorted([(seg.start.x, seg.start.y), (seg.end.x, seg.end.y)])
    return a, b, px_width(el, m)


def beam_strokes(label, root, zoom):
    """One centre line and vertical thickness per beam polygon (one polygon per beam line)."""
    out = []
    for el in label.elems:
        assert local(el.tag) == "polygon", el.tag
        m = element_matrix(el, root, zoom)
        nums = [float(v) for v in el.get("points").replace(",", " ").split()]
        pts = [m.point_in_matrix_space((x, y)) for x, y in zip(nums[0::2], nums[1::2], strict=True)]
        pts = sorted((p.x, p.y) for p in pts)
        (l1, l2), (q1, q2) = pts[:2], pts[2:]
        width = (abs(l1[1] - l2[1]) + abs(q1[1] - q2[1])) / 2
        out.append(([l1[0], (l1[1] + l2[1]) / 2], [q1[0], (q1[1] + q2[1]) / 2], width))
    return out


def curve_of(label, root, zoom):
    """Centre Bezier and largest thickness of a slur or tie drawn as a filled lens: the
    outer curve p0-a1-a2-p3, then the inner curve back p3-b2-b1-p0."""
    (el,) = label.elems
    m = element_matrix(el, root, zoom)
    outer, inner = path_segments(el, m)
    p0, a1, a2, p3 = outer.start, outer.control1, outer.control2, outer.end
    b2, b1 = inner.control1, inner.control2
    c1 = ((a1.x + b1.x) / 2, (a1.y + b1.y) / 2)
    c2 = ((a2.x + b2.x) / 2, (a2.y + b2.y) / 2)
    o, i = outer.point(0.5), inner.point(0.5)
    width = math.hypot(o.x - i.x, o.y - i.y) + px_width(el, m)
    pts = [(p0.x, p0.y), c1, c2, (p3.x, p3.y)]
    return (pts if pts[0][0] <= pts[3][0] else pts[::-1]), width


def hairpin_segments(label, root, zoom):
    (el,) = label.elems
    assert local(el.tag) == "polyline", el.tag
    m = element_matrix(el, root, zoom)
    nums = [float(v) for v in el.get("points").replace(",", " ").split()]
    pts = [m.point_in_matrix_space((x, y)) for x, y in zip(nums[0::2], nums[1::2], strict=True)]
    segs = [sorted([(a.x, a.y), (b.x, b.y)]) for a, b in itertools.pairwise(pts)]
    return segs, px_width(el, m)


def segments(pairs, offset) -> dict:
    """Straight strokes (left end first) with one offset vector, rounded to 0.01 px."""
    return {
        "kind": "segments",
        "segments": [[pt(a), pt(b)] for a, b in pairs],
        "offset": [r2(offset[0]), r2(offset[1])],
    }


def text_string(label) -> str:
    return " ".join(" ".join("".join(e.itertext()) for e in label.elems).split())


# ---- score walk -----------------------------------------------------------------------------
def fifths_of(keysig: str) -> int:
    if keysig in (None, "0"):
        return 0
    return int(keysig[:-1]) * (1 if keysig[-1] == "s" else -1)


def clef_name(c: dict) -> str:
    octave = {("8", "above"): "+8", ("8", "below"): "-8"}.get((c.get("dis"), c.get("place")), "")
    return f"{c['shape']}{c['line']}{octave}"


def clef_value(c: dict) -> dict:
    octave = {("8", "above"): 1, ("8", "below"): -1}.get((c.get("dis"), c.get("place")), 0)
    return {"sign": c["shape"], "line": int(c["line"]), "octave": octave}


def notated(el, ratio: Fraction) -> Fraction:
    d = Fraction(1, int(el.get("dur")))
    return d * (2 - Fraction(1, 2 ** int(el.get("dots", "0")))) * ratio


ALTERS = {"s": 1, "f": -1, "n": 0, "ss": 2, "x": 2, "ff": -2}


def walk_score(root):
    """Per measure and staff: clef at the start, clef, key and time changes, the events
    (with their MEI source ids) and the second-voice flag."""
    clef, key, time = {}, 0, None
    pending_all, pending_clef = [], {}  # changes at onset 0 of the next measure
    tie_starts = {t.get("startid", "").lstrip("#") for t in root.iter(f"{MEI}tie")}
    measures = []
    for el in root.iter(f"{MEI}scoreDef", f"{MEI}staffDef", f"{MEI}measure"):
        tag = local(el.tag)
        if tag == "scoreDef":
            if el.get("keysig") is not None:
                key = fifths_of(el.get("keysig"))
                pending_all.append({"onset": "0", "kind": "key", "value": {"fifths": key}})
            if el.get("meter.count") is not None:
                time = (int(el.get("meter.count")), int(el.get("meter.unit")))
                pending_all.append(
                    {
                        "onset": "0",
                        "kind": "time",
                        "value": {"beats": time[0], "beat_type": time[1]},
                    }
                )
        elif tag == "staffDef":
            if el.get("clef.shape") is not None:
                c = {
                    "shape": el.get("clef.shape"),
                    "line": el.get("clef.line"),
                    "dis": el.get("clef.dis"),
                    "place": el.get("clef.dis.place"),
                }
                clef[el.get("n")] = c
                pending_clef[el.get("n")] = [{"onset": "0", "kind": "clef", "value": clef_value(c)}]
        else:
            bar = Fraction(time[0], time[1])
            row = {"id": el.get(XMLID), "n": el.get("n"), "staves": {}}
            for staff in el.findall(f"{MEI}staff"):
                n = staff.get("n")
                changes = pending_clef.get(n, []) + [dict(c) for c in pending_all]
                start_clef = clef[n]
                events, layer_changes, memory = [], [], {}
                for layer in staff.findall(f"{MEI}layer"):
                    walk_layer(
                        layer,
                        Fraction(0),
                        Fraction(1),
                        int(layer.get("n")),
                        events,
                        layer_changes,
                        memory,
                        key,
                        bar,
                        tie_starts,
                    )
                layer_changes.sort(key=lambda c: c[0])
                for onset, c in layer_changes:
                    changes.append({"onset": str(onset), "kind": "clef", "value": clef_value(c)})
                    clef[n] = c
                row["staves"][n] = {
                    "clefs": [clef_name(start_clef)] + [clef_name(c) for _, c in layer_changes],
                    "key": key,
                    "changes": changes,
                    "events": events,
                    "second_voice": len(staff.findall(f"{MEI}layer")) > 1,
                }
            pending_all, pending_clef = [], {}
            measures.append(row)
    return measures


def walk_layer(node, t, ratio, voice, events, changes, memory, key, bar, tie_starts):
    for ch in node:
        tag = local(ch.tag)
        if tag == "clef":
            changes.append(
                (
                    t,
                    {
                        "shape": ch.get("shape"),
                        "line": ch.get("line"),
                        "dis": ch.get("dis"),
                        "place": ch.get("dis.place"),
                    },
                )
            )
        elif tag in ("note", "chord", "rest", "mRest"):
            dur = bar if tag == "mRest" else notated(ch, ratio)
            notes = [ch] if tag == "note" else list(ch.iter(f"{MEI}note"))
            events.append(
                {
                    "source": ch.get(XMLID),
                    "kind": "rest" if tag in ("rest", "mRest") else "note",
                    "onset": t,
                    "duration": dur,
                    "voice": voice,
                    "grace": ch.get("grace") is not None,
                    "visible": ch.get("visible") != "false",
                    "notes": [pitch(n, memory, key, tie_starts) for n in notes],
                    "articulations": [
                        ARTICULATIONS[a.get("artic")] for a in ch.iter(f"{MEI}artic")
                    ],
                }
            )
            if ch.get("grace") is None:
                t += dur
        elif tag == "space":
            t += notated(ch, ratio)
        elif tag == "beam":
            t = walk_layer(ch, t, ratio, voice, events, changes, memory, key, bar, tie_starts)
        else:
            raise ValueError(f"fixture builder: <{tag}> in a layer is not handled")
    return t


def pitch(note, memory, key, tie_starts) -> dict:
    step, octave = note.get("pname").upper(), int(note.get("oct"))
    accid = note.get("accid") or next((a.get("accid") for a in note.iter(f"{MEI}accid")), None)
    if accid is not None:
        memory[(step, octave)] = ALTERS[accid]
    alter = memory.get((step, octave))
    if alter is None:
        altered = SHARPS[:key] if key > 0 else FLATS[:-key]
        alter = 0 if step not in altered else 1 if key > 0 else -1
    return {
        "source": note.get(XMLID),
        "step": step,
        "alter": alter,
        "octave": octave,
        "tie": note.get(XMLID) in tie_starts or note.get("tie") in ("i", "m"),
    }


# ---- the builder ----------------------------------------------------------------------------
def build(out: Path) -> None:
    tk = render.make_toolkit(FONT, OPTIONS)
    render.load(tk, SCORE)
    assert tk.getPageCount() == 1, "the fixture is one page"
    mei_text = tk.getMEI()
    mei = etree.fromstring(mei_text.encode())
    by_id = {el.get(XMLID): el for el in mei.iter() if el.get(XMLID)}
    source_ids = {el.get(XMLID) for el in etree.parse(str(SCORE)).iter() if el.get(XMLID)}
    staff_n_of = staffpos.staff_ids_by_n(mei_text)
    symbolic = staffpos.symbolic_positions(mei_text)
    measure_els = list(mei.iter(f"{MEI}measure"))
    measure_index = {m.get(XMLID): i for i, m in enumerate(measure_els)}

    svg, zoom = render.render_page(tk, 1)
    page = svglabels.parse_page(svg, zoom)
    assert not page.unlabelled, page.unlabelled
    svg_root = page.tree.getroot()
    step = 255 / (GREY_LEVELS - 1)
    image = render.rasterise(page.svg(), zoom).convert("L")
    image = image.point(lambda v: round(round(v / step) * step))
    size = (page.width, page.height)
    page_id = f"{SCORE_ID}/0001"
    producer = {"kind": "generator", "name": "scorista.generator", "version": __version__}

    def head(fmt):
        return {
            "format": fmt,
            "version": formats.VERSION,
            "page": page_id,
            "kind": GT,
            "producer": producer,
            "edited_by": [],
        }

    # ---- layout: staves, barlines, groups, cells ----
    counter = Counter()

    def new_id(prefix):
        counter[prefix] += 1
        return f"{prefix}{counter[prefix]}"

    systems, staff_of = [], {}  # (system index, staff n) -> staff dict
    for s in range(len(page.systems)):
        pieces = {}
        for si in page.staves.values():
            if si.system == s and len(si.line_ys) == 5:
                pieces.setdefault(staff_n_of[si.id], []).append(si)
        staves = []
        for n, ps in sorted(pieces.items(), key=lambda kv: kv[1][0].line_ys[0]):
            ps.sort(key=lambda si: si.x0)
            samples = [(si.x0, si.line_ys) for si in ps] + [(ps[-1].x1, ps[-1].line_ys)]
            st = {
                "id": new_id("st"),
                "part": f"P{n}",
                "lines": [[[r2(x), r2(ys[k])] for x, ys in samples] for k in range(5)],
                "staff_space": 0.0,
                "by": "generator",
                "score": None,
            }
            st["staff_space"] = r2(geo.staff_space(st))
            staves.append(st)
            staff_of[(s, n)] = st
        systems.append(
            {
                "id": new_id("sy"),
                "staves": staves,
                "barlines": [],
                "groups": [],
                "by": "generator",
                "score": None,
            }
        )

    groups_mei = [g for g in mei.iter(f"{MEI}staffGrp") if g.get("symbol")]
    assert len(groups_mei) == 1, "the fixture builder handles one staff group symbol"
    bar_measure = {}  # barline id -> measure id
    for s, system in enumerate(systems):
        found = []
        for lab in page.labels:
            if lab.system != s or lab.cls not in LAYOUT_CLASSES:
                continue
            if lab.cls == "other:grpSym":
                top, bottom = lab.box[1], lab.box[3]
                spanned = [
                    st["id"]
                    for st in system["staves"]
                    if top <= st["lines"][0][0][1] and st["lines"][4][0][1] <= bottom
                ]
                system["groups"].append(
                    {
                        "id": new_id("g"),
                        "kind": GROUP_KINDS[groups_mei[0].get("symbol")],
                        "staves": spanned,
                        "box": [r2(v) for v in lab.box],
                        "by": "generator",
                        "score": None,
                    }
                )
                continue
            lines = [line_of(el, svg_root, zoom) for el in lab.elems]
            x0 = min(min(a[0], b[0]) - w / 2 for a, b, w in lines)
            x1 = max(max(a[0], b[0]) + w / 2 for a, b, w in lines)
            ink = []
            for y0, y1 in sorted((min(a[1], b[1]), max(a[1], b[1])) for a, b, _ in lines):
                if ink and y0 <= ink[-1][1]:
                    ink[-1][1] = max(ink[-1][1], y1)
                else:
                    ink.append([y0, y1])
            if lab.cls == "barline":
                kind = BARLINE_FORMS[by_id[lab.measure].get("right")]
            else:
                kind = "start"
            found.append((x0, x1, kind, ink, lab.measure))
        for x0, x1, kind, ink, measure in sorted(found):
            bid = new_id("b")
            system["barlines"].append(
                {
                    "id": bid,
                    "kind": kind,
                    "crossings": [
                        {"staff": st["id"], "x": r2((x0 + x1) / 2)} for st in system["staves"]
                    ],
                    "ink": [[r2(a), r2(b)] for a, b in ink],
                    "width": r2(x1 - x0),
                    "by": "generator",
                    "score": None,
                }
            )
            if kind != "start":
                bar_measure[bid] = measure

    cells, cell_of = [], {}  # (measure id, staff id) -> cell id
    for system in systems:
        start = system["barlines"][0]["id"] if system["barlines"][0]["kind"] == "start" else None
        rights = [b["id"] for b in system["barlines"] if b["kind"] != "start"]
        for st in system["staves"]:
            for left, right in zip([start] + rights[:-1], rights, strict=True):
                m = by_id[bar_measure[right]]
                cid = new_id("c")
                cells.append(
                    {
                        "id": cid,
                        "staff": st["id"],
                        "left": left,
                        "right": right,
                        "bar": {
                            "number": m.get("n"),
                            "index": measure_index[bar_measure[right]],
                            "count": 1,
                        },
                    }
                )
                cell_of[(bar_measure[right], st["id"])] = cid
    layout = {**head("scorista-layout"), "systems": systems, "cells": cells, "text_blocks": []}
    idx = geo.LayoutIndex(layout)

    def staff_by_n(system, n):
        return staff_of[(system, n)]["id"]

    # ---- text blocks ----
    blocks, strings = [], {}
    for lab in page.labels:
        role = TEXT_ROLES.get(lab.cls)
        if role is None:
            continue
        box = [r2(v) for v in lab.box]
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        if role == "title":
            assert len([e for e in lab.elems if local(e.tag) == "text"]) == 1, "one title line"
            owner = None
        elif role == "instrument_name":
            owner = min(
                (st for st in systems[lab.system]["staves"]),
                key=lambda st: abs((st["lines"][0][0][1] + st["lines"][4][0][1]) / 2 - cy),
            )["id"]
        elif role == "bar_number":
            owner = systems[lab.system]["id"]
        else:
            n = by_id[lab.id].get("staff").split()[0]
            owner = staff_by_n(lab.system, n)
            owner = idx.cell_at(owner, cx) or owner
        string = (
            by_id[lab.id].xpath("string()").strip()
            if lab.cls == "other:dynam"
            else text_string(lab)
        )
        blocks.append((box, role, owner, string))
    blocks.sort(key=lambda b: geo.text_order_key({"box": b[0]}))
    for box, role, owner, string in blocks:
        tid = new_id("t")
        layout["text_blocks"].append(
            {"id": tid, "box": box, "role": role, "owner": owner, "by": "generator", "score": None}
        )
        strings[tid] = (string, role)

    # ---- symbols: one mark per glyph, stroke or curve ----
    defs = {
        g.get("id"): g
        for g in svg_root.iter(f"{{{svglabels.SVG_NS}}}g")
        if g.getparent().tag == f"{{{svglabels.SVG_NS}}}defs"
    }
    glyph_cache: dict = {}
    fragments: dict = {}  # span source id -> labels in drawing order
    for lab in page.labels:
        if lab.cls in SPANS:
            fragments.setdefault(lab.id.split("-cont")[0], []).append(lab)
    marks = []  # (mark dict, label, extra); extra: beam stroke data
    for lab in page.labels:
        if lab.cls in LAYOUT_CLASSES or lab.cls in TEXT_ROLES or lab.cls == "keySig":
            continue  # a key signature is a group of accidental marks, not a mark itself
        src = lab.id.split("-cont")[0] if lab.cls in SPANS else None
        if src is not None:
            staff = staff_by_n(lab.system, by_id[src].get("staff").split()[0])
        else:
            staff = staff_by_n(lab.system, staff_n_of[lab.staff])
        shapes = []  # (class, geometry, glyph box, position, extra)
        if lab.cls in ("stem", "ledgerLine"):
            (el,) = lab.elems
            a, b, w = line_of(el, svg_root, zoom)
            cls, off = ("stem", (w / 2, 0)) if lab.cls == "stem" else ("ledger", (0, w / 2))
            shapes.append((cls, segments([(a, b)], off), None, None, None))
        elif lab.cls == "beam":
            for a, b, t in beam_strokes(lab, svg_root, zoom):
                shapes.append(("beam", segments([(a, b)], (0, t / 2)), None, None, (a, b, t)))
        elif lab.cls in ("slur", "tie"):  # drawn alike; slur or tie is the assembler's call
            pts, w = curve_of(lab, svg_root, zoom)
            geometry = {"kind": "curve", "points": [pt(q) for q in pts], "width": r2(w)}
            shapes.append(("curve", geometry, None, None, None))
        elif lab.cls == "other:hairpin":
            segs, w = hairpin_segments(lab, svg_root, zoom)
            cls = "hairpin." + {"cres": "cresc", "dim": "dim"}[by_id[src].get("form")]
            shapes.append((cls, segments(segs, (0, w / 2)), None, None, None))
        elif lab.cls == "dot":  # augmentation dots are drawn as ellipses, one per dot
            for el in lab.elems:
                m = element_matrix(el, svg_root, zoom)
                box = svglabels._map_box(m, svglabels._primitive_box(el))
                shapes.append(("dot", None, box, None, None))
        else:
            for el in lab.elems:
                if local(el.tag) != "use":
                    raise ValueError(f"fixture builder: {lab.cls} {lab.id} draws a {el.tag}")
                ref = (el.get(svglabels.XLINK) or el.get("href")).lstrip("#")
                cls = GLYPHS[ref.split("-")[0]]
                um = svgelements.Matrix(el.get("transform")) * element_matrix(el, svg_root, zoom)
                box = svglabels._map_box(um, svglabels._glyph_bbox(defs[ref], glyph_cache))
                origin = um.point_in_matrix_space((0, 0))
                position = None
                if geo_family(cls) in ("accidental", "clef"):  # the line or space it names
                    position = round(geo.raw_position(idx.staves[staff], origin.x, origin.y))
                shapes.append((cls, None, box, position, None))
        for cls, geometry, glyph_box, position, extra in shapes:
            box = [r2(v) for v in (geo.derived_box(geometry) if geometry else glyph_box)]
            mark = {
                "id": "",
                "cls": cls,
                "box": box,
                "geometry": geometry,
                "open": [],
                "staff": staff,
                "cell": None,
                "position": position,
                "by": "generator",
                "score": None,
            }
            mark["cell"] = idx.cell_at(staff, geo.anchor(mark)[0])
            if geo_family(cls) == "notehead":
                mark["position"] = geo.measured_position(idx.staves[staff], box)
            if src is not None:
                frags = fragments[src]
                k = frags.index(lab)
                last = len(frags) - 1
                mark["open"] = (["left"] if k > 0 else []) + (["right"] if k < last else [])
            marks.append((mark, lab, extra))
    marks.sort(key=lambda t: geo.mark_order_key(t[0]))
    rng = random.Random(page_id)  # fresh ids that carry nothing, not even the sort rank
    taken: set = set()
    for mark, _, _ in marks:
        while (mid := f"m{rng.getrandbits(32):08x}") in taken:
            pass
        taken.add(mid)
        mark["id"] = mid
    symbols = {
        **head("scorista-symbols"),
        "vocabulary": VOCABULARY,
        "marks": [m for m, _, _ in marks],
    }

    # ---- events and score model ----
    walked = walk_score(mei)
    page_measures = {lab.measure for lab in page.labels if lab.measure}
    ev_cells, sources, event_of, note_of = [], {}, {}, {}
    measure_rows = {row["id"]: row for row in walked}
    for c in cells:
        mid = next(m for (m, sid), cid in cell_of.items() if cid == c["id"])
        assert mid in page_measures
        n = idx.staves[c["staff"]]["part"][1:]
        evs = sorted(
            measure_rows[mid]["staves"][n]["events"],
            key=lambda e: (e["onset"], e["voice"], not e["grace"]),
        )
        cell_events = []
        for e in evs:
            eid = new_id("e")
            sources[eid] = e["source"]
            event_of[e["source"]] = eid
            notes = []
            for nt in sorted(e["notes"], key=lambda x: (x["octave"], "CDEFGAB".index(x["step"]))):
                nid = new_id("n")
                sources[nid] = nt["source"]
                note_of[nt["source"]] = nid
                notes.append({"id": nid, **{k: nt[k] for k in ("step", "alter", "octave", "tie")}})
            cell_events.append(
                {
                    "id": eid,
                    "kind": e["kind"],
                    "onset": str(e["onset"]),
                    "duration": str(e["duration"]),
                    "voice": e["voice"],
                    "grace": e["grace"],
                    "visible": e["visible"],
                    "notes": notes,
                    "articulations": e["articulations"],
                }
            )
        ev_cells.append({"cell": c["id"], "events": cell_events})
    events = {**head("scorista-events"), "cells": ev_cells}
    event_by_cell = {c["cell"]: c["events"] for c in ev_cells}

    parts = [
        {"id": f"P{sd.get('n')}", "name": staffpos_label(sd)}
        for sd in mei.iter(f"{MEI}staffDef")
        if sd.getparent().tag == f"{MEI}staffGrp" and sd.find(f"{MEI}label") is not None
    ]
    score_measures = []
    for i, row in enumerate(walked):
        for part in parts:
            n = part["id"][1:]
            cid = next(
                cid
                for (m, sid), cid in cell_of.items()
                if m == row["id"] and idx.staves[sid]["part"] == part["id"]
            )
            score_measures.append(
                {
                    "part": part["id"],
                    "bar": i,
                    "changes": row["staves"][n]["changes"],
                    "events": event_by_cell[cid],
                }
            )
    score = {
        "format": "scorista-score",
        "version": formats.VERSION,
        "score": SCORE_ID,
        "kind": GT,
        "producer": producer,
        "edited_by": [],
        "parts": parts,
        "bars": [{"index": i, "number": row["n"]} for i, row in enumerate(walked)],
        "measures": score_measures,
    }

    # ---- truth ----
    stem_x = {}  # MEI note or chord id -> stem x
    for mark, lab, _ in marks:
        if lab.cls == "stem":
            stem_x[owner_event(lab)] = mark["geometry"]["segments"][0][0][0]
    truth_marks = {}
    for mark, lab, extra in marks:
        row = {
            "source": None,
            "events": [],
            "fragment": None,
            "level": None,
            "position_from_pitch": None,
        }
        if lab.cls == "notehead":
            row["source"] = lab.note_id
            row["events"] = [note_of[lab.note_id]]
            sym = symbolic.get(lab.note_id, {}).get("position")
            row["position_from_pitch"] = None if sym is None else sym - 4
        elif lab.cls in SPANS:
            src = lab.id.split("-cont")[0]
            row["source"] = src
            row["fragment"] = fragments[src].index(lab)
            ends = [by_id[src].get(k, "").lstrip("#") for k in ("startid", "endid")]
            row["events"] = [note_of[e] for e in ends if e in note_of]
        elif lab.cls == "beam":
            row["source"] = lab.id
            a, b, w = extra
            members = [
                x
                for x in by_id[lab.id].iter(f"{MEI}note", f"{MEI}chord")
                if x.get(XMLID) in stem_x and a[0] - 1 <= stem_x[x.get(XMLID)] <= b[0] + 1
            ]
            row["events"] = [event_of[x.get(XMLID)] for x in members]
            (p0, p1, _) = max(beam_strokes(lab, svg_root, zoom), key=lambda s: s[1][0] - s[0][0])
            space = idx.staves[mark["staff"]]["staff_space"]
            xm = (a[0] + b[0]) / 2
            dy = abs((a[1] + b[1]) / 2 - geo.line_y([p0, p1], xm))
            row["level"] = 1 + round(dy / (0.75 * space))  # beam lines are 0.75 spaces apart
        elif lab.cls in ("stem", "flag", "rest", "other:artic", "dot", "accidental"):
            owner = owner_event(lab)
            row["source"] = lab.id if lab.id in source_ids else None
            row["events"] = [
                note_of[owner]
                if lab.cls in ("dot", "accidental") and owner in note_of
                else event_of[owner]
            ]
        else:
            row["source"] = lab.id if lab.id in source_ids else None
        truth_marks[mark["id"]] = row

    attributes = {}
    font = FONT
    for c in cells:
        mid = next(m for (m, sid), cid in cell_of.items() if cid == c["id"])
        st = measure_rows[mid]["staves"][idx.staves[c["staff"]]["part"][1:]]
        own = [m for m in symbols["marks"] if m["cell"] == c["id"]]
        heads = [m["position"] for m in own if geo_family(m["cls"]) == "notehead"]
        evs = event_by_cell[c["id"]]
        attributes[c["id"]] = {
            "classes": dict(sorted(Counter(m["cls"] for m in own).items())),
            "noteheads": len(heads),
            "position_min": min(heads, default=None),
            "position_max": max(heads, default=None),
            "ledger_lines_max": max([max(0, (abs(p) - 4) // 2) for p in heads], default=0),
            "chord": any(len(e["notes"]) > 1 for e in evs),
            "second_voice": st["second_voice"],
            "clefs": st["clefs"],
            "key": st["key"],
            "font": font,
        }
    hidden = [
        {"source": el.get(XMLID), "element": local(el.tag), "cell": None}
        for el in mei.iter()
        if el.get("visible") == "false"
    ]
    assert not hidden, "the fixture score hides nothing"
    truth = {
        **head("scorista-truth"),
        "marks": truth_marks,
        "sources": sources,
        "hidden": hidden,
        "cells": attributes,
    }

    text = {
        **head("scorista-text"),
        "blocks": [
            {"block": tid, "string": s, "role": role, "by": "generator", "score": None}
            for tid, (s, role) in strings.items()
        ],
    }

    # ---- example cuts: one of each kind around the first staff's second cell ----
    staff = systems[0]["staves"][0]
    row_cells = idx.staff_cells[staff["id"]]
    space = staff["staff_space"]
    scale = CUT_SPACE / space

    def cut(kind, cell_ids, x0, x1):
        top = geo.line_y(staff["lines"][0], (x0 + x1) / 2) - CUT_ROWS * space
        return {
            "id": new_id("x"),
            "kind": kind,
            "staff": staff["id"],
            "cells": cell_ids,
            "width": math.ceil((x1 - x0) * scale),
            "height": CUT_SPACE * (4 + 2 * CUT_ROWS),
            "to_page": [[1 / scale, 0.0, r2(x0)], [0.0, 1 / scale, r2(top)]],
            "image": None,
        }

    c1, c2 = row_cells[1], row_cells[2]
    (a0, a1), (_, b1) = idx.cell_x_range(c1), idx.cell_x_range(c2)
    s0, s1 = geo.staff_x_range(staff)
    cuts = {
        **head("scorista-cells"),
        "cuts": [
            cut("cell", [c1], a0, a1),
            cut("cell_margin", [c1], a0 - CUT_SIDE * space, a1 + CUT_SIDE * space),
            cut("window", [c1, c2], a0, b1),
            cut("strip", row_cells, s0, s1),
        ],
    }
    # cut images are not written: the cutter task writes them; "image" stays null

    # ---- page and provenance ----
    data = SCORE.read_bytes()
    page_file = {
        "format": "scorista-page",
        "version": formats.VERSION,
        "id": page_id,
        "width": size[0],
        "height": size[1],
        "source": "render",
        "score": {"id": SCORE_ID, "file": SCORE.name, "sha256": hashlib.sha256(data).hexdigest()},
        "page_number": 1,
        "split": None,
        "render": {
            "generator": {"name": "scorista.generator", "version": __version__},
            "renderer": {"name": "verovio", "version": tk.getVersion()},
            "rasteriser": {"name": "resvg_py", "version": importlib.metadata.version("resvg_py")},
            "music_font": FONT,
            "text_font": render.resvg_fonts().get("serif_family", "resvg default serif"),
            "options": {**render.VRV_OPTIONS, "font": FONT, **OPTIONS},
            "zoom": zoom,
            "grey_levels": GREY_LEVELS,
            "seed": SEED,
            "damage": None,
        },
    }

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".trio.", dir=out.parent))
    try:
        pdir = tmp / "pages" / "0001"
        pdir.mkdir(parents=True)
        image.save(pdir / formats.IMAGE_NAME, optimize=True)
        for obj in (page_file, layout, cuts, symbols, text, truth, events):
            formats.dump(obj, pdir / formats.FILE_NAMES[obj["format"]])
        formats.dump(score, tmp / "score.json")
        problems = formats.validate_score_set(tmp)
        if problems:
            raise SystemExit("fixture does not validate:\n" + "\n".join(problems))
        shutil.rmtree(out, ignore_errors=True)
        tmp.rename(out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def staffpos_label(sd) -> str:
    return " ".join("".join(sd.find(f"{MEI}label").itertext()).split())


def owner_event(lab) -> str:
    """MEI id of the note, chord or rest a mark's SVG group sits in (the innermost one,
    except that a stem or flag of a chord belongs to the chord)."""
    g = lab._g
    found = None
    for a in [g, *g.iterancestors()]:
        c = classes(a)[:1]
        if c and c[0] in ("note", "chord", "rest"):
            found = found or a.get("id")
            if c[0] == "chord" and lab.cls in ("stem", "flag", "other:artic"):
                return a.get("id")
            if c[0] != "note":
                return found
    return found


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    build(args.out)
    print(f"{args.out}: valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
