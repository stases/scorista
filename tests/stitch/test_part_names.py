import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from scorista.export import musicxml
from scorista.infer.part_names import near_owner
from scorista.stitch import build_score
from scorista.stitch.instruments import LABEL_MODEL, LABEL_VERSION, instrument

sys.path.insert(0, str(Path(__file__).parent))
from mini import TREBLE, key, note, page, time  # noqa: E402


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Violino II", ("violin", 2, None)),
        ("Vl. I.", ("violin", 1, None)),
        ("Flöte 2", ("flute", 2, None)),
        ("Clarinette en si bémol", ("clarinet", None, "bb")),
        ("B♭ Cl. 2", ("clarinet", 2, "bb")),
        ("Klarinette in B", ("clarinet", None, "bb")),
        ("Clarinetto in A", ("clarinet", None, "a")),
        ("Violino I / II", None),
        ("Clarinet solo", None),
        ("II", None),
        ("V.", None),
        ("B♭ Bass Clarinet", ("bassclarinet", None, "bb")),
    ],
)
def test_exact_vocabulary(name, expected):
    assert instrument(name) == expected


def staff(name, fifths, row):
    return {
        "name": name,
        "cells": [
            {"events": [note(f"n{row}", 0, 1, 0)], "signs": [TREBLE, time(4, 4), key(fifths)]}
        ],
    }


@pytest.mark.parametrize(
    ("name", "ks", "expected"),
    [
        ("Cl. in A", (0, 3, 3), ("-2", "-3")),
        ("B♭ Clarinet 2", (2, 0, 0), ("-1", "-2")),
        ("Cl. in A", (0, 3, 0), None),
        ("Cl. in A", (0, 0, 0), None),
        ("Cl. in B", (2, 0, 0), None),
        ("Cl.", (2, 0, 0), None),
    ],
)
def test_transpose_needs_key_signature_evidence(name, ks, expected):
    doc = page(
        [
            [
                staff(n, k, i)
                for i, (n, k) in enumerate(zip((name, "Viola", "Violino"), ks, strict=True))
            ]
        ]
    )
    score = build_score([doc])
    xml = ET.fromstring(musicxml(score))
    part = xml.find("part")
    assert part.findtext(".//pitch/step") == "B"
    interval = part.find(".//transpose")
    if expected is None:
        assert interval is None
        assert any(f["kind"] == "transposition" for f in score["flags"])
    else:
        assert (interval.findtext("diatonic"), interval.findtext("chromatic")) == expected
        assert not any(f["kind"] == "transposition" for f in score["flags"])


def test_conflicting_model_readings_keep_the_generic_name():
    docs = [page([[staff(name, 0, i)]], k=i) for i, name in enumerate(("Violino I", "Violino II"))]
    for _, _, text in docs:
        text["producer"] = {"name": LABEL_MODEL, "version": LABEL_VERSION}
    assert ET.fromstring(musicxml(build_score(docs))).findtext(".//part-name") == "Part 1"


def test_midway_label_requires_a_matching_two_staff_brace():
    layout, _, _ = page([[staff(None, 0, i) for i in range(2)]], groups={0: [("brace", [0, 1])]})
    sy = layout["systems"][0]
    upper = sy["staves"][0]
    box = [-55, 60, -10, 80]
    assert near_owner(box, instrument("Klavier"), upper, sy)
    assert not near_owner(box, instrument("Viola"), upper, sy)
    sy["groups"][0]["kind"] = "bracket"
    assert not near_owner(box, instrument("Piano"), upper, sy)


def test_natural_key_needs_one_visible_glyph():
    from PIL import Image, ImageDraw

    from scorista.infer.part_names import accept

    crop = Image.new("L", (100, 25), 255)
    ink = ImageDraw.Draw(crop)
    # A pitch glyph, a word, a part number. Word gaps are wider than letter gaps.
    for left, right in [(4, 14), (32, 35), (38, 42), (45, 50), (74, 81)]:
        ink.rectangle((left, 4, right, 21), fill=0)
    box = (0, 0, 100, 25)
    st = {"staff_space": 12, "lines": [[(110, 12)]] * 5}
    assert accept("A Clarinet 2", 0.9999, box, st, {}, crop)
    ink.rectangle((17, 7, 20, 20), fill=0)
    assert not accept("A Clarinet 2", 0.9999, box, st, {}, crop)
    assert not accept("B Clarinet 2", 0.9999, box, st, {}, crop)


