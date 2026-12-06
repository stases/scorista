"""Cells of a staff with a repeat sign that opens a bar after the clef and key (docs/formats.md,
Cell): kept through unrelated edits, given up when the sign's kind changes, and applied to a
page that is read fresh. The same case as the editor's test (app/tests/edit.test.ts)."""

from __future__ import annotations

import copy
import json

import numpy as np
from PIL import Image

from scorista import formats
from scorista.formats import geometry as geo
from scorista.pipeline.edit import apply_layout_edit
from scorista.pipeline.layout import derive_cells, tail_staves
from scorista.pipeline.marks import relink
from scorista.pipeline.read import open_system_repeats
from scorista.pipeline.staves import ink_mask
from scorista.service.fake import FIXTURE

PAGE = FIXTURE / "pages" / "0001"


def with_opening_repeat() -> tuple[dict, dict]:
    layout = formats.load(PAGE / "layout.json")
    symbols = formats.load(PAGE / "symbols.json")
    sy = layout["systems"][0]
    b = copy.deepcopy(sy["barlines"][1])
    b["id"], b["kind"] = "opening", "repeat_start"
    for c in b["crossings"]:
        c["x"] = 500
    sy["barlines"].insert(1, b)
    for c in layout["cells"]:
        if c["left"] == "b1":
            c["left"] = "opening"
    symbols["marks"] = relink(layout, symbols["marks"])
    return layout, symbols


def borders(layout) -> list:
    return [(c["id"], c["left"], c["right"]) for c in layout["cells"]]


def ink():
    return ink_mask(np.asarray(Image.open(PAGE / "page.png").convert("L")))


def test_the_layout_with_an_opening_repeat_is_valid(tmp_path):
    layout, symbols = with_opening_repeat()
    for f in ("page.json", "page.png"):
        (tmp_path / f).write_bytes((PAGE / f).read_bytes())
    formats.dump(layout, tmp_path / "layout.json")
    formats.dump(symbols, tmp_path / "symbols.json")
    assert formats.validate_page_set(tmp_path) == []


def test_an_unrelated_barline_edit_keeps_the_opening_repeat():
    layout, _ = with_opening_repeat()
    edited = copy.deepcopy(layout)
    b7 = next(b for s in edited["systems"] for b in s["barlines"] if b["id"] == "b7")
    b7["kind"] = "double"
    new, _ = apply_layout_edit(layout, edited, ink())
    assert borders(new) == borders(layout)
    assert len(new["cells"]) == 18


def test_an_added_barline_splits_the_bar_after_the_opening_repeat():
    layout, _ = with_opening_repeat()
    edited = copy.deepcopy(layout)
    sy = edited["systems"][0]
    added = copy.deepcopy(sy["barlines"][2])
    added["id"] = "added"
    for c in added["crossings"]:
        c["x"] = 900
    sy["barlines"].insert(2, added)
    new, _ = apply_layout_edit(layout, edited, ink())
    st1 = [c["left"] for c in new["cells"] if c["staff"] == "st1"]
    assert st1 == ["opening", "added", "b2", "b3"]


def test_a_repeat_changed_to_another_kind_is_an_ordinary_border():
    layout, _ = with_opening_repeat()
    edited = copy.deepcopy(layout)
    edited["systems"][0]["barlines"][1]["kind"] = "single"
    new, _ = apply_layout_edit(layout, edited, ink())
    st1 = [(c["left"], c["right"]) for c in new["cells"] if c["staff"] == "st1"]
    assert st1[0] == ("b1", "opening") and len(new["cells"]) == 21


def test_a_page_read_fresh_opens_the_repeat_after_clef_and_key():
    layout, symbols = with_opening_repeat()
    # as the reader leaves it: the repeat sign an ordinary border of fresh cells
    layout["cells"] = derive_cells(layout, tail_staves(layout))
    assert len(layout["cells"]) == 21
    marks = open_system_repeats(layout, relink(layout, symbols["marks"]))
    assert len(layout["cells"]) == 18
    for st in ("st1", "st2", "st3"):
        assert next(c for c in layout["cells"] if c["staff"] == st)["left"] == "opening"
    idx = geo.LayoutIndex(layout)
    clef = next(m for m in marks if m["cls"] == "clef.g" and m["staff"] == "st1")
    assert clef["cell"] is None and idx.cell_at("st1", 600) is not None
    json.dumps(marks)


def test_bar_boxes_open_the_sign_gap_and_a_read_pickup_restores_it():
    from scorista.pipeline.layout import opening_from_boxes

    layout, symbols = with_opening_repeat()
    layout["cells"] = derive_cells(layout, tail_staves(layout))
    idx = geo.LayoutIndex(layout)
    bars = []
    for st in layout["systems"][0]["staves"]:
        y = geo.line_y(st["lines"][2], 500)
        bars.append({"cls": "bar", "score": 0.99, "box": [500, y - 10, 760, y + 10]})
    borders = opening_from_boxes(layout, bars, ink())
    assert borders == {"opening"}
    dropped = {c["id"] for c in layout["cells"] if c["right"] in borders}
    assert len(dropped) == 3
    layout["cells"] = [c for c in layout["cells"] if c["id"] not in dropped]
    x = sum(idx.cell_x_range(next(iter(dropped)))) / 2
    mark = next(m.copy() for m in symbols["marks"] if m["cls"].startswith("notehead"))
    mark.update(box=[x - 2, 100, x + 2, 105], staff="st1", cell=None)
    marks = open_system_repeats(layout, [mark])
    assert len(layout["cells"]) == 21 and marks[0]["cell"] is not None
