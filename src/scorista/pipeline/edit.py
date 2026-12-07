"""Partial re-runs after an edit: only what depends on the change runs again.

- `apply_layout_edit`: a layout as the editor sends it becomes a valid layout. A staff whose
  lines changed (or a new staff) gets its lines fitted again on the ink between the ends the
  user gave; barline ink is measured again where its staff or its position changed; cells are
  derived again from the staves and barlines (ids kept where a cell keeps its staff and
  borders); a text block whose owner no longer fits gets one by the rule. Every object that
  differs from the previous layout is marked as the person's (`by` "person", no score).
- `reread_staff`: the model's marks of the given staves are replaced by a new reading; every
  mark the person added or changed (`by` "person") stays, and a new mark that repeats one of
  them is dropped.
- `reassemble`: events and flags of the page from the assembly task's code; the events of
  cells the person edited and whose marks and borders did not change are kept.
- `rescore`: score.json and MusicXML of the document from the score task's code.
"""

from __future__ import annotations

import copy
import random

import numpy as np
from PIL import Image

from scorista.formats import geometry as geo
from scorista.formats.schema import family
from scorista.formats.validate import sort_marks

from . import downstream
from .layout import (
    _joined,
    all_ids,
    assign_text_owners,
    bottom,
    derive_cells,
    iou,
    r2,
    tail_staves,
    top,
)
from .marks import relink
from .read import read_staves
from .staves import StaffFitError, fit_staff, staff_space_of

PERSON = {"kind": "person", "name": "editor"}
DUPLICATE_IOU = 0.5  # a new model mark this close to a person's mark of its family repeats it


def _by_id(objs) -> dict:
    return {o["id"]: o for o in objs}


def _person(obj: dict) -> None:
    obj["by"] = "person"
    obj["score"] = None


def add_editor(file: dict, editor: dict = PERSON) -> None:
    if not any(
        e["kind"] == editor["kind"] and e["name"] == editor["name"] for e in file["edited_by"]
    ):
        file["edited_by"].append(dict(editor))


def barline_ink(ink: np.ndarray, staves: dict, crossings: list[dict]) -> list[list[float]]:
    """Ink intervals of a printed barline from its crossings: each crossed staff from its top
    to its bottom line, joined with the next where the page shows the line drawn through."""
    spans: list[list[float]] = []
    prev = None
    for c in crossings:
        st = staves[c["staff"]]
        t, b = top(st, c["x"]), bottom(st, c["x"])
        if prev is not None and _joined(ink, prev, st, [round(c["x"])]):
            spans[-1][1] = b
        else:
            spans.append([t, b])
        prev = st
    return [[r2(a), r2(b)] for a, b in spans]


def _owner_fits(t: dict, idx: geo.LayoutIndex) -> bool:
    own, role = t["owner"], t["role"]
    x = (t["box"][0] + t["box"][2]) / 2
    if role in ("title", "composer"):
        return own is None
    if role == "instrument_name":
        return own in idx.staves
    if role == "bar_number":
        return own in idx.systems
    if role == "other":
        return own is None or own in idx.systems or own in idx.staves or own in idx.cells
    if own in idx.cells:
        return idx.cell_at(idx.cells[own]["staff"], x) == own
    return own in idx.staves and idx.cell_at(own, x) is None


