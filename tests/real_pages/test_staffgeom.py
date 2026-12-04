import numpy as np
import pytest
from staffgeom import line_offsets, measure

SPACE, SKEW, SAG = 20.0, 0.4, 6.0  # as drawn by the synthetic_page fixture


def test_measure_synthetic(synthetic_page):
    stats, staves = measure(synthetic_page())
    assert stats["n_staves"] == 3
    assert stats["staff_space_px"] == pytest.approx(SPACE, abs=0.2)
    assert stats["staff_space_runs_px"] == pytest.approx(SPACE, abs=0.5)
    assert stats["skew_deg"] == pytest.approx(SKEW, abs=0.02)
    # bend of a parabola against its least-squares line: between 0.4 and 0.8 of the sag
    assert 0.4 * SAG < stats["bend_px_median"] < 0.8 * SAG


def test_line_offsets_zero_for_identity_map(synthetic_page):
    page = synthetic_page()
    _, staves = measure(page)
    off = line_offsets(page, staves, np.array([[1.0, 0, 0], [0, 1.0, 0]]), SPACE)
    assert len(off) > 100
    assert np.median(np.abs(off)) < 0.3
    shifted = line_offsets(page, staves, np.array([[1.0, 0, 0], [0, 1.0, 3.0]]), SPACE)
    assert np.median(shifted) == pytest.approx(-3.0, abs=0.5)
