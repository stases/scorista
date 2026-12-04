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


def test_windows_share_exactly_the_overlap():
    assert ds.windows(1000) == [(0, 1000)]
    assert ds.windows(1280) == [(0, 1280)]
    assert ds.windows(1281) == [(0, 1280), (1120, 161)]  # [0, 1280) and [1120, 1281)
    assert ds.windows(3000) == [(0, 1280), (1120, 1280), (2240, 760)]
    for width in range(1281, 6000, 37):
        wins = ds.windows(width)
        assert wins[0][0] == 0 and wins[-1][0] + wins[-1][1] == width
        assert all(w <= 1280 for _, w in wins)
        assert all(a[0] + a[1] - b[0] == 160 for a, b in zip(wins, wins[1:], strict=False))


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


def test_ownership_needs_the_staff_span():
    left = (0.0, 100.0, 400.0, 140.0)  # two staves side by side at the same height
    right = (500.0, 100.0, 900.0, 140.0)
    note = ("n1", "noteheadBlackOnLine", (200.0, 115.0, 210.0, 125.0), 0)
    far = ("n2", "noteheadBlackOnLine", (450.0, 115.0, 460.0, 125.0), 0)  # between the staves
    edge = ("n3", "noteheadBlackOnLine", (895.0, 115.0, 905.0, 125.0), 0)  # centre on the end
    got = ds.owners([note, far, edge], [left, right])
    assert got == {"n1": [0], "n2": [], "n3": [1]}
    assert ds.unowned_cause(far[2], 0, [(440.0, 100.0, 480.0, 140.0)]) == "owner_staff_skipped"
    assert ds.unowned_cause(far[2], 0, [left]) == "no_matching_staff"


def test_validation_only_class_fails():
    from collections import Counter

    names = {
        "classes": {"train": {"stem"}, "val": {"stem", "segno"}},
        "positions": {"train": {"stem"}, "val": {"stem"}},
    }
    counts = {
        "classes": {"train": Counter(stem=5), "val": Counter(stem=1, segno=3)},
        "positions": {"train": Counter(stem=5), "val": Counter(stem=1)},
    }
    assert ds.check_vocabulary(names, counts) == [
        "class only in validation: classes segno (3 labels)"
    ]
    names["classes"]["val"] = {"stem"}
    assert ds.check_vocabulary(names, counts) == []


def _page_task(tmp_path, symbols):
    page = Image.new("L", (600, 300), 255)
    image = tmp_path / "lg-1-aug-x--page-1.png"
    page.save(image)
    out = tmp_path / "out"
    out.mkdir()
    return {
        "image": str(image),
        "width": 600,
        "height": 300,
        "filename": image.name,
        "split": "train",
        "out_dir": str(out),
        "staves": [(100.0, 100.0, 500.0, 140.0)],
        "symbols": symbols,
    }


def test_convert_page_keeps_exactly_the_minimum_area(tmp_path):
    # Staff space 10 px -> scale 2; the strip shows page x >= 100 and y >= 20. Each box sits on
    # the strip's top-left corner, its centre inside: half its width and 59%, 60% or 61% of
    # its height remain, so 29.5%, 30% and 30.5% of its area.
    symbols = [
        ("a", "segno", (95.0, 15.9, 105.0, 25.9), None),  # 0.5 * 0.59 = 0.295
        ("b", "coda", (95.0, 16.0, 105.0, 26.0), None),  # 0.5 * 0.60 = 0.300
        ("c", "fermataAbove", (95.0, 16.1, 105.0, 26.1), None),  # 0.5 * 0.61 = 0.305
    ]
    r = ds.convert_page(_page_task(tmp_path, symbols))
    (strip,) = r["strips"]
    assert [name for name, *_ in strip["labels"]] == ["coda", "fermataAbove"]
    assert r["drops"] == {"kept_area_below_30pct": 1}
    _, _, _, box = strip["labels"][0]
    assert box == (0.0, 0.0, 10.0, 12.0)


def test_convert_page_windows_and_ownership(tmp_path):
    symbols = [
        ("n1", "noteheadBlackOnLine", (300.0, 115.0, 305.0, 125.0), 0),  # owned, x 400..410
        ("n2", "noteheadBlackOnLine", (300.0, 85.0, 305.0, 95.0), 2),  # rel 2, geometry 6
    ]
    task = _page_task(tmp_path, symbols)
    task["staves"] = [(100.0, 100.0, 740.5, 140.0)]  # 640.5 page px -> 1281 strip px
    r = ds.convert_page(task)
    assert [(s["offset"], s["width"]) for s in r["strips"]] == [(0, 1280), (1120, 161)]
    labels = r["strips"][0]["labels"]
    assert [pos for _, pos, *_ in labels] == ["noteheadBlack_p+00", "noteheadBlack_otherStaff"]
    assert r["counts"]["noteheads_owned_by_no_staff"] == 1
    assert r["counts"]["noteheads_unowned_no_matching_staff_labelled_other_staff"] == 1


def test_position_class_order():
    order = {"stem": 42, "clefG": 6, "noteheadBlackOnLine": 25, "noteheadHalfOnLine": 29}
    names = {
        "stem",
        "clefG",
        "noteheadHalf_p+01",
        "noteheadBlack_otherStaff",
        "noteheadBlack_p-02",
        "noteheadBlack_p+05",
        "noteheadBlack_below",
    }
    assert ds.position_class_order(names, order) == [
        "clefG",
        "stem",
        "noteheadBlack_p-02",
        "noteheadBlack_p+05",
        "noteheadBlack_below",
        "noteheadBlack_otherStaff",
        "noteheadHalf_p+01",
    ]
    # small types rank by their own source classes ('noteheadHalfInSpaceSmall'), which a
    # prefix match on 'noteheadHalfSmall' would not find
    order = {
        "noteheadBlackOnLine": 25,
        "noteheadHalfInSpaceSmall": 10,
        "noteheadBlackInSpaceSmall": 40,
    }
    names = {"noteheadBlack_p+00", "noteheadHalfSmall_p+01", "noteheadBlackSmall_p+02"}
    assert ds.position_class_order(names, order) == [
        "noteheadHalfSmall_p+01",
        "noteheadBlack_p+00",
        "noteheadBlackSmall_p+02",
    ]


def test_yolo_line():
    assert ds.yolo_line(3, (0, 0, 640, 400), 1280, 400) == "3 0.250000 0.500000 0.500000 1.000000"
