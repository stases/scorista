"""Staves into systems, staves found or lost, tiles and bars on synthetic pages: the cases of
the cross-review of the orchestral fix (each wrong without a flag before it)."""

from __future__ import annotations

from collections import Counter

import numpy as np
import pytest
from PIL import Image

from scorista.formats import LayoutIndex
from scorista.formats import geometry as geo
from scorista.pipeline import read as R
from scorista.pipeline.read import read_page

S = 9  # staff space
X, Z, W = 56, 780, 840  # the staves' left and right ends, the page width


def box(cls, coords, score=0.93):
    return {"cls": cls, "box": [float(v) for v in coords], "score": score}


class Page:
    """Systems of five-line staves 78 px apart, `gap` px more between systems, a line joining
    each system's staves at the left, barlines per staff at the same x in every system (or
    shifted per system: `shifted`), and boxes as a good layout model gives them: a system
    box per system, a staff box per staff, a barline box per barline. Also the stub models
    of `read_page` (whole page only; the reader finds nothing)."""

    names = {"layout": "stub", "reader": "stub"}

    def __init__(self, counts, shifted=False, gap=46):
        self.tops, self.ranges, self.boxes, self.bars = [], [], [], {}
        y = 50
        for n in counts:
            self.ranges.append((len(self.tops), len(self.tops) + n - 1))
            for _ in range(n):
                self.tops.append(y)
                y += 78
            y += gap
        self.ink = np.zeros((y + 28, W), bool)
        self.staff_boxes = []
        for k, (a, b) in enumerate(self.ranges):
            self.system(a, b)
            if a != b:
                self.line(X, self.tops[a], self.tops[b] + 4 * S)
            for i in range(a, b + 1):
                t = self.tops[i]
                self.staff_boxes.append(box("staff", [X, t, Z, t + 4 * S]))
                for j in range(5):
                    self.ink[t + j * S, X:Z] = True
                self.bars[i] = [260 + 60 * k * shifted, 530 + 50 * k * shifted, Z - 2]
                for x in self.bars[i]:
                    self.bar(i, x)
        self.boxes += self.staff_boxes

    def system(self, a, b):
        self.boxes.append(box("system", [X, self.tops[a], Z, self.tops[b] + 4 * S]))

    def spans(self, spans):
        self.boxes = [b for b in self.boxes if b["cls"] != "system"]
        for a, b in spans:
            self.system(a, b)

    def line(self, x, y1, y2):
        self.ink[y1 : y2 + 1, x] = True

    def bar(self, i, x):
        self.line(x, self.tops[i], self.tops[i] + 4 * S)
        self.boxes.append(box("barline", [x - 1, self.tops[i], x + 1, self.tops[i] + 4 * S]))

    def remove_bar(self, i, x):
        t = self.tops[i]
        self.ink[t : t + 4 * S + 1, x] = False
        self.ink[t : t + 4 * S + 1 : S, x] = True
        self.boxes = [
            b
            for b in self.boxes
            if not (b["cls"] == "barline" and b["box"][0] == x - 1 and b["box"][1] == t)
        ]

    def through(self, i, j):
        for x in self.bars[i]:
            self.line(x, self.tops[i], self.tops[j] + 4 * S)

    def dividers(self, i, j):
        """The two slanted strokes between systems, at both ends of the gap below staff i."""
        y = (self.tops[i] + 4 * S + self.tops[j]) // 2
        for x in (X - 12, Z - 12):
            xx = np.arange(23)
            for d in (-4, 4):
                for w in range(2):
                    self.ink[y + d - xx // 4 + w, x + xx] = True

    def image(self):
        return Image.fromarray(np.where(self.ink, np.uint8(0), np.uint8(255)))

    def detect_layout(self, image, space=None):
        return [dict(b) for b in self.boxes], S if space is None else space

    def read(self, gray, staves):
        return []

    def layout(self):
        return read_page(self.image(), self, "synthetic/0001", 1)["layout.json"]


def shape(layout):
    """Per system: staves, cells per staff, flags."""
    idx = LayoutIndex(layout)
    return [
        (
            len(s["staves"]),
            [len(idx.staff_cells.get(st["id"], [])) for st in s["staves"]],
            s.get("flags", []),
        )
        for s in layout["systems"]
    ]


def owner(shifted, gap=46):
    """The owner's page: two systems of 11 staves, barlines drawn through the woodwinds,
    horns and strings, and one system box of the model over both."""
    p = Page([11, 11], shifted=shifted, gap=gap)
    p.spans([(0, 21)])
    for a, b in p.ranges:
        for i, j in [(a, a + 3), (a + 4, a + 5), (a + 6, b)]:
            p.through(i, j)
    return p


def test_two_systems_with_aligned_bars_and_dividers_under_one_box_are_two():
    p = owner(shifted=False)
    p.dividers(10, 11)
    got = shape(p.layout())
    assert [n for n, _, _ in got] == [11, 11]
    assert all(any("divider" in f for f in flags) for _, _, flags in got)


def test_the_left_line_stopping_at_a_wide_gap_splits_two_systems():
    p = owner(shifted=False)  # no dividers; the boundary staves rest (no inner barlines)
    for i in (10, 11):
        for x in p.bars[i][:-1]:
            p.remove_bar(i, x)
    got = shape(p.layout())
    assert [n for n, _, _ in got] == [11, 11]
    assert all(any("left line stops" in f for f in flags) for _, _, flags in got)


def test_a_boundary_nothing_resolves_is_flagged():
    p = owner(shifted=False, gap=0)  # the gap between systems is as wide as inside them
    (one,) = shape(p.layout())
    assert one[0] == 22 and any("whether a new system begins" in f for f in one[2])


def test_left_line_field():
    p = Page([3, 1])
    p.line(X, p.tops[2] + 4 * S, p.tops[2] + 4 * S + 20)  # the line runs on below staff 2
    systems = p.layout()["systems"]
    assert [s["left_line"] for s in systems] == [
        {"staves": True, "above": False, "below": True},
        {"staves": False, "above": False, "below": False},
    ]


def test_staves_whose_lines_fade_keep_the_systems_grid():
    p = Page([4])
    for i in (2, 3):
        t = p.tops[i]
        p.ink[t : t + 4 * S + 1, 665:] = False
    ((n, cells, flags),) = shape(p.layout())
    assert cells == [3, 3, 3, 3] and flags == []


def test_a_barline_seen_only_on_the_playing_staff_is_flagged():
    p = Page([2])
    for x in p.bars[1][:-1]:
        p.remove_bar(1, x)
    ((n, cells, flags),) = shape(p.layout())
    assert cells == [1, 1]
    assert sum("seen on 1 of 2 staves" in f for f in flags) == 2


def test_a_short_stretch_before_a_mid_system_repeat_is_no_bar():
    p = Page([3])
    marks = []
    for i, t in enumerate(p.tops):
        p.line(534, t, t + 4 * S)  # a double bar at 534/538, a repeat at 570/574
        p.bar(i, 570)
        p.line(574, t, t + 4 * S)
        for k in (1, 2):
            y = round(t + (k + 0.5) * S)
            p.ink[y - 2 : y + 3, 579:584] = True

    layout = p.layout()
    # without the reader's signs the stretch stays a cell, with a flag
    assert any("before a repeat sign" in f for f in layout["systems"][0]["flags"])
    idx = LayoutIndex(layout)
    # the reader's key signature after the double bar, as a mark in each such cell
    for st in layout["systems"][0]["staves"]:
        cid = idx.cell_at(st["id"], 550)
        y = geo.line_y(st["lines"][2], 550)
        mark = {"id": f"m{len(marks)}", "cls": "accidental.sharp", "cell": cid, "geometry": None}
        marks.append({**mark, "staff": st["id"], "box": [548, y - 3, 552, y + 3]})
    before = [len(idx.staff_cells[st["id"]]) for st in layout["systems"][0]["staves"]]
    R.open_system_repeats(layout, marks)
    idx = LayoutIndex(layout)
    after = [len(idx.staff_cells[st["id"]]) for st in layout["systems"][0]["staves"]]
    assert before == [4, 4, 4] and after == [3, 3, 3]


def test_underlines_and_a_ruled_table_are_no_staff():
    for lines, table in ((3, False), (5, True)):
        p = Page([3])
        p.boxes.remove(p.staff_boxes[1])
        t = p.tops[1]
        p.ink[t : t + 4 * S + 1, :] = False
        for k in range(lines):
            p.ink[t + k * S, X + 5 : Z - 5] = True
        if table:
            for x in (X + 5, 220, 425, 665, Z - 6):
                p.line(x, t, t + (lines - 1) * S)
        p.ink[t - 30 : t + 4 * S + 30, X] = False  # no left line reaches it
        layout = p.layout()
        assert sum(n for n, _, _ in shape(layout)) == 2, (lines, table)
        # five lines without music are named on the page, three are nothing
        assert any("five lines" in f for f in layout.get("flags", [])) == (lines == 5)


def test_a_missing_staff_on_a_page_without_any_staff_box_is_found_and_flagged():
    p = Page([2])
    p.boxes = [b for b in p.boxes if b["cls"] != "staff"]
    got = shape(p.layout())
    assert sum(n for n, _, _ in got) == 2
    assert all(any("identified from the staff lines" in f for f in flags) for _, _, flags in got)


def test_a_one_line_staff_on_a_page_of_nothing_else_is_flagged_on_the_page():
    p = Page([1])
    p.ink[:] = False
    p.ink[p.tops[0] + 2 * S, X:Z] = True
    layout = p.layout()
    assert layout["systems"] == [] and any("no five-line staff" in f for f in layout["flags"])


# ---------------------------------------------------------------- tiles


class TileStub:
    """A layout model on a wide page: the whole-page pass gives `whole`; a tile gives the
    boxes of `world` it holds, in tile pixels, changed by `adjust(box, crop, x0, y0)` (None
    drops it)."""

    names = {"layout": "stub", "reader": "stub"}

    def __init__(self, size, world, whole, adjust=None):
        self.size, self.world, self.whole, self.adjust = size, world, whole, adjust
        self.origins = []

    def detect_layout(self, im, space=None):
        if im.size == self.size:
            return [dict(b) for b in self.whole], 9.0
        x, y = self.origins.pop(0)
        out = []
        for d in self.world:
            u, t, v, b = d["box"]
            k = [max(0, u - x), max(0, t - y), min(im.width, v - x), min(im.height, b - y)]
            if k[2] <= k[0] or k[3] <= k[1]:
                continue
            if self.adjust:
                k = self.adjust(d, k, x, y)
                if k is None:
                    continue
            out.append({**d, "box": k})
        return out, space

    def read(self, gray, staves):
        return []


def wide_page(rows=(110,), skip=()):
    """A page 3700 px wide at 9 px per staff space: one long staff per row (none at rows in
    `skip`, which keep a box), read in two tiles side by side."""
    a = np.full((320 if len(rows) == 1 else 450, 3700), 255, np.uint8)
    for i, y in enumerate(rows):
        if i not in skip:
            for k in range(5):
                a[y + 9 * k, 76:3624] = 0
    if len(rows) > 1:
        a[rows[0] : rows[-1] + 37, 76] = 0
    return a


def starts(n, size=1920, overlap=108):
    """Where the tiles of a side of n px start (as the reader cuts them at 9 px)."""
    if n <= size:
        return [0]
    count = -(-(n - overlap) // (size - overlap))
    return [round(i * (n - size) / (count - 1)) for i in range(count)]


def run_tiles(a, world, whole, adjust=None):
    m = TileStub((a.shape[1], a.shape[0]), world, whole, adjust)
    m.origins = [(x, y) for y in starts(a.shape[0]) for x in starts(a.shape[1])]
    return read_page(Image.fromarray(a), m, "wide/0001", 1)["layout.json"]


def ends(layout):
    return [geo.staff_x_range(st) for s in layout["systems"] for st in s["staves"]]


def test_a_staff_across_a_tile_seam_keeps_its_length():
    a = wide_page()
    staff = box("staff", [76, 110, 3624, 146])
    for shift in (0, 5, 8):

        def adjust(d, k, x, y, shift=shift):
            if x:
                k[1] += shift
                k[3] += shift
            return k

        layout = run_tiles(a, [staff], [box("system", staff["box"]), staff], adjust)
        assert [(round(x0), round(x1)) for x0, x1 in ends(layout)] == [(76, 3624)], shift


def test_a_staff_only_one_tile_saw_takes_its_ends_from_the_whole_page():
    a = wide_page()
    staff = box("staff", [76, 110, 3624, 146])
    layout = run_tiles(
        a, [staff], [box("system", staff["box"]), staff], lambda d, k, x, y: None if x else k
    )
    assert [(round(x0), round(x1)) for x0, x1 in ends(layout)] == [(76, 3624)]


def test_staves_the_tiles_miss_are_kept_from_the_whole_page():
    rows = (80, 185, 290)
    a = wide_page(rows)
    staves = [box("staff", [76, y, 3624, y + 36]) for y in rows]
    layout = run_tiles(a, [], [box("system", [76, 80, 3624, 326]), *staves])
    assert [len(s["staves"]) for s in layout["systems"]] == [3]


def test_text_across_a_seam_comes_once_from_the_whole_page():
    a = wide_page()
    staff = box("staff", [76, 110, 3624, 146])
    lyric = box("text_lyric", [1810, 150, 1870, 170])
    wide_text = box("text_other", [1720, 200, 1980, 220])

    def jitter(d, k, x, y):
        if x and d is lyric:
            k[1] += 8
            k[3] += 8
        return k

    layout = run_tiles(
        a, [staff, lyric, wide_text], [box("system", staff["box"]), staff, lyric, wide_text], jitter
    )
    assert Counter(t["role"] for t in layout["text_blocks"]) == {"lyric": 1, "other": 1}


def test_a_thin_staff_box_does_not_set_the_staff_space():
    class Thin(Page):
        calls = 0

        def detect_layout(self, image, space=None):
            Thin.calls += 1
            return [box("staff", [56, 122, 780, 124])], 9.0 if space is None else space

    a = np.full((360, 840), 255, np.uint8)
    a[122:124, 56:780] = 0
    layout = read_page(Image.fromarray(a), Thin.__new__(Thin), "thin/0001", 1)["layout.json"]
    assert Thin.calls == 1  # no second pass at a staff space of half a pixel
    assert any("no five-line staff" in f for f in layout["flags"])


def test_a_page_too_large_for_tiles_is_flagged():
    class Huge(Page):
        def detect_layout(self, image, space=None):
            return [], 2.0  # a page of tiny staves: 2 px per staff space, 1920 px tiles at 9

    a = np.full((4000, 4000), 255, np.uint8)
    layout = read_page(Image.fromarray(a), Huge.__new__(Huge), "huge/0001", 1)["layout.json"]
    assert any("Check for missing parts" in f for f in layout["flags"])


def test_page_flags_reach_the_checks():
    from scorista.assemble import assemble_page
    from scorista.checks import flags

    p = Page([1])
    p.ink[:] = False
    p.ink[p.tops[0] + 2 * S, X:Z] = True
    files = read_page(p.image(), p, "synthetic/0001", 1)
    layout, symbols = files["layout.json"], files["symbols.json"]
    found = [
        f for f in flags(layout, symbols, assemble_page(layout, symbols)) if f["kind"] == "layout"
    ]
    assert [f["cell"] for f in found] == [None] and "no five-line staff" in found[0]["text"]


def test_a_voice_not_joined_to_the_piano_stays_in_its_system():
    """A song: the left line joins the piano's two staves only, and the voice's gap (lyrics)
    is wider: the line does not stop and start again here, so the box's system stands."""
    p = Page([1, 2], gap=60)
    p.spans([(0, 2)])
    p.through(1, 2)
    got = shape(p.layout())
    assert [n for n, _, _ in got] == [3]


def test_lyrics_and_brace_outvote_a_divider_inside_the_vocal_system():
    p = Page([1, 2], gap=60)
    p.spans([(0, 2)])
    p.dividers(0, 1)
    p.boxes += [
        box("brace", [X - 8, p.tops[1], X, p.tops[2] + 4 * S]),
        box("text_lyric", [X + 50, p.tops[0] + 5 * S, X + 90, p.tops[0] + 6 * S]),
    ]
    assert [n for n, _, _ in shape(p.layout())] == [3]


def test_one_line_carries_a_flag_and_does_not_vote_on_its_neighbours_bars():
    for detected in (True, False):
        p = Page([5])
        t = p.tops[2]
        p.ink[t : t + 4 * S + 1, :] = False
        p.ink[t + 2 * S, X:Z] = True
        if not detected:
            p.boxes.remove(p.staff_boxes[2])
        layout = p.layout()
        [(n, bars, flags)] = shape(layout)
        assert n == 4 and bars == [3] * 4
        assert any("one-line staff at" in f for f in flags)


def test_cropped_system_and_partial_underline_are_not_one_line_staves():
    from scorista.pipeline.layout import single_lines

    ink = np.zeros((170, W), bool)
    for y in range(90, 127, 9):
        ink[y, X:Z] = True
    ink[45, X : X + round(0.82 * (Z - X))] = True
    # Only the outer line of the lower staff is inside the system search.
    # The unboxed underline above it ends before the last quarter.
    assert single_lines(ink, [box("system", [X, 22, Z, 74])], S) == []


def test_faint_one_line_in_a_failed_box_is_identified_from_its_full_width():
    p = Page([3])
    t = p.tops[1]
    p.ink[t : t + 4 * S + 1] = False
    xs = np.arange(X, Z)
    p.ink[t + 2 * S + (xs - X) // 20 % 3 - 1, xs] = True
    [(_, bars, flags)] = shape(p.layout())
    assert bars == [3, 3]
    assert any("one-line staff at" in f for f in flags)


def test_empty_fit_window_is_flagged_locally():
    p = Page([3])
    p.boxes.append(box("staff", [X, -90, Z, -12]))
    layout = p.layout()
    [(n, bars, flags)] = shape(layout)
    assert n == 3 and bars == [3] * 3
    assert any("no five-line staff" in f for f in flags)


def test_slanted_box_height_does_not_override_pixel_pitch():
    p = Page([1])
    tall = box("staff", [X, p.tops[0] - S, Z, p.tops[0] + 5 * S])

    class Detector:
        def detect_layout(self, gray, space=None):
            assert space is None
            return [tall], S

    from scorista.pipeline import straighten

    im = p.image().rotate(0.7, fillcolor=255)
    assert abs(straighten.angle(im) + 0.7) < 0.1
    assert R.detect_layout_boxes(im, Detector(), lambda *_: None)[1] == S


@pytest.mark.parametrize("degrees", [-2.0, 1.4])
def test_rotated_page_geometry_draws_on_the_input(tmp_path, degrees):
    import math

    from scorista import formats
    from scorista.pipeline import straighten

    p = Page([3])
    p.boxes.extend(
        [
            box("brace", [X - 9, p.tops[1], X, p.tops[2] + 4 * S]),
            box("text_lyric", [100, 98, 144, 110]),
        ]
    )
    y_note = p.tops[0] + 2 * S
    p.ink[y_note - 2 : y_note + 3, 318:327] = True
    upright = p.image()
    original = upright.rotate(-degrees, Image.Resampling.BICUBIC, fillcolor=255)
    assert abs(straighten.angle(original) - degrees) < 0.1
    assert straighten.angle(upright) == 0

    class Detector:
        names = p.names

        def detect_layout(self, gray, space=None):
            dx, dy = (gray.width - upright.width) / 2, (gray.height - upright.height) / 2
            return [
                {**d, "box": [z + v for z, v in zip(d["box"], (dx, dy, dx, dy), strict=True)]}
                for d in p.boxes
            ], S

        def read(self, gray, staves):
            assert gray.size == original.size
            x, y = mapped(322.5, y_note + 0.5)
            assert abs(float(staves[0].line_y(2, x)) - y) < 1
            return [
                {
                    "cls": "notehead.black_p+00",
                    "box": [x - 5, y - 3, x + 5, y + 3],
                    "score": 0.95,
                    "staff": 0,
                    "position": 0,
                }
            ]

    def mapped(x, y):
        a = math.radians(degrees)
        dx, dy = x - original.width / 2, y - original.height / 2
        return (
            original.width / 2 + math.cos(a) * dx - math.sin(a) * dy,
            original.height / 2 + math.sin(a) * dx + math.cos(a) * dy,
        )

    files = read_page(original, Detector(), "synthetic/0001", 1)
    sy = files["layout.json"]["systems"][0]
    for st, t in zip(sy["staves"], p.tops, strict=True):
        for i, line in enumerate(st["lines"]):
            for x in (100, 400, 700):
                sx, sy_ = mapped(x, t + i * S + 0.5)
                assert abs(geo.line_y(line, sx) - sy_) < 1
    for c, t in zip(sy["barlines"][1]["crossings"], p.tops, strict=True):
        assert abs(c["x"] - mapped(260.5, t + 2 * S + 0.5)[0]) < 1.5
    for obj, orig in zip(
        [sy["groups"][0], files["layout.json"]["text_blocks"][0]], p.boxes[-2:], strict=True
    ):
        x0, y0, x1, y1 = orig["box"]
        pts = np.array([mapped(x, y) for x in (x0, x1) for y in (y0, y1)])
        assert np.allclose(obj["box"], [*pts.min(0), *pts.max(0)], atol=1)
    [note] = files["symbols.json"]["marks"]
    assert np.allclose(geo.anchor(note), mapped(322.5, y_note + 0.5), atol=1)
    assert note["cell"] is not None
    original.save(tmp_path / "page.png")
    for name, obj in files.items():
        formats.dump(obj, tmp_path / name)
    assert formats.validate_page_set(tmp_path) == []


def test_empty_centroid_windows_keep_the_visible_staff_and_flag_the_short_fit():
    # The fitted tangent leaves the search window beyond the last visible ink.
    # This formerly raised min() on an empty array and lost the entire page.
    from scorista.pipeline import layout

    ink = np.zeros((240, 800), bool)
    for x in range(40, 360):
        t = round(80 + 0.0001 * (x - 90) ** 2)
        ink[t : t + 41 : 10, x] = True
    fit = layout.build_layout(
        ink, [box("staff", [40, 80, 745, 120])], "short", layout.producer("test"), 10
    )
    [system] = fit["systems"]
    [staff] = system["staves"]
    assert layout.x_range(staff) == (40, 360)
    assert any("fits less than two thirds" in f for f in fit["flags"])


@pytest.mark.parametrize("degrees", [-0.38, 0.38])
def test_original_frame_preserves_the_margin_at_an_end_bar(degrees):
    from scorista.pipeline import layout, straighten

    p = Page([1])
    grid = p.layout()
    [system] = grid["systems"]
    [staff] = system["staves"]
    [crossing] = system["barlines"][0]["crossings"]
    x0, _ = layout.x_range(staff)
    crossing["x"] = x0 - staff["staff_space"] + 0.01
    size = p.image().size
    x, y = staff["lines"][2][0]
    wanted = straighten.inverse_map(degrees, size, size)(x, y)
    straighten.restore(grid, degrees, size, size)
    assert np.allclose(staff["lines"][2][0], wanted, atol=0.01)
    assert crossing["x"] >= layout.x_range(staff)[0] - staff["staff_space"]
