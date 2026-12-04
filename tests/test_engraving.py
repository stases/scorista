"""Heavier engraving through the page settings: options reach Verovio, the SVG edits widen
staff lines and beams, the layout stays, and labels stay exact."""

from pathlib import Path

import numpy as np
import pytest

from scorista import engraving
from scorista.generator import layout, pagesettings, pixelcheck, svglabels

STRESS = Path(__file__).parent / "data" / "stress.mei"
HEAVY = {key: hi for key, (_, hi) in engraving.RANGES.items()}


def test_sample_within_ranges_and_replayable():
    for seed in range(50):
        e = engraving.sample(seed)
        assert e == engraving.sample(seed)
        for key, (lo, hi) in engraving.RANGES.items():
            assert lo <= e[key] <= hi
        assert pagesettings.sample(seed)["engraving"] == e
    # Verovio rejects values outside its bounds; the options stay inside them
    options = engraving.vrv_options(HEAVY)
    assert options["staffLineWidth"] <= 0.3 and options["ledgerLineThickness"] <= 0.5
    assert engraving.vrv_options({}) == {} and pagesettings.DEFAULT["engraving"] is None


@pytest.fixture(scope="module")
def pages():
    out = []
    for e in (None, HEAVY):
        r = pagesettings.render_page(STRESS, {**pagesettings.DEFAULT, "engraving": e}, 1)
        out.append((r, svglabels.parse_page(r.svg, r.zoom)))
    return out


def test_layout_kept_and_strokes_heavier(pages):
    (ra, a), (rb, b) = pages
    assert rb.page_no == ra.page_no and rb.settings["engraving"] == HEAVY
    assert pagesettings.overflow(rb.svg, rb.settings) <= 1
    lay = layout.page_layout(b, rb.tk.getMEI(), rb.settings)
    assert lay.fits
    space = np.median([np.median(np.diff(s.line_ys)) for s in a.staves.values()])
    # the same staves with their lines at the same heights
    assert a.staves.keys() == b.staves.keys()
    for sid, sa in a.staves.items():
        np.testing.assert_allclose(b.staves[sid].line_ys, sa.line_ys, atol=0.5)
        # staff boxes grow by the line-thickness difference (0.075 -> staff_line spaces)
        grow = (b.staves[sid].line_box[3] - b.staves[sid].line_box[1]) - (
            sa.line_box[3] - sa.line_box[1]
        )
        assert grow == pytest.approx((HEAVY["staff_line"] - 0.075) * space, abs=0.5)
    beams_a = {lab.id: lab.box for lab in a.labels if lab.cls == "beam"}
    beams_b = {lab.id: lab.box for lab in b.labels if lab.cls == "beam"}
    assert beams_a.keys() == beams_b.keys() and beams_a
    for key, box in beams_a.items():  # every beam widened by beam_extra spaces
        grow = (beams_b[key][3] - beams_b[key][1]) - (box[3] - box[1])
        assert grow == pytest.approx(HEAVY["beam_extra"] * space, abs=0.5)
    stems_a = np.median([lab.box[2] - lab.box[0] for lab in a.labels if lab.cls == "stem"])
    stems_b = np.median([lab.box[2] - lab.box[0] for lab in b.labels if lab.cls == "stem"])
    assert stems_b - stems_a == pytest.approx((HEAVY["stem"] - 0.1) * space, abs=0.5)


def test_heavy_labels_match_ink(pages):
    _, (r, page) = pages
    checked = 0
    for lab in page.labels:
        if lab.cls not in ("beam", "stem", "barline", "ledgerLine", "slur", "tie"):
            continue
        ink = pixelcheck.ink_box(page, lab, r.zoom)
        assert ink is not None
        x0, y0, x1, y1 = pixelcheck.edge_errors(lab.box, ink)
        # the geometric box contains the ink up to one antialiased pixel and is within two
        # pixels of it (alpha >= 50% drops the antialiased edge of a 4 px stem)
        assert max(x0, y0, -x1, -y1) <= 1.0, (lab.cls, lab.id, (x0, y0, x1, y1))
        assert max(-x0, -y0, x1, y1) <= 2.0, (lab.cls, lab.id, (x0, y0, x1, y1))
        checked += 1
    assert checked >= 20
    lines = [s.line_box for s in page.staves.values()]
    assert lines and all(b[3] > b[1] for b in lines)
