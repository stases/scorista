"""The fast damage path against the reference of scorista.damage, and labels through it."""

import numpy as np
import pytest
from PIL import Image

from scorista import scanaug
from scorista.damage import Recipe, apply_recipe
from scorista.damage.geometry import Bend, Crop, Perspective, Rotate, Scale, Translate
from scorista.damage.pixels import Exposure, GaussianBlur, MotionBlur, Paper

W, H, SPACE = 900, 1200, 18.0
BOXES = np.array(
    [
        [100, 100, 800, 172],  # a staff-like bar
        [300, 400, 318, 900],  # a barline-like stroke
        [60, 1000, 140, 1060],
        [760, 60, 820, 1100],
        [450, 600, 452, 640],
    ],
    float,
)


def page() -> np.ndarray:
    img = np.full((H, W), 255, np.uint8)
    for x0, y0, x1, y1 in BOXES.astype(int):
        img[y0:y1, x0:x1] = 0
    for y in range(200, 1150, 37):  # thin lines to compare interpolation
        img[y : y + 2, 50:850] = 40
    return img


GEOMETRY = (
    Scale(9.0, 1.01),
    Rotate(1.7),
    Bend(-4.0),
    Perspective(0.003, -0.002),
    Translate(1.3, -2.2),
    Crop(3, 2, 4, 1),
)


def test_labels_match_the_library_map():
    geometry = Recipe((W, H), SPACE, GEOMETRY).geometry
    boxes, keep = scanaug.map_boxes(geometry, BOXES)
    assert keep.all()
    for b, ref in zip(BOXES, boxes, strict=True):
        corners = [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])]
        assert np.abs(np.array(geometry.map_box(corners)) - ref).max() <= 0.5


def test_image_matches_the_reference():
    """Tolerance: mean absolute difference at most 1 grey level, 99.9% of pixels within 24."""
    steps = GEOMETRY + (
        Exposure(1.05, -0.01, 1.1),
        Paper(0.95, 0.08),
        GaussianBlur(0.4),
        MotionBlur(0.2),
    )
    recipe = Recipe((W, H), SPACE, steps)
    fast = scanaug.apply(page(), recipe, 0)
    ref = np.asarray(apply_recipe(Image.fromarray(page()), recipe, 0))
    assert fast.shape == ref.shape
    diff = np.abs(fast.astype(int) - ref.astype(int))
    assert diff.mean() <= 1.0
    assert np.percentile(diff, 99.9) <= 24


def test_boxes_lie_on_the_moved_ink():
    recipe = Recipe((W, H), SPACE, GEOMETRY)
    img = scanaug.apply(page(), recipe, 0)
    boxes, _ = scanaug.map_boxes(recipe.geometry, BOXES)
    ink = img < 200
    for x0, y0, x1, y1 in boxes[:4]:  # the last is a 1 px stroke after scaling
        inside = ink[int(y0) : int(np.ceil(y1)), int(x0) : int(np.ceil(x1))]
        ys, xs = np.nonzero(inside)
        # the ink of the drawn block reaches the edges of its box within a pixel
        assert xs.min() <= 1.5 and ys.min() <= 1.5
        assert inside.shape[1] - xs.max() <= 2.5 and inside.shape[0] - ys.max() <= 2.5


def test_cut_boxes_are_dropped():
    geometry = Recipe((W, H), SPACE, (Translate(-850, 0),)).geometry
    boxes, keep = scanaug.map_boxes(geometry, BOXES)
    assert keep.tolist() == [False, False, False, False, False]
    geometry = Recipe((W, H), SPACE, (Translate(-780, 0),)).geometry
    boxes, keep = scanaug.map_boxes(geometry, BOXES)
    assert keep.tolist() == [False, False, False, True, False]
    assert boxes[3, 0] == 0  # clipped to the page


def test_draw_ranges_and_clean_share():
    damage = scanaug.ScanDamage(staff_space=(7.0, 12.0), p_clean=0.3)
    rng = np.random.default_rng(1)
    recipes = [damage.draw((W, H), SPACE, rng, max_staff_space=10.0) for _ in range(400)]
    targets = [next(s for s in r.steps if isinstance(s, Scale)).target_staff_space for r in recipes]
    assert 7.0 <= min(targets) and max(targets) <= 10.0
    clean = sum(len(r.steps) == 1 for r in recipes) / len(recipes)
    assert clean == pytest.approx(0.3, abs=0.07)
    for r in recipes:  # every step has a fast path
        scanaug.apply(np.full((60, 40), 255, np.uint8), Recipe((40, 60), 4.0, r.steps), 0)


def test_draw_on_page_never_cuts_a_box():
    damage = scanaug.ScanDamage(staff_space=(7.0, 12.0), p_clean=0.0)
    edge = np.array([[2.0, 2.0, 60.0, 30.0], [W - 40.0, H - 20.0, W - 1.0, H - 1.0]])
    rng = np.random.default_rng(3)
    for _ in range(50):
        recipe, _ = damage.draw_on_page((W, H), SPACE, edge, rng, max_staff_space=SPACE)
        assert scanaug.on_page(recipe.geometry, edge)
        _, keep = scanaug.map_boxes(recipe.geometry, edge)
        assert keep.all()


def test_version_ignores_clean_share_and_seed():
    a = scanaug.ScanDamage(p_clean=0.3, seed=0).version()
    assert a == scanaug.ScanDamage(p_clean=1.0, seed=5).version()
    assert a != scanaug.ScanDamage(staff_space=(7.0, 11.0)).version()
    assert len(a["code_sha256"]) == 64


def test_tiny_boxes_are_widened_not_dropped():
    geometry = Recipe((W, H), SPACE, (Scale(7.0),)).geometry
    tiny = np.array([[100.0, 100.0, 103.0, 101.0], [0.0, 0.0, 0.5, 0.5]])
    boxes, keep = scanaug.map_boxes(geometry, tiny)
    assert keep.all()
    assert (boxes[:, 2] - boxes[:, 0] >= 2.0 - 1e-9).all() and (
        boxes[:, 3] - boxes[:, 1] >= 2.0 - 1e-9
    ).all()
    assert boxes[1, 0] == 0 and boxes[1, 1] == 0  # widened onto the page
    assert (boxes[0, :2] + boxes[0, 2:]).tolist() == pytest.approx(
        (tiny[0, :2] + tiny[0, 2:]) * 7.0 / SPACE
    )


def test_no_binarisation_below_the_minimum_staff_space():
    from scorista.damage.pixels import Threshold

    rng = np.random.default_rng(2)
    small = scanaug.ScanDamage(staff_space=(7.0, 8.9), p_clean=0.0)
    assert not any(
        isinstance(s, Threshold) for _ in range(300) for s in small.draw((W, H), SPACE, rng).steps
    )
    large = scanaug.ScanDamage(staff_space=(9.5, 12.0), p_clean=0.0)
    assert any(
        isinstance(s, Threshold) for _ in range(300) for s in large.draw((W, H), SPACE, rng).steps
    )


def test_ink_kept():
    ref = np.full((20, 20), 255, np.uint8)
    ref[5:15, 10] = 0
    damaged = ref.copy()
    damaged[5:12, 10] = 255  # 7 of 10 ink pixels erased
    kept = scanaug.ink_kept(damaged, ref, [[8, 0, 12, 20], [0, 0, 5, 5]])
    assert kept[0] == pytest.approx(0.3) and np.isnan(kept[1])
