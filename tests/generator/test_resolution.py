"""Raster resolution in pixels per staff space (`px_per_space`): the trio fixture written at 30
px per staff space has its staff space at 30 px, labels that scale with the raster and match
the ink, a clean audit, and records the setting; a rendered set holds one resolution."""

import json
from pathlib import Path

import numpy as np
import pytest

from scorista import formats
from scorista.generator import audit, batch, pagesettings, pixelcheck, svglabels, write

DATA = Path(__file__).parents[1] / "data"
TRIO = DATA / "fixture_trio.mei"
SETTINGS = {**pagesettings.DEFAULT, "font": "Leland", "seed": 1}


@pytest.fixture(scope="module")
def pages():
    out = {}
    for pps in (None, 30.0):
        settings = SETTINGS if pps is None else {**SETTINGS, "px_per_space": pps}
        r = pagesettings.render_page(TRIO, settings, 1)
        out[pps] = (r, svglabels.parse_page(r.svg, r.zoom))
    return out


def test_staff_space_and_page_width_follow_the_setting(pages):
    (r0, p0), (r30, p30) = pages[None], pages[30.0]
    assert p0.width == 2480
    for page in (p30,):
        spaces = [np.median(np.diff(s.line_ys)) for s in page.staves.values()]
        assert np.allclose(spaces, 30.0, atol=0.01)
    assert p30.width == pytest.approx(
        30.0 * pagesettings.PAGE_WIDTH / (2 * pagesettings.unit(SETTINGS)), abs=1
    )
    # every label of the default page, scaled by the zoom ratio, is the label at 30 px
    k = r30.zoom / r0.zoom
    a = {(lab.cls, lab.id): lab for lab in p0.labels}
    b = {(lab.cls, lab.id): lab for lab in p30.labels}
    assert a.keys() == b.keys() and len(a) > 100
    for key, lab in a.items():
        if not lab.text_only:  # a text box is measured on its own raster
            assert np.allclose(np.array(lab.box) * k, b[key].box, atol=0.05), key


def test_labels_match_ink_at_30_px_per_space(pages):
    r, page = pages[30.0]
    checked = 0
    for lab in page.labels:
        if lab.text_only or not lab.elems:
            continue
        ink = pixelcheck.ink_box(page, lab, r.zoom)
        assert ink is not None, (lab.cls, lab.id)
        x0, y0, x1, y1 = pixelcheck.edge_errors(lab.box, ink)
        # the geometric box contains the ink up to one antialiased pixel and is within two
        # pixels of it, as at the default resolution (tests/test_engraving.py)
        assert max(x0, y0, -x1, -y1) <= 1.0, (lab.cls, lab.id, (x0, y0, x1, y1))
        assert max(-x0, -y0, x1, y1) <= 2.0, (lab.cls, lab.id, (x0, y0, x1, y1))
        checked += 1
    assert checked >= 100


def test_written_at_30_px_per_space_audit_clean(tmp_path):
    settings = {**SETTINGS, "px_per_space": 30.0}
    write.write_score(TRIO, tmp_path / "s", settings, None, score_id="fixture_trio")
    folder = tmp_path / "s" / "pages" / "0001"
    a = audit.page_audit(folder)
    assert a["labels_without_ink"] == [] and a["dark_unlabelled"] == 0
    assert a["positions"]["differ"] == [] and a["noteheads"] > 20
    assert a["curves_nearer_another_staff"] == []
    page = formats.load(folder / "page.json")
    assert page["render"]["options"]["page_settings"]["px_per_space"] == 30.0
    layout = formats.load(folder / "layout.json")
    spaces = [st["staff_space"] for s in layout["systems"] for st in s["staves"]]
    assert np.allclose(spaces, 30.0, atol=0.01)
    assert page["width"] == pytest.approx(page["render"]["zoom"] * 2100, abs=1)


def test_a_set_holds_one_resolution(tmp_path):
    table = batch.split_table()
    train = sorted(i for i, (s, _) in table.items() if s == "render_train")[0]
    batch.guard([(train, "render_train")], tmp_path / "s", False, table, 30.0)
    assert json.loads((tmp_path / "s" / "set.json").read_text())["px_per_space"] == 30.0
    batch.guard([(train, "render_train")], tmp_path / "s", False, table, 30.0)
    for other in (None, 24.0):
        with pytest.raises(PermissionError, match="px_per_space"):
            batch.guard([(train, "render_train")], tmp_path / "s", False, table, other)
    batch.guard([(train, "render_train")], tmp_path / "d", False, table)
    assert "px_per_space" not in json.loads((tmp_path / "d" / "set.json").read_text())
    assert batch.page_settings(7) == pagesettings.sample(7)
    assert batch.page_settings(7, 30.0) == {**pagesettings.sample(7), "px_per_space": 30.0}
