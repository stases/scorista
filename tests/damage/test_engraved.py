"""The engraved-look steps: Warp through the single map, print-stage pixel steps, the ink
margin rule for labels, and the two engraved presets."""

import json

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from scorista.damage import (
    ENGRAVED,
    ENGRAVED_TARGET,
    Blots,
    Exposure,
    FieldNoise,
    GaussianBlur,
    Recipe,
    Scale,
    Spread,
    Threshold,
    Warp,
    apply_recipe,
    sample_recipe,
)

SPACE = 30.0
SIZE = (420, 300)


def shapes():
    """Label shapes of a small engraved-looking page: (kind, box, draw) in clean pixels."""
    out = []
    for i in range(5):  # staff lines 0.1 space thick, one space apart
        y = 60 + i * SPACE
        out.append(("line", (20, y - 1.5, 400, y + 1.5), ("rect", (20, y - 1.5, 400, y + 1.5))))
    # beam 0.5 spaces thick whose lower edge is 0.15 spaces above a line (the gap a scan closes)
    out.append(("beam", (100, 70.5, 220, 85.5), ("rect", (100, 70.5, 220, 85.5))))
    out.append(("stem", (100, 70.5, 103, 190), ("rect", (100, 70.5, 103, 190))))
    out.append(("stem", (217, 70.5, 220, 190), ("rect", (217, 70.5, 220, 190))))
    for cx in (85, 202):  # noteheads touching their stems
        box = (cx - 18, 175, cx + 18, 205)
        out.append(("head", box, ("ellipse", box)))
    out.append(("barline", (300, 58, 305, 182), ("rect", (300, 58, 305, 182))))
    out.append(("slur", (110, 215, 290, 245), ("arc", (110, 185, 290, 245))))
    return out


def draw(items):
    image = Image.new("L", SIZE, 255)
    d = ImageDraw.Draw(image)
    for _, _, (kind, box) in items:
        if kind == "rect":
            d.rectangle(box, fill=0)
        elif kind == "ellipse":
            d.ellipse(box, fill=0)
        else:
            d.arc(box, 20, 160, fill=0, width=5)
    return image


def corners(box):
    x0, y0, x1, y1 = box
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def without_specks(recipe):
    steps = tuple(s for s in recipe.steps if not (isinstance(s, Blots) and s.value < 128))
    return Recipe(recipe.size, recipe.staff_space, steps)


def test_warp_moves_ink_with_the_map():
    image = Image.new("L", SIZE, 255)
    ImageDraw.Draw(image).line((10, 150, 410, 150), fill=0)
    recipe = Recipe(SIZE, SPACE, (Warp(0.8, (6, -4, 3, 2, -2, 1)),))
    line = recipe.geometry.map_polyline([(10.5, 150.5), (410.5, 150.5)])
    ink = 255 - np.asarray(apply_recipe(image, recipe, 0)).astype(float)
    cols = np.arange(int(line[0, 0]) + 1, int(line[-1, 0]))
    centres = ((np.arange(ink.shape[0]) + 0.5) @ ink[:, cols]) / ink[:, cols].sum(axis=0)
    error = np.max(np.abs(centres - np.interp(cols + 0.5, *line.T)))
    assert np.ptp(line[:, 1]) > 3  # the warp does bend the line
    assert error <= 0.5


def test_warp_inverse_and_round_trip():
    recipe = Recipe(SIZE, SPACE, (Scale(20), Warp(-0.6, (3, 1, -2, 2)), Scale(25)))
    points = np.random.default_rng(1).uniform(0, 300, (50, 2))
    mapped = recipe.geometry.map_points(points)
    # resample uses the inverse ops: carry the mapped points back through them
    from scorista.damage.geometry import _transform

    back = np.column_stack(_transform(recipe.geometry.inverse, *mapped.T))
    np.testing.assert_allclose(back, points, atol=1e-6)
    copy = Recipe.from_dict(json.loads(json.dumps(recipe.to_dict())))
    assert copy == recipe
    with pytest.raises(ValueError, match="pairs"):
        Warp(0.1, (1, 2, 3))


def test_contrast_keeps_ink():
    grey = Image.fromarray(np.arange(256, dtype=np.uint8).reshape(16, 16))
    out = np.asarray(apply_recipe(grey, Recipe(grey.size, 8, (Exposure(1.6),)), 0))
    np.testing.assert_array_equal(out < 128, np.asarray(grey) < 128)


