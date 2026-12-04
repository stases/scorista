"""Training boxes from a page layout, and the count scores, on the layout fixtures."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from scorista.generator import layout, pagesettings, svglabels
from scorista.layout.counts import count_scores, page_counts
from scorista.layout.labels import (
    BARLINE_WIDTH,
    CLASS_ID,
    CLASSES,
    barline_boxes,
    join_on_line,
    page_boxes,
    short_staves,
)

DATA = Path(__file__).parents[1] / "data"
BASE = {**pagesettings.DEFAULT, "breaks": "line"}


def render_layout(name, **changes):
    r = pagesettings.render_page(DATA / name, {**BASE, **changes}, 1)
    page = svglabels.parse_page(r.svg, r.zoom)
    return layout.page_layout(page, r.tk.getMEI(), r.settings)


@pytest.fixture(scope="module")
def quartet():
    lay = render_layout("layout_quartet.mei", barlines="group")
    return lay, page_boxes(lay)


def of(boxes, name):
    return [b for c, b in boxes if c == CLASS_ID[name]]


def test_structure_classes(quartet):
    lay, boxes = quartet
    assert len(of(boxes, "system")) == len(lay.systems) == 2
    assert len(of(boxes, "staff")) == 8
    assert len(of(boxes, "bar")) == 4 * len(lay.bars)
    assert len(of(boxes, "bracket")) == 2 and of(boxes, "brace") == []
    for s, box in zip(lay.systems, of(boxes, "system"), strict=True):
        assert box[1] == s.staves[0].line_ys[0] and box[3] == s.staves[-1].line_ys[-1]
    for staff, box in zip(
        [st for s in lay.systems for st in s.staves], of(boxes, "staff"), strict=True
    ):
        assert box == (staff.x0, staff.line_ys[0], staff.x1, staff.line_ys[-1])


def test_bars_tile_staves_from_barline_to_barline(quartet):
    lay, boxes = quartet
    bars = of(boxes, "bar")
    xs = {b.id: b.x for b in lay.barlines}
    for row in range(4):  # the four staff rows of system 1
        own = sorted(
            (b for b in bars if b[1] == lay.systems[0].staves[row].line_ys[0]), key=lambda b: b[0]
        )
        assert own[0][0] == lay.systems[0].start_x
        for a, b in zip(own, own[1:], strict=False):
            assert a[2] == b[0] and a[2] in xs.values()
    # a courtesy signature after the last barline is outside the last bar
    (trail,) = lay.trailing
    last = max((b for b in bars if b[1] < lay.systems[1].staves[0].line_ys[0]), key=lambda b: b[2])
    assert last[2] == trail.x0 < trail.x1


def test_barline_boxes(quartet):
    lay, boxes = quartet
    found = of(boxes, "barline")
    assert len(found) == len(lay.barlines)  # through the group: one stroke, one box each
    for b, box in zip(lay.barlines, found, strict=True):
        assert box[2] - box[0] >= BARLINE_WIDTH * lay.staff_space - 1e-6
        assert box[0] <= b.box[0] and box[2] >= b.box[2]
        assert (box[0] + box[2]) / 2 == pytest.approx(b.x, abs=(b.box[2] - b.box[0]) / 2 + 1e-6)
        system = next(s for s in lay.systems if s.index == b.system)
        assert (
            box[1] <= system.staves[0].line_ys[0] + 1
            and box[3] >= system.staves[-1].line_ys[-1] - 1
        )
    staff_lay = render_layout("layout_quartet.mei", barlines="staff")
    per_staff = of(page_boxes(staff_lay), "barline")
    assert len(per_staff) == sum(len(b.spans) for b in staff_lay.barlines) > len(staff_lay.barlines)


def test_text_classes(quartet):
    _, boxes = quartet
    names = sorted(CLASSES[c] for c, _ in boxes if CLASSES[c].startswith("text_"))
    assert names.count("text_title") == 1 and names.count("text_composer") == 2
    assert names.count("text_instrument") == 8 and names.count("text_expression") == 4
    assert names.count("text_tempo") == 1
    assert names.count("text_bar_number") == 1
    song = page_boxes(render_layout("layout_song.musicxml"))
    assert sum(c == CLASS_ID["text_lyric"] for c, _ in song) == 4
    assert sum(c == CLASS_ID["brace"] for c, _ in song) == 1


def test_counts_of_true_boxes(quartet):
    lay, boxes = quartet
    structure = page_counts(boxes)
    assert structure == [[sum(b.system == s.index for b in lay.bars)] * 4 for s in lay.systems]
    assert count_scores([structure], [structure]) == {
        "systems_exact": 1.0,
        "staves_exact": 1.0,
        "bars_exact": 1.0,
    }


def box(c, x0, y0, x1, y1):
    return (CLASS_ID[c], (x0, y0, x1, y1))


def test_page_counts_merges_duplicates():
    boxes = [
        box("system", 0, 0, 100, 50),
        box("system", 1, 1, 99, 49),  # duplicate
        box("staff", 0, 0, 100, 10),
        box("staff", 0, 1, 60, 11),  # a piece of the same staff
        box("staff", 0, 40, 100, 50),
        *[box("bar", x, 0, x + 25, 10) for x in (0, 25, 50, 75)],
        box("bar", 26, 0, 50, 10),  # duplicate bar
        *[box("bar", x, 40, x + 50, 50) for x in (0, 50)],
        box("bar", 0, 200, 50, 210),  # outside every system
        box("system", 0, 100, 100, 110),
        box("staff", 0, 100, 100, 110),
    ]
    assert page_counts(boxes) == [[4, 2], [0]]


def test_count_scores_hand_made():
    true = [[[4, 4], [3, 3]], [[5]]]
    pred = [[[4, 3], [3, 3]], [[5], [2]]]  # page 2 has an extra system
    s = count_scores(pred, true)
    assert s["systems_exact"] == 0.5
    assert s["staves_exact"] == pytest.approx(2 / 3)  # both systems of page 1; page 2 not compared
    assert s["bars_exact"] == pytest.approx(3 / 5)
    pred = [[[4, 4, 4], [3, 3]], [[5]]]  # a third staff row in system 1: its rows count wrong
    s = count_scores(pred, true)
    assert (s["staves_exact"], s["bars_exact"]) == (pytest.approx(2 / 3), pytest.approx(3 / 5))


def test_barline_pieces_closer_than_a_staff_space_are_one_box():
    b = SimpleNamespace(
        box=(99.0, 0.0, 101.0, 300.0), x=100.0, spans=[(0, 90), (95, 200), (240, 300)]
    )
    assert [(y0, y1) for _, y0, _, y1 in barline_boxes(b, 10.0)] == [(0, 200), (240, 300)]


def test_expression_marks_on_one_line_join():
    f, p, far, below = (0, 0, 10, 10), (12, 1, 20, 10), (40, 0, 50, 10), (12, 30, 20, 40)
    assert sorted(join_on_line([f, p, far, below], 5.0)) == [
        (0, 0, 20, 10),
        (12, 30, 20, 40),
        (40, 0, 50, 10),
    ]


def test_short_staves_get_nominal_rows():
    st = SimpleNamespace
    page = SimpleNamespace(
        staves={
            "a": st(system=0, line_ys=[100.0], x0=10.0, x1=200.0),
            "b": st(system=0, line_ys=[100.0], x0=200.0, x1=400.0),  # next measure, same row
            "c": st(system=0, line_ys=[0.0, 8, 16, 24, 32], x0=10.0, x1=400.0),
        }
    )
    (row,) = short_staves(page, 8.0)[0]
    assert row.line_ys == [84.0, 92.0, 100.0, 108.0, 116.0] and (row.x0, row.x1) == (10.0, 400.0)
