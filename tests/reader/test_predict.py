"""Whole-page inference around the reader: strip geometry, padding, window and staff ownership.

The model itself needs torch and a checkpoint and runs only in the GPU job; these tests cover
everything around it.
"""

import math

import numpy as np
import pytest
from PIL import Image, ImageDraw

from scorista.reader import deepscores_strips as ds
from scorista.reader import predict as pr


def test_level_staff_is_cut_like_the_training_strips():
    page = Image.new("L", (600, 400), 255)
    draw = ImageDraw.Draw(page)
    for k in range(5):
        draw.line([(50, 100 + 8 * k), (550, 100 + 8 * k)], fill=0)
    draw.ellipse([200, 110, 210, 118], fill=0)
    staff = pr.Staff.from_box((50, 100, 550, 132))
    strip = pr.strip_of(staff)
    m = ds.StaffMap.from_staff_box((50, 100, 550, 132))
    assert (strip.scale, strip.width) == (m.scale, m.width)
    got = np.asarray(pr.cut_strip(page, strip))
    assert np.array_equal(got, np.asarray(ds.render_strip(page, m)))
    # to_page undoes the converter's map
    box = (200.0, 110.0, 210.0, 118.0)
    assert pr.Strip.to_page(strip, m.to_strip(box)) == pytest.approx(box)


def test_skewed_staff_lands_on_the_training_rows():
    pytest.importorskip("cv2")
    page = Image.new("L", (1200, 600), 255)
    draw = ImageDraw.Draw(page)
    # five lines 12 px apart, falling 30 px over 1000 px
    for k in range(5):
        draw.line([(100, 200 + 12 * k), (1100, 230 + 12 * k)], fill=0, width=2)
    xs = (100.0, 1100.0)
    lines = tuple((200.0 + 12 * k + 0.5, 230.0 + 12 * k + 0.5) for k in range(5))
    staff = pr.Staff(100.0, 1100.0, xs, lines)
    assert not staff.level() and staff.space() == 12
    strip = pr.strip_of(staff)
    assert strip.scale == pytest.approx(20 / 12) and strip.width == round(1000 * 20 / 12)
    image = np.asarray(pr.cut_strip(page, strip)).astype(float)
    assert image.shape == (ds.STRIP_HEIGHT, strip.width)
    rows = image[:, 100:-100].mean(axis=1)  # darkness profile away from the ends
    dark = sorted(np.argsort(rows)[:5].tolist())
    for k, row in enumerate(dark):
        assert abs(row - (ds.STAFF_TOP_ROW + 20 * k)) <= 1
    # a box on the top line in the strip maps onto the top line on the page
    x0, y0, x1, y1 = strip.to_page((600, 158, 620, 162))
    assert x0 == pytest.approx(100 + 600 / strip.scale)
    middle = staff.top((x0 + x1) / 2)
    assert y0 < middle < y1


def test_staff_checks_and_round_trip():
    s = pr.Staff.from_box((10, 20, 110, 60))
    assert s.level() and s.space() == 10 and s.lines[2] == (40.0, 40.0)
    assert pr.Staff.from_dict(s.to_dict()) == s
    assert pr.Staff.from_dict({"box": [10, 20, 110, 60]}) == s
    assert s.scaled(2).space() == 20
    assert s.distance(50, 30) == 0 and s.distance(50, 10) == 10 and s.distance(50, 75) == 15
    with pytest.raises(ValueError):
        pr.Staff(0, 10, (0, 10), ((1, 1),) * 5)  # lines not top to bottom
    with pytest.raises(ValueError):
        pr.Staff(10, 10, (0, 10), tuple((k, k) for k in range(5)))


@pytest.mark.parametrize("width", [300, 1280, 1281, 2400, 5000])
def test_window_ownership_covers_each_column_once(width):
    wins = ds.windows(width)
    spans = [pr.owned_span(off, w, width) for off, w in wins]
    for u in np.arange(0, width, 0.5):
        owners = [k for k, (lo, hi) in enumerate(spans) if lo <= u < hi]
        assert len(owners) == 1
        off, w = wins[owners[0]]
        assert off <= u < off + w
    # the split lies in the middle of each shared part
    for (o1, w1), (o2, _), (_, hi), (lo, _) in zip(wins, wins[1:], spans, spans[1:], strict=False):
        assert hi == lo == (o2 + o1 + w1) / 2


def test_padding_matches_the_validator():
    canvas, left, top = pr.pad_window(np.zeros((400, 1280), np.uint8))
    assert canvas.shape == (416, 1280) and (left, top) == (0, 8)
    assert (canvas[:8] == 114).all() and (canvas[8:408] == 0).all() and (canvas[408:] == 114).all()
    canvas, left, top = pr.pad_window(np.zeros((400, 501), np.uint8))
    assert (left, top) == (389, 8)  # round(389.5 - 0.1), as LetterBox
    assert (canvas[8:408, 389:890] == 0).all() and (canvas[:, :389] == 114).all()
    with pytest.raises(ValueError):
        pr.pad_window(np.zeros((400, 1300), np.uint8))


def test_decode_positions():
    assert pr.decode("noteheadBlack_p+02") == ("notehead", 2)
    assert pr.decode("noteheadHalfSmall_p-11") == ("notehead", -11)
    assert pr.decode("noteheadBlack_above") == ("notehead_above", None)
    assert pr.decode("noteheadWhole_otherStaff") == ("notehead_other_staff", None)
    assert pr.decode("stem") == ("other", None)


def det(cls, box, score=0.9, window=0):
    return {"cls": cls, "box": box, "score": score, "window": window}


def test_finish_page_keeps_only_what_the_strip_owns():
    staves = [pr.Staff.from_box((0, 100, 1000, 140)), pr.Staff.from_box((0, 300, 1000, 340))]
    per_staff = [
        [
            det("noteheadBlack_p+00", (100, 115, 112, 125)),
            det("noteheadBlack_otherStaff", (200, 305, 212, 315)),  # dropped by class
            det("stem", (300, 290, 302, 330)),  # centre nearer staff 1: staff 1's
            det("beam", (400, 145, 500, 150), 0.8, 0),
            det("beam", (402, 145, 501, 150), 0.7, 1),  # same beam seen by window 1: merged
            det("beam", (402, 145, 501, 150), 0.7, 0),  # same window: NMS already decided
        ],
        [det("noteheadBlack_p+04", (150, 295, 162, 305), 0.6), det("stem", (300, 290, 302, 330))],
    ]
    out = pr.finish_page(staves, per_staff, (1000, 500))
    got = [(s["staff"], s["cls"], s["position"]) for s in out]
    assert got == [
        (0, "noteheadBlack_p+00", 0),
        (0, "beam", None),
        (0, "beam", None),
        (1, "noteheadBlack_p+04", 4),
        (1, "stem", None),
    ]
    assert [s["score"] for s in out if s["cls"] == "beam"] == [0.8, 0.7]


def test_finish_page_clips_to_the_page():
    staves = [pr.Staff.from_box((0, 10, 100, 50))]
    out = pr.finish_page(staves, [[det("slur", (-5, -3, 50, 20))]], (100, 60))
    assert out[0]["box"] == [0.0, 0.0, 50.0, 20.0]


def test_nearest_staff_prefers_the_staff_under_x():
    staves = [pr.Staff.from_box((0, 100, 500, 140)), pr.Staff.from_box((600, 120, 1000, 160))]
    assert pr.nearest_staff(staves, 700, 110) == 1
    assert pr.nearest_staff(staves, 300, 150) == 0
    assert math.isclose(staves[1].distance(700, 110), 10)