def test_print_steps():
    image = draw(shapes())
    clean = np.asarray(image)
    grow = np.asarray(apply_recipe(image, Recipe(SIZE, SPACE, (Spread(2.5, 0.6),)), 3))
    thin = np.asarray(apply_recipe(image, Recipe(SIZE, SPACE, (Spread(-1.5, 1.0),)), 3))
    assert (grow <= clean).all() and (grow < 128).sum() > (clean < 128).sum()
    assert (thin >= clean).all() and (thin < 128).sum() < (clean < 128).sum()
    holes = np.asarray(apply_recipe(image, Recipe(SIZE, SPACE, (Blots(4000, 2, 255),)), 3))
    assert (holes >= clean).all() and (holes != clean).any()
    specks = np.asarray(apply_recipe(image, Recipe(SIZE, SPACE, (Blots(400, 2, 0),)), 3))
    assert (specks <= clean).all() and (specks != clean).any()
    # FieldNoise below a sixth of the distance from the threshold to white and black flips no
    # pixel away from an edge: only pixels next to clean ink change.
    steps = (GaussianBlur(1.5), FieldNoise(15, 3), Threshold(170))
    out = np.asarray(apply_recipe(image, Recipe(SIZE, SPACE, steps), 3))
    assert set(np.unique(out)) <= {0, 255}
    near = np.asarray(image.filter(ImageFilter.MinFilter(9))) < 255
    assert ((out < 128) <= near).all()


@pytest.mark.parametrize("preset", ["engraved_full", "engraved_low"])
@pytest.mark.parametrize("seed", range(6))
def test_labels_enclose_ink(preset, seed):
    """Rule: a label box is its clean box carried by the map and grown by recipe.ink_margin.
    Each shape is damaged alone with the same recipe and seed (the same noise field), and all
    of its damaged ink (darker than 128) must lie inside its grown box."""
    items = shapes()
    recipe = without_specks(sample_recipe(preset, SIZE, SPACE, seed))
    margin = recipe.ink_margin
    space_out = SPACE * recipe.geometry.scale_xy[1]
    assert 0 < margin <= max(0.25 * space_out, 3)  # the bound is finite and small
    worst = 0.0
    for kind, box, shape in items:
        ink = np.asarray(apply_recipe(draw([(kind, box, shape)]), recipe, seed)) < 128
        mapped = recipe.geometry.map_box(corners(box))
        assert mapped is not None
        ys, xs = np.nonzero(ink)
        if not len(xs):
            continue
        x0, y0, x1, y1 = mapped
        excess = max(x0 - xs.min(), y0 - ys.min(), xs.max() + 1 - x1, ys.max() + 1 - y1, 0)
        worst = max(worst, excess)
        assert excess <= margin, (kind, excess, margin)
    print(f"{preset} seed {seed}: margin {margin:.2f} px, worst excess {worst:.2f} px")


@pytest.mark.parametrize("preset", ["engraved_full", "engraved_low"])
def test_presets_sample_within_ranges(preset):
    r = ENGRAVED
    for seed in range(40):
        recipe = sample_recipe(preset, SIZE, SPACE, seed)
        steps = {type(s).__name__: s for s in recipe.steps}
        lo, hi = ENGRAVED_TARGET[preset]
        assert lo <= steps["Scale"].target_staff_space <= hi
        assert r["blur"][0] <= steps["GaussianBlur"].sigma / SPACE <= r["blur"][1]
        noise = steps["FieldNoise"]
        assert r["noise"][0] <= noise.sigma <= r["noise"][1]
        assert r["noise_scale"][0] <= noise.scale / SPACE <= r["noise_scale"][1]
        level = recipe.steps[2].level
        assert level <= r["level"][1] and level + 3 * noise.sigma <= 230
        assert r["spread"][0] <= steps["Spread"].radius / SPACE <= r["spread"][1]
        warp = steps["Warp"]
        assert r["fan"][0] <= abs(warp.fan) <= r["fan"][1]
        assert len(warp.bends) == 2 * r["bend_modes"]
        assert r["skew"][0] <= steps["Rotate"].degrees <= r["skew"][1]
        assert np.isfinite(recipe.ink_margin)
        assert (recipe.steps[-1] == Threshold(128)) == (preset == "engraved_full")
        if preset == "engraved_low":
            last = recipe.steps[-1]
            assert r["contrast"][0] <= last.contrast <= r["contrast"][1]
            assert (last.brightness, last.gamma) == (0, 1)


@pytest.mark.parametrize("preset", ["engraved_full", "engraved_low"])
def test_preset_replay_and_tones(preset):
    image = draw(shapes())
    recipe = sample_recipe(preset, SIZE, SPACE, np.random.default_rng(7))
    assert recipe == sample_recipe(preset, SIZE, SPACE, 7)
    copy = Recipe.from_dict(json.loads(json.dumps(recipe.to_dict())))
    assert copy == recipe and copy.ink_margin == recipe.ink_margin
    out = apply_recipe(image, recipe, 11)
    assert out.tobytes() == apply_recipe(image, copy, 11).tobytes()
    assert out.tobytes() != apply_recipe(image, copy, 12).tobytes()
    tones = np.unique(np.asarray(out))
    if preset == "engraved_full":
        assert set(tones) <= {0, 255}
    else:
        assert len(tones) > 50  # the bilevel print reduced to grey
