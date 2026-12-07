"""Compare the pictured abbreviations, including player numbers and hidden rows."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from scorista.service import structure as api
from scorista.structure import match_labels

ROOT = Path(__file__).resolve().parents[2]


def check_pairs(pages, images, rows):
    """Expected destination staff id per source crop, read from the two prints."""
    pid, layout, *_ = pages[0]
    by_owner = {b["owner"]: b for b in layout["text_blocks"] if b["role"] == "instrument_name"}
    for staff, expected in zip(layout["systems"][0]["staves"], rows, strict=True):
        matches = match_labels(images.__getitem__, pages, pid, by_owner[staff["id"]]["id"])
        assert [m["staff"] for m in matches] == ([] if expected is None else [f"st{expected}"])
        if matches:
            [m] = matches
            dst_pid, dst, *_ = pages[-1]
            assert m["page"] == dst_pid and m["system"] == dst["systems"][-1]["id"]
            [block] = [b for b in dst["text_blocks"] if b["id"] == m["block"]]
            assert (block["owner"], block["box"]) == (m["staff"], m["box"])


def test_smoke_model_boxes_match_all_eleven_labels():
    layout = json.loads((ROOT / "tests/data/structure-smoke.json").read_text())
    with Image.open(ROOT / "packaging/smoke/orchestra.png") as image:
        check_pairs([("smoke", layout, None, None, None)], {"smoke": image}, range(12, 23))


def test_validation_render_with_hidden_instruments():
    root = (
        Path(os.environ.get("SCORISTA_DATA", ""))
        / "tmp/orch/rendered/a4/beethoven21_1h/clean/pages"
    )
    if not root.is_dir():
        pytest.skip("requires the rendered Op. 21 validation pages on delta")
    layouts = json.loads((ROOT / "tests/data/structure-validation.json").read_text())
    pages = [(pid, layouts[pid], None, None, None) for pid in ("0002", "0006")]
    with Image.open(root / "0002/page.png") as a, Image.open(root / "0006/page.png") as b:
        # Page six omits both trumpets and timpani.
        check_pairs(
            pages, {"0002": a, "0006": b}, [*range(1, 11), None, None, None, *range(11, 16)]
        )
        check_pairs(pages[::-1], {"0002": a, "0006": b}, [*range(1, 11), *range(14, 19)])


def test_no_arbitrary_match_for_identical_crops_or_blank_paper():
    image = Image.new("L", (40, 100), "white")
    blocks = []
    staves = []
    for i in range(5):
        box = [0, i * 20, 40, (i + 1) * 20]
        blocks.append(dict(id=f"t{i}", owner=f"s{i}", role="instrument_name", box=box))
        staves.append(dict(id=f"s{i}"))
        if i < 4:
            ImageDraw.Draw(image).text((2, i * 20), "Fg.", fill=0)
    layout = dict(systems=[dict(id="sy", staves=staves)], text_blocks=blocks)
    pages = [("a", layout, None, None, None)]
    # The stitcher split one layout system. The target duplicates have equal ink.
    systems = [
        dict(page=0, system=sid, staves=[dict(staff_id=st["id"]) for st in group])
        for sid, group in [("sy", staves[:1]), ("sy/s1", staves[1:])]
    ]
    service = SimpleNamespace(
        effective_pages=lambda: pages,
        pixels=lambda pid: (image, None),
        stitched=lambda: SimpleNamespace(systems=systems),
    )
    assert api.match(service, "a", "t0") == []  # tie in the target system
    assert api.match(service, "a", "t1") == []  # tie in the source system
    assert api.match(service, "a", "t4") == []  # no ink
    assert api.match(service, "a", "missing") == []
    assert api.match(service, "missing", "t0") == []
    layout["text_blocks"] = [blocks[0], blocks[1]]
    assert api.match(service, "a", "t0") == [
        dict(page="a", system="sy/s1", staff="s1", block="t1", box=blocks[1]["box"])
    ]
