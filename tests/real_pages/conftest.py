"""Import the real_pages scripts as their entry point does."""

import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "real_pages"))

SPACE, THICK, SKEW, SAG = 20.0, 3, 0.4, 6.0


def _synthetic_page(seed=0):
    """Three five-line staves, rotated by SKEW degrees and bent (middle SAG px lower than the
    ends), with noteheads and a beam; white paper, black ink."""
    h, w = 1400, 2000
    rng = np.random.default_rng(seed)
    page = np.full((h, w), 255, np.uint8)
    x = np.arange(w)
    k = math.tan(math.radians(SKEW))
    bend = SAG * (1 - ((x - w / 2) / (w / 2)) ** 2)
    for top in (200, 600, 1000):
        for i in range(5):
            y = top + i * SPACE + k * x + bend
            for t in range(THICK):
                page[np.round(y - THICK // 2 + t).astype(int), x] = 0
        for cx in rng.integers(150, w - 150, 25):
            cy = int(top + rng.integers(0, 9) * SPACE / 2 + k * cx + bend[cx])
            yy, xx = np.ogrid[-8:9, -11:12]
            blob = (xx / 11) ** 2 + (yy / 8) ** 2 <= 1
            page[cy - 8 : cy + 9, cx - 11 : cx + 12][blob] = 0
        page[int(top - 30) : int(top - 22), 700:900] = 0  # a beam above the staff
    return page


@pytest.fixture
def synthetic_page():
    return _synthetic_page