def test_ctc_preserves_two_numerals_separated_by_blank():
    import numpy as np
    from PIL import Image

    from scorista.infer.part_names import LabelReader

    class Net:
        def run(self, outputs, feed):
            assert feed["x"].shape == (1, 3, 48, 320)
            probs = np.zeros((1, 7, 4), dtype=np.float32)
            probs[0, range(7), [1, 1, 3, 2, 0, 2, 2]] = [0.98, 1, 0.6, 0.99, 1, 0.93, 0.97]
            return [probs]

    reader = LabelReader.__new__(LabelReader)
    reader.alphabet, reader.net = ["", "Vl.", "I", " "], Net()
    string, score = reader.read(Image.new("L", (100, 25), 255))
    assert string == "Vl. II"
    assert score == pytest.approx(0.93)


def test_later_key_change_can_veto_an_apparently_confirmed_interval():
    systems = [
        [staff(n, k, i) for i, (n, k) in enumerate((("Cl. in A", 0), ("Violino", 3), ("Viola", 3)))]
    ]
    score = build_score([page(systems)])
    clarinet = next(m for m in score["measures"] if m["part"] == score["parts"][0]["id"])
    clarinet["changes"].append({"onset": "1/2", "kind": "key", "value": {"fifths": 1}})
    assert ET.fromstring(musicxml(score)).find(".//transpose") is None


@pytest.mark.parametrize(
    ("text", "kept"),
    [("Violino II", 9), ("Violoncello", 6), ("Cornetto", 3), ("Violino III", 10), ("Flauto 3", 7)],
)
def test_short_layout_box_recovers_the_printed_suffix(text, kept):
    from PIL import Image, ImageChops, ImageDraw, ImageFont

    from scorista.infer.part_names import name_crop

    image = Image.new("L", (500, 140), 255)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=40)
    draw.text((40, 35), text, fill=0, font=font)
    x, y, _, b = draw.textbbox((40, 35), text, font=font)
    r = draw.textbbox((40, 35), text[:kept], font=font)[2] + 1
    crop = name_crop(image, (x, y, r, b))
    ink = ImageChops.invert(crop)
    original = ImageChops.invert(image)
    assert ink.crop(ink.getbbox()).tobytes() == original.crop(original.getbbox()).tobytes()
    assert crop.width - ink.getbbox()[2] >= 3


@pytest.mark.parametrize("edge", ["left", "top", "bottom", "right", "gap", "limit"])
def test_cut_ink_or_insufficient_paper_refuses_even_a_certain_prefix(edge):
    from PIL import Image, ImageDraw

    from scorista.infer.part_names import accept, name_crop

    image = Image.new("L", (110, 30), 255)
    draw = ImageDraw.Draw(image)
    bounds = {
        "left": (0, 5, 50, 25),
        "top": (10, 0, 50, 25),
        "bottom": (10, 5, 50, 29),
        "right": (10, 5, 109, 25),
        "gap": (10, 5, 107, 25),
        "limit": (10, 10, 107, 17),
    }
    draw.rectangle(bounds[edge], fill=0)
    box = (0, 0, 110, 30) if edge != "limit" else (5, 9, 55, 18)
    crop = name_crop(image, box)
    staff = {"staff_space": 12, "lines": [[(115, 15)]] * 5}
    assert not accept("Violon", 1.0, box, staff, {}, crop)


def test_stitching_only_saved_stages_cannot_verify_a_previously_clipped_label():
    doc = page([[staff("Violon", 0, 0)]])
    doc[2]["producer"] = {"name": LABEL_MODEL, "version": "614ffc2d6d39"}
    assert ET.fromstring(musicxml(build_score([doc]))).findtext(".//part-name") == "Part 1"


def test_word_gap_before_a_number_and_a_gap_before_a_barline():
    from PIL import Image, ImageDraw

    from scorista.infer.part_names import accept, name_crop

    box = (9, 10, 52, 30)
    owner = {"staff_space": 12, "lines": [[(100, 20)]] * 5}
    image = Image.new("L", (180, 50), 255)
    ink = ImageDraw.Draw(image)
    ink.rectangle((10, 12, 42, 28), fill=0)
    ink.rectangle((55, 11, 62, 29), fill=0)
    # Twelve columns of paper precede a separate numeral just beyond the box.
    crop = name_crop(image, box)
    assert crop.getpixel((55 - 5, 15 - 6)) == 0
    # The same gap before a full-height barline can terminate a name.
    ink.rectangle((55, 0, 62, 49), fill=0)
    crop = name_crop(image, box)
    assert crop.width == 55 - 5
    assert accept("Violon", 0.999, box, owner, {}, crop)
