"""The page reader on a small synthetic page with stub models: staff lines, barlines, cells,
marks; and page images from uploads."""

from __future__ import annotations

import io
import itertools
import math

import numpy as np
import pytest
from PIL import Image

from scorista import formats
from scorista.formats import geometry as geo
from scorista.layout import predict as lp
from scorista.pipeline.read import read_page
from scorista.pipeline.source import page_images
from scorista.pipeline.staves import fit_staff, ink_mask

W, H, S = 1400, 640, 14.0  # page size, staff space
TOPS = (100.0, 260.0, 420.0)  # top line of each staff at x = 0 (before the bend)
X0, X1 = 100, 1300  # the staff lines' ends
BARS = (450, 800)  # inner barlines
FALSE_STEM = 600  # a full-height stem on staff 0 only, with a barline box on it
NOTES = [(0, 300, 2), (0, 650, -3), (1, 520, 0), (1, 900, 6), (2, 1000, -6)]  # staff, x, pos


def bend(x):
    return 2.5 * np.sin(np.pi * np.asarray(x, float) / W)


def line_y(staff: int, k: int, x):
    return TOPS[staff] + k * S + bend(x)


def synthetic_page(thick: int = 2, broken: bool = True) -> Image.Image:
    a = np.full((H, W), 255, np.uint8)
    xs = np.arange(X0, X1)
    for st in range(3):
        for k in range(5):
            ys = line_y(st, k, xs)
            for x, y in zip(xs, ys, strict=True):
                if broken and st == 1 and k == 2 and 700 <= x < 730:
                    continue
                a[round(y - thick / 2) : round(y - thick / 2) + thick, x] = 0
    for st in range(3):
        for x in BARS:
            a[round(line_y(st, 0, x)) : round(line_y(st, 4, x)) + 1, x - 1 : x + 1] = 0
        a[round(line_y(st, 0, X1)) : round(line_y(st, 4, X1)) + 1, X1 - 12 : X1 - 10] = 0
        a[round(line_y(st, 0, X1)) : round(line_y(st, 4, X1)) + 1, X1 - 6 : X1] = 0
    a[round(line_y(0, 0, X0)) : round(line_y(2, 4, X0)) + 1, X0 : X0 + 2] = 0  # start line
    a[
        round(line_y(0, 0, FALSE_STEM)) - 3 : round(line_y(0, 4, FALSE_STEM)) + 4,
        FALSE_STEM : FALSE_STEM + 2,
    ] = 0
    yy, xx = np.mgrid[0:H, 0:W]
    for st, x, p in NOTES:
        y = line_y(st, 2, x) - p * S / 2
        a[((xx - x) / (0.65 * S)) ** 2 + ((yy - y) / (0.5 * S)) ** 2 <= 1] = 0
    return Image.fromarray(a)


def note_box(st, x, p):
    y = float(line_y(st, 2, x)) - p * S / 2
    return [x - 0.65 * S, y - 0.5 * S, x + 0.65 * S, y + 0.5 * S]


class StubModels:
    """Layout boxes as a good layout model gives them, noteheads as the reader would."""

    names = {"layout": "stub-layout", "reader": "stub-reader"}
    shift: dict = {}  # staff -> dx of its inner barlines

    def __init__(self):
        self.read_calls = 0

    def detect_layout(self, gray, space=None):
        boxes = [{"cls": "system", "box": [X0, TOPS[0], X1, TOPS[2] + 4 * S], "score": 0.9}]
        for st in range(3):
            t, b = TOPS[st] + 1, TOPS[st] + 4 * S + 2  # off by a pixel or two
            boxes.append({"cls": "staff", "box": [X0 + 2, t, X1 - 1, b], "score": 0.95})
            edges = [X0, *(x + self.shift.get(st, 0) for x in BARS), X1 - 6]
            for x in edges[1:]:
                boxes.append({"cls": "barline", "box": [x - 7, t, x + 7, b], "score": 0.8})
            for a, z in zip(edges, edges[1:], strict=False):
                boxes.append({"cls": "bar", "box": [a, t, z, b], "score": 0.85})
        t0 = TOPS[0]
        boxes.append(
            {
                "cls": "barline",
                "box": [FALSE_STEM - 6, t0, FALSE_STEM + 8, t0 + 4 * S],
                "score": 0.6,
            }
        )
        boxes.append(
            {
                "cls": "bracket",
                "box": [X0 - 14, TOPS[0] - 5, X0 - 4, TOPS[2] + 4 * S + 5],
                "score": 0.9,
            }
        )
        boxes.append({"cls": "text_expression", "box": [500, 340, 520, 352], "score": 0.9})
        return boxes, S

    def read(self, gray, staves):
        self.read_calls += 1
        out = []
        for i, staff in enumerate(staves):
            for st, x, p in NOTES:
                if abs(float(staff.line_y(2, x)) - float(line_y(st, 2, x))) < 2:
                    out.append(
                        {
                            "cls": f"notehead.black_p{p:+03d}",
                            "box": note_box(st, x, p),
                            "score": 0.9,
                            "staff": i,
                            "position": p,
                        }
                    )
        return out


