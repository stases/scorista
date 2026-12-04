import pytest
from PIL import Image

from scorista.reader import deepscores_strips as ds


def test_parse_comments():
    got = ds.parse_comments("instance:#00006d;duration:8;rel_position:-2;")
    assert got == {"instance": "#00006d", "duration": "8", "rel_position": "-2"}
    assert ds.parse_comments("instance:#000010;") == {"instance": "#000010"}
    assert ds.parse_comments("") == {}


def test_piece_id():
    assert ds.piece_id("lg-94161796-aug-gonville--page-3.png") == "94161796"
    assert ds.piece_id("lg-75827152-aug-lilyjazz-.png") == "75827152"
    with pytest.raises(ValueError):
        ds.piece_id("page-3.png")


def test_split_is_fixed_disjoint_and_ten_percent():
    pieces = [str(i) for i in range(200)] * 3
    val = ds.split_pieces(pieces)
    assert len(val) == 20
    assert val == ds.split_pieces(reversed(pieces))
    train = set(pieces) - val
    assert not train & val and train | val == set(pieces)


def test_staff_map_puts_staff_on_fixed_rows():
    m = ds.StaffMap.from_staff_box((100.0, 300.0, 900.0, 340.0))  # staff space 10 px
    assert m.scale == 2.0 and m.width == 1600
    assert m.to_strip((100.0, 300.0, 900.0, 340.0)) == (0.0, 160.0, 1600.0, 240.0)
    # a notehead one staff space above the staff, 10 px wide
    assert m.to_strip((200.0, 285.0, 210.0, 295.0)) == (200.0, 130.0, 220.0, 150.0)
    x0, y0, x1, y1 = m.source_box()
    assert (x0, y0, y1 - y0) == (100.0, 220.0, 200.0)
    with pytest.raises(ValueError):
        ds.StaffMap.from_staff_box((0.0, 5.0, 10.0, 5.0))


def test_render_strip_pads_white_and_keeps_lines_on_rows():
    page = Image.new("L", (200, 100), 255)
    for y in (10, 15, 20, 25, 30):  # five 1-px lines, staff space 5 px
        page.paste(0, (20, y, 180, y + 1))
    m = ds.StaffMap.from_staff_box((20.0, 10.0, 180.0, 30.0))  # box height 20 -> scale 4
    strip = ds.render_strip(page, m)
    assert strip.size == (640, 400)
    assert strip.getpixel((300, 10)) == 255  # above the page: white padding
    for row in (160, 180, 200, 220, 240):
        assert strip.getpixel((300, row + 1)) < 64, row  # each line covers rows r..r+4
    assert strip.getpixel((300, 170)) > 200


def test_window_offsets():
    assert ds.window_offsets(1000) == [0]
    assert ds.window_offsets(1280) == [0]
    offs = ds.window_offsets(3000)
    assert offs[0] == 0 and offs[-1] == 3000 - 1280
    assert all(b - a <= 1280 - 160 for a, b in zip(offs, offs[1:], strict=False))
    assert len(offs) == 3
    for width in range(1281, 6000, 37):
        offs = ds.window_offsets(width)
        assert offs[-1] + 1280 == width
        assert all(0 < b - a <= 1120 for a, b in zip(offs, offs[1:], strict=False))


def test_clip_box():
    box, kept = ds.clip_box((10, 10, 20, 20), 100, 100)
    assert box == (10, 10, 20, 20) and kept == 1.0
    box, kept = ds.clip_box((-5, 10, 5, 20), 100, 100)
    assert box == (0, 10, 5, 20) and kept == 0.5
    box, kept = ds.clip_box((95.5, 10, 105.5, 20), 96, 100)
    assert box is None  # 0.5 px wide after clipping
    assert ds.clip_box((10, 10, 10, 20), 100, 100)[0] is None
    assert ds.centre_in((-5, 0, 4, 10), 100, 100) is False
    assert ds.centre_in((-5, 0, 6, 10), 100, 100) is True


def test_geometric_position():
    staff = (0.0, 100.0, 500.0, 140.0)  # staff space 10, middle line at y=120
    assert ds.geometric_position(staff, (0, 115, 10, 125)) == 0
    assert ds.geometric_position(staff, (0, 135, 10, 145)) == -4  # bottom line
    assert ds.geometric_position(staff, (0, 95, 10, 105)) == 4  # top line
    assert ds.geometric_position(staff, (0, 145, 10, 155)) == -6  # first ledger line below
    assert ds.geometric_position(staff, (0, 110, 10, 120)) == 1  # space above the middle line
    assert ds.geometric_position(staff, (0, 105, 10, 115)) == 2  # second line from the top
    assert ds.geometric_position(staff, (0, 112.6, 10, 122.6)) == 0  # rounds to nearest


def test_notehead_naming():
    assert ds.notehead_type("noteheadBlackOnLine") == "black"
    assert ds.notehead_type("noteheadDoubleWholeInSpace") == "doubleWhole"
    assert ds.notehead_type("noteheadHalfInSpaceSmall") == "halfSmall"
    assert ds.notehead_type("stem") is None
    assert ds.position_class_name("black", "notehead", 3) == "noteheadBlack_p+03"
    assert ds.position_class_name("black", "notehead", -12) == "noteheadBlack_p-12"
    assert ds.position_class_name("black", "notehead", 0) == "noteheadBlack_p+00"
    assert ds.position_class_name("half", "notehead_below") == "noteheadHalf_below"
    assert ds.position_class_name("black", "notehead_other_staff") == "noteheadBlack_otherStaff"
    assert ds.notehead_kind(True, 12) == "notehead"
    assert ds.notehead_kind(True, -13) == "notehead_below"
    assert ds.notehead_kind(True, 13) == "notehead_above"
    assert ds.notehead_kind(False, 0) == "notehead_other_staff"
    assert ds.kind_of("noteheadDoubleWhole_p-03") == ("notehead", "doubleWhole", -3)
    assert ds.kind_of("noteheadBlack_otherStaff") == ("notehead_other_staff", "black", None)
    assert ds.kind_of("stem") == ("other", None, None)


def test_position_class_order():
    order = {"stem": 42, "clefG": 6, "noteheadBlackOnLine": 25, "noteheadHalfOnLine": 29}
    names = {"stem", "clefG", "noteheadHalf_p+01", "noteheadBlack_otherStaff",
             "noteheadBlack_p-02", "noteheadBlack_p+05", "noteheadBlack_below"}
    assert ds.position_class_order(names, order) == [
        "clefG", "stem", "noteheadBlack_p-02", "noteheadBlack_p+05", "noteheadBlack_below",
        "noteheadBlack_otherStaff", "noteheadHalf_p+01"]


def test_yolo_line():
    assert ds.yolo_line(3, (0, 0, 640, 400), 1280, 400) == "3 0.250000 0.500000 0.500000 1.000000"
