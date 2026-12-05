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


@pytest.mark.parametrize("form,kind", [("single", "single"), ("rptboth", "repeat_both")])
def test_word_crossing_a_group_barline(tmp_path, form, kind):
    score = (DATA / "layout_quartet.mei").read_text()
    # Staff one stays independent. The word crosses the connector between rows two and three.
    score = score.replace('<staffGrp symbol="bracket">', '<staffGrp bar.thru="false">')
    score = score.replace(
        '<staffDef xml:id="sd2"', '<staffGrp bar.thru="true"><staffDef xml:id="sd2"'
    )
    score = score.replace("</staffGrp>", "</staffGrp></staffGrp>")
    score = score.replace('right="rptend"', f'right="{form}"')
    key_change = '<scoreDef><staffGrp><staffDef n="1" keysig="2s"/></staffGrp></scoreDef>'
    score = score.replace('<measure xml:id="m3"', key_change + '<measure xml:id="m3"')
    measure_end = score.index("</measure>", score.index('<measure xml:id="m3"'))
    word = '<dir staff="2" tstamp="4.9" place="below">con espressione</dir>'
    path = tmp_path / "crossing.mei"
    path.write_text(score[:measure_end] + word + score[measure_end:])
    lay = render_layout(path)
    (mark,) = [b for b in lay.barlines if b.measure == "m3" and b.side == "right"]
    (word,) = [t for t in lay.texts if t.text == "con espressione"]
    assert mark.kind == kind and word.box[0] <= mark.x <= word.box[2]
    assert len(mark.spans) > 2  # the engraver left a gap for the word
    rows = lay.systems[0].staves
    # Inspect the detector targets at this border, including the outermost repeat dots.
    boxes = [
        b
        for b in of(page_boxes(lay), "barline")
        if b[0] <= mark.x <= b[2] and b[1] <= rows[-1].line_ys[-1]
    ]
    separate, connected = boxes
    assert separate[1::2] == pytest.approx((rows[0].line_ys[0], rows[0].line_ys[-1]))
    assert connected[1::2] == pytest.approx((rows[1].line_ys[0], rows[-1].line_ys[-1]))
    assert all(b[0] <= mark.box[0] and b[2] >= mark.box[2] for b in boxes)


@pytest.mark.parametrize(
    "old,new",
    [
        ('<staff n="2">', '<staff n="2" visible="false">'),
        ('xml:id="sd2"', 'xml:id="sd2" bar.method="takt"'),
    ],
)
def test_gap_at_a_hidden_staff_or_short_barline_stays_open(tmp_path, old, new):
    score = (DATA / "layout_quartet.mei").read_text().replace(old, new)
    path = tmp_path / "gap.mei"
    path.write_text(score)
    lay = render_layout(path, barlines="group")
    (mark,) = [b for b in lay.barlines if b.kind == "single"]
    assert len(mark.spans) >= 2
    assert mark.mark_spans == mark.spans


def test_verse_labels_follow_their_lyric_staff(tmp_path):
    score = (DATA / "layout_quartet.mei").read_text().replace("Violin I</label>", "1.</label>")
    note = '<note pname="d" oct="4" dur="2"'
    score = score.replace(
        note + "/>",
        note + '><verse n="1"><label>1.</label><syl>Sing</syl></verse>'
        '<verse n="2"><label>2.</label><syl>Come</syl></verse></note>',
        1,
    )
    path = tmp_path / "verses.mei"
    path.write_text(score)
    lay = render_layout(path)
    numbers = [t for t in lay.texts if t.text in ("1.", "2.")]
    assert sorted((t.text, t.role, t.staves) for t in numbers) == [
        ("1.", "instrument_name", [1]),
        ("1.", "lyric", [2]),
        ("2.", "lyric", [2]),
    ]
    assert all(t.box in of(page_boxes(lay), "text_lyric") for t in numbers if t.role == "lyric")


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