@pytest.mark.parametrize("thick", [2, 5])
def test_fit_staff_follows_bend_thick_and_broken_lines(thick):
    ink = ink_mask(np.asarray(synthetic_page(thick)))
    for st in range(3):
        box = (X0 + 3, TOPS[st] + 2, X1 - 2, TOPS[st] + 4 * S - 1)
        lines = fit_staff(ink, box, S)
        assert abs(lines[0][0][0] - X0) <= 2 and abs(lines[0][-1][0] - X1) <= 2
        for k in range(5):
            for x, y in lines[k]:
                # drawn on whole pixel rows, the line's centre is within half a pixel
                assert abs(y - float(line_y(st, k, x))) < 0.5, (st, k, x, y)


def test_read_page_gives_valid_stage_files(tmp_path):
    image = synthetic_page()
    models = StubModels()
    files = read_page(image, models, "synthetic/0001", 1)
    folder = tmp_path / "0001"
    folder.mkdir()
    image.save(folder / "page.png")
    for name, obj in files.items():
        formats.dump(obj, folder / name)
    assert formats.validate_page_set(folder) == []

    layout = files["layout.json"]
    assert len(layout["systems"]) == 1
    system = layout["systems"][0]
    assert len(system["staves"]) == 3
    kinds = [b["kind"] for b in system["barlines"]]
    assert kinds == ["start", "single", "single", "final"]
    for b, x in zip(system["barlines"][1:], [*BARS, X1 - 6], strict=True):
        assert all(abs(c["x"] - x) <= 6 for c in b["crossings"])
    assert not any(
        abs(c["x"] - FALSE_STEM) < 10 for b in system["barlines"] for c in b["crossings"]
    )  # one staff of three: voted out
    idx = formats.LayoutIndex(layout)
    for st in system["staves"]:
        assert len(idx.staff_cells[st["id"]]) == 3  # no tail after the final barline
    assert [g["kind"] for g in system["groups"]] == ["bracket"]
    (text,) = layout["text_blocks"]
    assert text["role"] == "dynamic" and text["owner"] in idx.cells

    marks = files["symbols.json"]["marks"]
    assert len(marks) == len(NOTES)
    staves = [st["id"] for st in system["staves"]]
    got = sorted((staves.index(m["staff"]), round(geo.anchor(m)[0]), m["position"]) for m in marks)
    assert got == sorted(NOTES)
    for m in marks:
        assert m["cls"] == "notehead.black" and m["by"] == "model" and m["cell"] is not None
    assert models.read_calls == 1