def apply_layout_edit(old: dict, new: dict, ink: np.ndarray) -> tuple[dict, set[str]]:
    """(the layout to store, ids of staves whose geometry changed or that are new)."""
    layout = copy.deepcopy(new)
    old_staves = {st["id"]: st for s in old["systems"] for st in s["staves"]}
    old_systems = _by_id(old["systems"])
    old_barlines = {b["id"]: b for s in old["systems"] for b in s["barlines"]}
    old_groups = {g["id"]: g for s in old["systems"] for g in s["groups"]}
    changed: set[str] = set()
    for s in layout["systems"]:
        for st in s["staves"]:
            prev = old_staves.get(st["id"])
            if prev is not None and prev["lines"] == st["lines"]:
                st["staff_space"] = prev["staff_space"]
                if st != prev:
                    _person(st)
                continue
            changed.add(st["id"])
            xs = [p[0] for p in st["lines"][0]]
            box = (
                xs[0],
                min(p[1] for p in st["lines"][0]),
                xs[-1],
                max(p[1] for p in st["lines"][4]),
            )
            space = max(1.0, (box[3] - box[1]) / 4)
            try:
                st["lines"] = fit_staff(ink, box, space, x_range=(xs[0], xs[-1]))
            except StaffFitError:
                pass  # no lines found there: the person's lines stand
            st["staff_space"] = r2(staff_space_of(st["lines"]))
            _person(st)
    staves = {st["id"]: st for s in layout["systems"] for st in s["staves"]}
    for s in layout["systems"]:
        for b in s["barlines"]:
            prev = old_barlines.get(b["id"])
            moved = prev is None or prev["crossings"] != b["crossings"]
            if b["ink"] and (moved or any(c["staff"] in changed for c in b["crossings"])):
                b["ink"] = barline_ink(ink, staves, b["crossings"])
            if prev is None or b != prev:
                _person(b)
        for g in s["groups"]:
            if old_groups.get(g["id"]) != g:
                _person(g)
        prev = old_systems.get(s["id"])
        if prev is None or _own_fields(s) != _own_fields(prev):
            _person(s)
    layout["cells"] = derive_cells(
        layout, tail_staves(new) & set(staves), new["cells"], before=old["cells"]
    )
    idx = geo.LayoutIndex(layout)
    ruled = copy.deepcopy(layout)
    assign_text_owners(ruled)
    old_text = _by_id(old["text_blocks"])
    for t, r in zip(layout["text_blocks"], ruled["text_blocks"], strict=True):
        if not _owner_fits(t, idx):
            t["owner"] = r["owner"]
        if old_text.get(t["id"]) != t:
            _person(t)
    layout["text_blocks"].sort(key=geo.text_order_key)
    if _differs(old, layout):
        add_editor(layout)
    return layout, changed


def _own_fields(system: dict) -> dict:
    return {k: v for k, v in system.items() if k not in ("staves", "barlines", "groups")}


def _differs(old: dict, new: dict) -> bool:
    strip = ("edited_by",)
    return {k: v for k, v in old.items() if k not in strip} != {
        k: v for k, v in new.items() if k not in strip
    }


def apply_symbols_edit(
    old: dict, new: dict, layout: dict, ink: np.ndarray, rng: random.Random
) -> dict:
    """symbols.json to store from the marks the editor sends: changed and added marks are the
    person's; an added mark without an id gets one; geometry of a stroke or curve without
    one, box, position of a positioned mark without one, and every cell are derived."""
    from .marks import fresh_id, make_mark

    symbols = copy.deepcopy(new)
    before = _by_id(old["marks"])
    idx = geo.LayoutIndex(layout)
    used = all_ids(layout) | {m["id"] for m in symbols["marks"] if m.get("id")}
    marks = []
    for m in symbols["marks"]:
        if before.get(m.get("id")) == m:
            marks.append(m)
            continue
        if m["staff"] not in idx.staves:
            raise ValueError(f"mark {m.get('id')}: staff {m['staff']!r} is not in the layout")
        mark = make_mark(
            m["cls"],
            m["box"],
            idx.staves[m["staff"]],
            idx,
            position=m["position"],
            by="person",
            ink=ink,
            geometry=m["geometry"],
            mark_id=m.get("id") or fresh_id(used, rng),
        )
        mark["open"] = m.get("open", [])
        if family(m["cls"]) not in ("notehead",) and m["position"] is not None:
            mark["position"] = m["position"]
        marks.append(mark)
    symbols["marks"] = relink(layout, marks)
    if _differs(old, symbols):
        add_editor(symbols)
    return sort_marks(symbols)


