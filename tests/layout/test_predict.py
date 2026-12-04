"""Page scaling around the layout detector (the model itself runs only in the GPU job)."""

import numpy as np
import pytest

from scorista.layout import predict as lp


@pytest.mark.parametrize("space", [7, 16.5, 21.3, 33.6])
def test_staff_space_from_the_image(space):
    page = np.full((int(60 * space), 1200), 255, np.uint8)
    rng = np.random.default_rng(0)
    for top in np.arange(5, 50, 9) * space:  # five staves
        for k in range(5):
            y = int(round(top + k * space))
            page[y : y + max(1, int(space / 8)), 50:1150] = 0
    for x in rng.integers(60, 1140, 60):  # noteheads and stems
        y = int(rng.integers(0, page.shape[0] - 40))
        page[y : y + int(space), x : x + 3] = 0
    assert lp.estimate_staff_space(page) == pytest.approx(space, abs=0.6)


def test_scale_brings_the_staff_space_to_nine_within_the_size_limit():
    assert lp.scale_for(2480, 3507, 21.3) == pytest.approx(9 / 21.3)
    assert lp.scale_for(1000, 1400, 4.5) == pytest.approx(1920 / 1400)  # capped by the long side


def test_blank_page_is_refused():
    with pytest.raises(ValueError):
        lp.estimate_staff_space(np.full((100, 100), 255, np.uint8))