def test_page_images_from_png_tiff_and_pdf():
    import pymupdf

    im = Image.fromarray(np.tile(np.arange(256, dtype=np.uint8), (40, 3)))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    (page,) = page_images(buf.getvalue(), "image/png")
    assert page.size == im.size and page.mode == "L"

    # a scan PDF: one image over the whole page is taken at its own resolution
    doc = pymupdf.open()
    pdf_page = doc.new_page(width=384, height=20)  # the image at 144 dpi
    pdf_page.insert_image(pdf_page.rect, stream=buf.getvalue())
    vector = doc.new_page(width=72, height=36)
    vector.draw_line((0, 18), (72, 18))
    data = doc.tobytes()
    scan, drawn = page_images(data, "application/pdf")
    assert scan.size == im.size
    assert np.array_equal(np.asarray(scan), np.asarray(im))
    assert drawn.size == (300, 150)  # 72 x 36 pt at 300 dpi
    assert math.isclose(np.asarray(drawn).min(), 0, abs_tol=80)

    with pytest.raises(ValueError):
        page_images(b"not an image", "image/png")

    # a white image over the page with music drawn on top is rendered, not extracted
    white = io.BytesIO()
    Image.new("L", (768, 40), 255).save(white, "PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=384, height=20)
    page.insert_image(page.rect, stream=white.getvalue())
    page.draw_line((0, 10), (384, 10), width=2)
    (drawn,) = page_images(doc.tobytes(), "application/pdf")
    assert np.asarray(drawn).min() < 128


def test_a_bracket_left_of_the_staves_is_no_start_line():
    a = np.asarray(synthetic_page()).copy()
    a[:, X0 : X0 + 2] = 255  # no start line ...
    for st in range(3):
        for k in range(5):
            y = round(float(line_y(st, k, X0)) - 1)
            a[y : y + 2, X0 : X0 + 2] = 0
    a[95:485, 94:96] = 0  # ... but a bracket just left of the lines, beyond both outer lines
    layout = read_page(Image.fromarray(a), StubModels(), "synthetic/0001", 1)["layout.json"]
    kinds = [b["kind"] for b in layout["systems"][0]["barlines"]]
    assert kinds == ["single", "single", "final"]


def test_a_break_across_all_lines_does_not_end_the_staff():
    a = np.asarray(synthetic_page()).copy()
    a[245:345, 700:730] = 255  # staff 1 broken over its whole height for 30 px
    layout = read_page(Image.fromarray(a), StubModels(), "synthetic/0001", 1)["layout.json"]
    ends = [(st["lines"][0][0][0], st["lines"][0][-1][0]) for st in layout["systems"][0]["staves"]]
    assert all(abs(x0 - X0) <= 2 and abs(x1 - X1) <= 2 for x0, x1 in ends), ends
    assert len(layout["cells"]) == 9


def test_slanted_beam_and_open_curve_from_the_pixels():
    import random

    from scorista.formats import geometry as geo
    from scorista.pipeline.marks import geometry_from_box, marks_from_detections

    a = np.full((200, 400), 255, np.uint8)
    for x in range(100, 300):  # a beam falling to the right, 7 px thick
        y = round(60 + 0.2 * (x - 100))
        a[y - 3 : y + 4, x] = 0
    staff = {
        "id": "st1",
        "staff_space": 14.0,
        "lines": [[[0.0, 140.0 + 14 * k], [400.0, 140.0 + 14 * k]] for k in range(5)],
    }
    ink = ink_mask(a)
    geom, box = geometry_from_box("beam", [100, 57, 300, 104], staff, ink)
    (p, q), off = geom["segments"][0], geom["offset"]
    assert p[1] < q[1] and abs(p[1] - 60.5) < 1.5 and abs(q[1] - 100.5) < 1.5 and 2 < off[1] < 5
    rising, _ = geometry_from_box("beam", [100, 57, 300, 104], staff, ink[:, ::-1].copy())
    assert rising["segments"][0][0][1] > rising["segments"][0][1][1]

    # a tie leaving the system right of the last notehead is open on its right
    layout = {
        "systems": [{"id": "sy1", "staves": [staff], "barlines": [], "groups": []}],
        "cells": [
            {
                "id": "c1",
                "staff": "st1",
                "left": None,
                "right": None,
                "bar": {"number": None, "index": None, "count": 1},
            }
        ],
        "text_blocks": [],
    }
    dets = [
        {"cls": "notehead.black_p+00", "box": [100, 162, 116, 174], "score": 0.9, "staff": 0},
        {"cls": "curve", "box": [110, 176, 390, 186], "score": 0.9, "staff": 0},
    ]
    marks = marks_from_detections(dets, ["st1"], layout, None, set(), random.Random(0))
    curve = next(m for m in marks if m["cls"] == "curve")
    assert curve["open"] == ["right"] and geo.derived_box(curve["geometry"])


# ---------------------------------------------------------------- staves into systems


class SystemBoxes(StubModels):
    """The stub's boxes with other system boxes, (top staff, bottom staff) per box, and
    brackets (the same spans unless given) where they span more than one staff."""

    def __init__(self, spans, brackets=None):
        super().__init__()
        self.spans = spans
        self.brackets = spans if brackets is None else brackets

    def detect_layout(self, gray, space=None):
        boxes, s = super().detect_layout(gray, space)
        boxes = [b for b in boxes if b["cls"] not in ("system", "bracket")]
        for a, z in self.spans:
            box = [X0, TOPS[a], X1, TOPS[z] + 4 * S]
            boxes.append({"cls": "system", "box": box, "score": 0.9})
        for a, z in self.brackets:
            if z > a:
                box = [X0 - 14, TOPS[a] - 5, X0 - 4, TOPS[z] + 4 * S + 5]
                boxes.append({"cls": "bracket", "box": box, "score": 0.9})
        return boxes, s


MOVE = 120  # staff 2's inner barlines in `two_systems_page(aligned=False)`


def two_systems_page(aligned: bool) -> Image.Image:
    """The synthetic page as two systems: the start line joins staves 0 and 1 only, and
    staff 2's inner barlines stand elsewhere unless `aligned`."""
    a = np.asarray(synthetic_page()).copy()
    gap = slice(round(float(line_y(1, 4, X0))) + 2, round(float(line_y(2, 0, X0))) - 1)
    a[gap, X0 : X0 + 2] = 255
    if not aligned:
        for x in BARS:
            for k in range(5):  # the barline goes, the staff lines stay
                a[round(line_y(2, 0, x)) + 1 : round(line_y(2, 4, x)), x - 1 : x + 1] = 255
                y = round(float(line_y(2, k, x)) - 1)
                a[y : y + 2, x - 1 : x + 1] = 0
            x2 = x + MOVE
            a[round(line_y(2, 0, x2)) : round(line_y(2, 4, x2)) + 1, x2 - 1 : x2 + 1] = 0
    return Image.fromarray(a)


def systems_of(layout) -> list[int]:
    return [len(s["staves"]) for s in layout["systems"]]


def test_a_staff_outside_the_system_box_joined_by_the_start_line_stays_in_its_system():
    # the model's system box ends above the last staff (tall orchestral systems)
    files = read_page(synthetic_page(), SystemBoxes([(0, 1)]), "synthetic/0001", 1)
    layout = files["layout.json"]
    assert systems_of(layout) == [3]
    (system,) = layout["systems"]
    assert system["by"] == "rule" and system["flags"]
    idx = formats.LayoutIndex(layout)
    assert all(len(idx.staff_cells[st["id"]]) == 3 for st in system["staves"])


def test_two_systems_apart_and_one_box_over_both_is_split_with_a_flag():
    page = two_systems_page(aligned=False)
    models = SystemBoxes([(0, 1), (2, 2)])
    models.shift = {2: MOVE}
    layout = read_page(page, models, "synthetic/0001", 1)["layout.json"]
    assert systems_of(layout) == [2, 1]
    percent = round(100 * (FALSE_STEM + 1) / page.width)
    # the only doubt: the stub's barline box on a stem of staff 0, voted out on 1 of 2 staves
    assert [s.get("flags") for s in layout["systems"]] == [
        [f"Check for a missing barline {percent}% across the page. It was seen on 1 of 2 staves."],
        None,
    ]
    assert layout["systems"][1]["by"] == "model"

    models = SystemBoxes([(0, 2)], brackets=[(0, 1)])
    models.shift = {2: MOVE}
    layout = read_page(page, models, "synthetic/0001", 1)["layout.json"]
    assert systems_of(layout) == [2, 1]
    assert layout["systems"][0]["flags"]


def test_a_system_split_by_the_model_is_joined_by_its_start_line_with_a_flag():
    layout = read_page(synthetic_page(), SystemBoxes([(0, 0), (1, 2)]), "synthetic/0001", 1)[
        "layout.json"
    ]
    assert systems_of(layout) == [3]
    assert "A line or bracket joins" in layout["systems"][0]["flags"][0]


def test_staves_in_no_system_box_are_joined_by_aligned_barlines_and_flagged():
    page = two_systems_page(aligned=True)  # no start line between staves 1 and 2
    layout = read_page(page, SystemBoxes([]), "synthetic/0001", 1)["layout.json"]
    assert systems_of(layout) == [3]
    assert layout["systems"][0]["by"] == "rule" and layout["systems"][0]["flags"]


def test_a_flagged_system_gives_a_layout_flag():
    from scorista.assemble import assemble_page
    from scorista.checks import flags

    files = read_page(synthetic_page(), SystemBoxes([(0, 1)]), "synthetic/0001", 1)
    layout, symbols = files["layout.json"], files["symbols.json"]
    found = [
        f for f in flags(layout, symbols, assemble_page(layout, symbols)) if f["kind"] == "layout"
    ]
    first = formats.LayoutIndex(layout).staff_cells[layout["systems"][0]["staves"][0]["id"]][0]
    assert [f["cell"] for f in found] == [first]


class Dropped(StubModels):
    """The stub's boxes without the staff box of staff 1, and with a staff box on a single
    line (a one-line percussion staff) below the page's staves."""

    def detect_layout(self, gray, space=None):
        boxes, s = super().detect_layout(gray, space)
        y1 = TOPS[1] + 2 * S
        boxes = [b for b in boxes if not (b["cls"] == "staff" and b["box"][1] < y1 < b["box"][3])]
        boxes.append({"cls": "staff", "box": [X0, 560, X1, 616], "score": 0.9})
        return boxes, s


def test_a_staff_without_a_box_is_found_from_its_lines_and_an_unread_box_is_flagged():
    a = np.asarray(synthetic_page()).copy()
    a[588:590, X0:X1] = 0  # the one line of a percussion staff
    layout = read_page(Image.fromarray(a), Dropped(), "synthetic/0001", 1)["layout.json"]
    assert systems_of(layout) == [3]
    (system,) = layout["systems"]
    assert [st["by"] for st in system["staves"]] == ["model", "rule", "model"]
    assert any("identified from the staff lines" in f for f in system["flags"])
    assert any("no five-line staff" in f for f in system["flags"])
    idx = formats.LayoutIndex(layout)
    assert all(len(idx.staff_cells[st["id"]]) == 3 for st in system["staves"])


SMALL = 10.0  # staff space of the tall page below: the whole page runs at 1920 / 2600 * 10


class ScaleSensitive:
    """A layout model that finds staves (from the pixels) only when it sees at least 8.5 px
    per staff space, as the real one loses them below; the whole page also gets one system
    box."""

    names = {"layout": "stub-layout", "reader": "stub-reader"}

    def __init__(self, pieces: bool = False):
        self.calls = []
        self.pieces = pieces  # each staff as two overlapping boxes (a staff wider than trained)

    def detect_layout(self, gray, space=None):
        space = space or SMALL
        k = lp.scale_for(gray.width, gray.height, space)
        self.calls.append((gray.size, k * space))
        a = np.asarray(gray) < 128
        boxes = []
        if gray.size == (2600, 2600):
            boxes.append({"cls": "system", "box": [100, 100, 2500, 2400], "score": 0.9})
        if k * space < 8.5:
            return boxes, space
        rows = np.flatnonzero(a.mean(1) > 0.3)
        groups: list[list[int]] = []
        for r in rows:
            if groups and r - groups[-1][-1] <= 1.5 * space:
                groups[-1].append(r)
            else:
                groups.append([r])
        for g in groups:
            lines = 1 + sum(b - a > 1 for a, b in itertools.pairwise(g))  # runs of rows
            if lines == 5:
                cols = np.flatnonzero(a[g[0]])
                box = [float(cols[0]), float(g[0]), float(cols[-1] + 1), float(g[-1] + 1)]
                if self.pieces:
                    cut = box[0] + 0.6 * (box[2] - box[0])
                    back = box[2] - 0.6 * (box[2] - box[0])
                    boxes.append({"cls": "staff", "box": [*box[:2], cut, box[3]], "score": 0.9})
                    boxes.append({"cls": "staff", "box": [back, *box[1:]], "score": 0.8})
                else:
                    boxes.append({"cls": "staff", "box": box, "score": 0.9})
        return boxes, space

    def read(self, gray, staves):
        return []


@pytest.mark.parametrize("pieces", [False, True])
def test_a_tall_page_of_small_staves_is_read_in_tiles_at_nine_px(pieces):
    a = np.full((2600, 2600), 255, np.uint8)
    tops = [150 + 280 * i for i in range(8)]
    for t in tops:
        for k in range(5):
            y = round(t + k * SMALL)
            a[y : y + 2, 100:2500] = 0
    a[tops[0] : tops[-1] + 4 * round(SMALL) + 2, 100:102] = 0  # the start line
    models = ScaleSensitive(pieces)
    layout = read_page(Image.fromarray(a), models, "tall/0001", 1)["layout.json"]
    assert systems_of(layout) == [8]
    for st, t in zip(layout["systems"][0]["staves"], tops, strict=True):
        xs = [p[0] for p in st["lines"][0]]
        assert abs(st["lines"][0][0][1] - t - 0.5) < 1 and xs[0] <= 102 and xs[-1] >= 2498
    whole, *tiles = models.calls
    assert whole[1] < 8.5 and len(tiles) == 4  # two by two
    assert all(abs(px - 9) < 0.01 for _, px in tiles)


def test_a_staff_whose_lines_fade_before_the_end_keeps_the_systems_bars():
    a = np.asarray(synthetic_page()).copy()
    top1 = round(TOPS[1]) - 4
    a[top1 : top1 + round(4 * S) + 10, 1080 : X1 - 12] = 255  # staff 1's lines gone there
    layout = read_page(Image.fromarray(a), StubModels(), "synthetic/0001", 1)["layout.json"]
    (system,) = layout["systems"]
    idx = formats.LayoutIndex(layout)
    assert [len(idx.staff_cells[st["id"]]) for st in system["staves"]] == [3, 3, 3]
    assert all(geo.staff_x_range(st)[1] >= X1 - 2 for st in system["staves"])


def test_read_page_names_only_the_confident_margin_label(tmp_path):
    from scorista.pipeline.edit import reassemble, rescore

    class Named(StubModels):
        def detect_layout(self, gray, space=None):
            boxes, space = super().detect_layout(gray, space)
            for top in TOPS:
                boxes.append(
                    {"cls": "text_instrument", "box": [1, top + 8, X0 - 5, top + 25], "score": 0.99}
                )
            return boxes, space

    class Reader:
        def __init__(self):
            self.strings = iter([("Violino II", 0.97), ("Cl. in A", 0.89), ("Allegro", 0.9999)])

        def read(self, crop):
            assert crop.width > 0 and crop.height > 0
            return next(self.strings)

    from PIL import ImageDraw

    image = synthetic_page()
    for top, label in zip(TOPS, ("Violino II", "Cl. in A", "Allegro"), strict=True):
        ImageDraw.Draw(image).text((7, top + 8), label, fill=0)
    models = Named()
    models.label_reader = Reader()
    files = read_page(image, models, "synthetic/0001", 1)
    image.save(tmp_path / "page.png")
    for name, obj in files.items():
        formats.dump(obj, tmp_path / name)
    assert formats.validate_page_set(tmp_path) == []
    layout, symbols, text = (files[name + ".json"] for name in ("layout", "symbols", "text"))
    assert [b["string"] for b in text["blocks"]] == ["Violino II"]
    events, _ = reassemble(layout, symbols, None, set())
    _, xml = rescore([(layout, events, text, symbols)])
    from xml.etree import ElementTree as ET

    assert [p.text for p in ET.fromstring(xml).findall(".//part-name")] == [
        "Violino II",
        "Part 2",
        "Part 3",
    ]