def reread_staff(
    image: Image.Image,
    ink: np.ndarray,
    layout: dict,
    symbols: dict,
    staff_ids,
    models,
    rng: random.Random,
    suppressed: list[dict] = (),
) -> dict:
    """symbols.json with the model's marks of `staff_ids` read again. A new mark that repeats
    a mark of the person, or a model mark the person deleted or moved (`suppressed`), is
    left out."""
    staff_ids = set(staff_ids)
    keep = [m for m in symbols["marks"] if m["by"] == "person" or m["staff"] not in staff_ids]
    used = all_ids(layout) | {m["id"] for m in symbols["marks"]}
    new = read_staves(image.convert("L"), ink, layout, staff_ids, models, used, rng)
    blocked = [m for m in keep if m["by"] == "person"] + [
        {**s, "same_staff": True} for s in suppressed
    ]
    new = [
        n
        for n in new
        if not any(
            family(n["cls"]) == family(p["cls"])
            and iou(n["box"], p["box"]) >= DUPLICATE_IOU
            and (not p.get("same_staff") or p["staff"] == n["staff"])
            for p in blocked
        )
    ]
    return sort_marks({**symbols, "marks": relink(layout, keep + new)})


def cells_changed(old_layout: dict, layout: dict, old_symbols: dict, symbols: dict) -> set[str]:
    """Cells of `layout` that are new, whose borders moved, or whose marks changed."""

    def borders(lay):
        idx = geo.LayoutIndex(lay)
        return {c: idx.cell_x_range(c) for c in idx.cells}

    def marks(sym):
        out: dict = {}
        for m in sym["marks"]:
            if m["cell"] is not None:
                out.setdefault(m["cell"], []).append(m)
        return out

    b0, b1 = borders(old_layout), borders(layout)
    m0, m1 = marks(old_symbols), marks(symbols)
    return {c for c in b1 if b0.get(c) != b1[c] or m0.get(c) != m1.get(c)}


def reassemble(
    layout: dict, symbols: dict, previous: dict | None, keep: set[str]
) -> tuple[dict, list]:
    """(events.json, flags) of a page; cells in `keep` keep their previous events.
    Raises downstream.NotAvailable while the assembly task's code is missing."""
    events = downstream.assemble_page(layout, symbols)
    if previous is not None and keep:
        prev = {c["cell"]: c for c in previous["cells"]}
        new = {c["cell"]: c for c in events["cells"]}
        cells = []
        for cid in (c["id"] for c in layout["cells"]):
            src = prev if cid in keep else new  # a cell the person emptied stays empty
            if cid in src:
                cells.append(src[cid])
        events = {**events, "cells": cells}
    return events, downstream.flags(layout, symbols, events)


def removed_model_marks(old: dict, new: dict) -> list[dict]:
    """Model marks the person deleted, or moved to another box or staff: {staff, cls, box}
    of the model's version, so that a re-read does not bring them back."""
    after = {m["id"]: m for m in new["marks"]}
    out = []
    for m in old["marks"]:
        if m["by"] != "model":
            continue
        n = after.get(m["id"])
        if n is None or n["box"] != m["box"] or n["staff"] != m["staff"]:
            out.append({"staff": m["staff"], "cls": m["cls"], "box": m["box"]})
    return out


def drop_lost_cells(events: dict, layout: dict) -> dict:
    """events.json without the cells the layout no longer has, in the layout's cell order."""
    order = [c["id"] for c in layout["cells"]]
    kept = sorted(
        (c for c in events["cells"] if c["cell"] in order), key=lambda c: order.index(c["cell"])
    )
    return {**events, "cells": kept}


def stitch_pages(pages: list[tuple], overrides=None):
    """Stitch once. Keep the original one-argument call for the automatic chain."""
    return (
        downstream.build_score(pages, overrides=overrides)
        if overrides
        else downstream.build_score(pages)
    )


def rescore(pages: list[tuple], overrides=None) -> tuple[dict, str]:
    """(score.json, MusicXML) of a document from its pages' (layout, events, text, symbols)."""
    score = stitch_pages(pages, overrides)
    return score, downstream.musicxml(score)
