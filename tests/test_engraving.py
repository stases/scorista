"""Heavier engraving: options reach Verovio, beams are thickened, and labels stay exact."""

from pathlib import Path

import numpy as np
import pytest

from scorista import engraving
from scorista.generator import pagesettings, pixelcheck, svglabels

STRESS = Path(__file__).parent / "data" / "stress.mei"
HEAVY = {key: hi for key, (_, hi) in engraving.RANGES.items()}


def test_sample_within_ranges_and_replayable():
    for seed in range(50):
        e = engraving.sample(seed)
        assert e == engraving.sample(seed)
        for key, (lo, hi) in engraving.RANGES.items():
            assert lo <= e[key] <= hi
    # Verovio rejects values outside its bounds; the options stay inside them
    options = engraving.vrv_options(HEAVY)
    assert options["staffLineWidth"] <= 0.3 and options["ledgerLineThickness"] <= 0.5


@pytest.fixture(scope="module")
def pages():
    settings = pagesettings.DEFAULT
    clean = pagesettings.render_page(STRESS, settings, 1)
    heavy = engraving.render_page(STRESS, settings, 1, HEAVY)
    return clean, heavy


def test_layout_kept_and_strokes_heavier(pages):
    clean, heavy = pages
    assert heavy.page_no == clean.page_no and heavy.settings["engraving"] == HEAVY
    a = svglabels.parse_page(clean.svg, clean.zoom)
    b = svglabels.parse_page(heavy.svg, heavy.zoom)
    space = np.median([np.median(np.diff(s.line_ys)) for s in a.staves.values()])
    # same staves at the same heights
    assert sorted(len(s.line_ys) for s in a.staves.values()) == sorted(
        len(s.line_ys) for s in b.staves.values()
    )

    def extent(page, cls, axis):
        return np.median(
            [lab.box[axis + 2] - lab.box[axis] for lab in page.labels if lab.cls == cls]
        )

    staff_a = np.median([s.line_box[3] - s.line_box[1] for s in a.staves.values()])
    staff_b = np.median([s.line_box[3] - s.line_box[1] for s in b.staves.values()])
    # the staff box grows by the line-thickness difference, 0.15 - 0.075 spaces
    assert staff_b - staff_a == pytest.approx(0.075 * space, abs=0.5)
    assert extent(b, "stem", 0) - extent(a, "stem", 0) == pytest.approx(0.07 * space, abs=0.5)
    # beams: thickened by the stroke added to the polygon, beam_extra spaces
    assert extent(b, "beam", 1) - extent(a, "beam", 1) == pytest.approx(0.06 * space, abs=0.6)


def test_heavy_labels_match_ink(pages):
    _, heavy = pages
    page = svglabels.parse_page(heavy.svg, heavy.zoom)
    checked = 0
    for lab in page.labels:
        if lab.cls not in ("beam", "stem", "barline", "ledgerLine", "slur", "tie"):
            continue
        ink = pixelcheck.ink_box(page, lab, heavy.zoom)
        assert ink is not None
        x0, y0, x1, y1 = pixelcheck.edge_errors(lab.box, ink)
        # the geometric box contains the ink up to one antialiased pixel, and is tight
        assert max(x0, y0, -x1, -y1) <= 1.0, (lab.cls, lab.id, (x0, y0, x1, y1))
        assert max(-x0, -y0, x1, y1) <= 1.5, (lab.cls, lab.id, (x0, y0, x1, y1))
        checked += 1
    assert checked >= 20
