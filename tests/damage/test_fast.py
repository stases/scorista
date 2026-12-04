"""The fast path against the reference: same print stage, a grid-interpolated map and
cv2.remap for the geometry, and regions that equal the same window of the whole page.

Tolerance, stated here and in docs/scan-look.md: on the bilevel preset at most 0.2% of the
reference's ink pixels flip; on the grey preset grey levels differ by at most 16 and by 0.5 on
average, and at most 2% of ink pixels change side of 128. The inverse map on the grid is
within 0.1 source px of the exact one on this small canvas (the smallest the grid is used
on); a region equals the same window of the whole fast page exactly."""

import numpy as np
import pytest
from PIL import Image, ImageDraw

from scorista.damage import (
    MotionBlur,
    Noise,
    Recipe,
    Rotate,
    Scale,
    apply_fast,
    apply_recipe,
    sample_recipe,
)
from scorista.damage.geometry import _transform

SIZE = (600, 800)


@pytest.fixture(scope="module")
def page():
    image = Image.new("L", SIZE, 255)
    d = ImageDraw.Draw(image)
    for top in (100, 400):
        for i in range(5):
            d.rectangle((40, top + 21 * i, 560, top + 21 * i + 2), fill=0)
        for x in range(80, 540, 60):
            d.ellipse((x, top + 30, x + 26, top + 50), fill=0)
            d.rectangle((x + 24, top - 20, x + 26, top + 40), fill=0)
        d.arc((90, top + 60, 400, top + 140), 20, 160, fill=0, width=4)
    return image


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("preset", ["engraved_full", "engraved_low"])
def test_fast_matches_reference(page, preset, seed):
    recipe = sample_recipe(preset, SIZE, 21, seed)
    ref = np.asarray(apply_recipe(page, recipe, seed)).astype(int)
    fast = np.asarray(apply_fast(page, recipe, seed)).astype(int)
    assert fast.shape == ref.shape
    flips = ((ref < 128) != (fast < 128)).sum() / max((ref < 128).sum(), 1)
    diff = np.abs(ref - fast)
    print(f"{preset} seed {seed}: flips {flips:.4%}, max diff {diff.max()}, mean {diff.mean():.3f}")
    if preset == "engraved_full":
        assert set(np.unique(fast)) <= {0, 255}
        assert flips <= 0.002, flips
    else:
        assert diff.max() <= 16 and diff.mean() <= 0.5 and flips <= 0.02, (diff.max(), flips)


@pytest.mark.parametrize("preset", ["engraved_full", "engraved_low"])
def test_region_is_that_window_of_the_page(page, preset):
    for seed in range(3):
        recipe = sample_recipe(preset, SIZE, 21, seed)
        whole = np.asarray(apply_fast(page, recipe, seed))
        w, h = recipe.geometry.size
        for region in (
            (0, 0, w, h // 3),
            (w // 5, h // 4, w - 3, h // 2 + 7),
            (w - 9, h - 9, w, h),
        ):
            part = np.asarray(apply_fast(page, recipe, seed, region))
            x0, y0, x1, y1 = region
            np.testing.assert_array_equal(part, whole[y0:y1, x0:x1])
    with pytest.raises(ValueError, match="inside"):
        apply_fast(page, recipe, 0, (0, 0, w + 1, h))


def test_grid_map_is_close_to_the_exact_map():
    for preset in ("engraved_full", "engraved_low"):
        for seed in range(4):
            g = sample_recipe(preset, SIZE, 21, seed).geometry
            w, h = g.size
            mx, my = g.inverse_grid(0, 0, w, h)
            x, y = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
            ex, ey = _transform(g.inverse, x, y)
            assert max(np.abs(mx - (ex - 0.5)).max(), np.abs(my - (ey - 0.5)).max()) < 0.1


def test_unsupported_steps_are_refused(page):
    for steps in ((Noise(3),), (Scale(10), MotionBlur(0.2)), (Rotate(1), Noise(2))):
        with pytest.raises(ValueError, match="fast path"):
            apply_fast(page, Recipe(SIZE, 21, steps), 0)
