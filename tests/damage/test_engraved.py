"""The engraved-look steps: Warp through the single map (and never folding), the keyed print
steps, the ink margin rule for labels, and the two engraved presets."""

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
    Translate,
    Warp,
    apply_recipe,
    sample_recipe,
)
from scorista.damage.geometry import _Field, _transform, compile_geometry
from scorista.damage.pixels import region_step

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


def gap_shapes():
    """Four rectangles around a 30 x 30 px white gap (the case where several labels darken one
    pixel together), plus a 5 px dot."""
    return [
        ("block", (100, 70, 130, 160), ("rect", (100, 70, 130, 160))),
        ("block", (160, 70, 190, 160), ("rect", (160, 70, 190, 160))),
        ("block", (130, 70, 160, 100), ("rect", (130, 70, 160, 100))),
        ("block", (130, 130, 160, 160), ("rect", (130, 130, 160, 160))),
        ("dot", (250, 100, 255, 105), ("ellipse", (250, 100, 255, 105))),
    ]


def draw(items, size=SIZE):
    image = Image.new("L", size, 255)
    d = ImageDraw.Draw(image)
    for _, _, (kind, box) in items:
        if kind == "rect":
            d.rectangle((box[0], box[1], box[2] - 1, box[3] - 1), fill=0)
        elif kind == "ellipse":
            d.ellipse((box[0], box[1], box[2] - 1, box[3] - 1), fill=0)
        else:
            d.arc(box, 20, 160, fill=0, width=5)
    return image


def corners(box):
    x0, y0, x1, y1 = box
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def without_specks(recipe):
    steps = tuple(s for s in recipe.steps if not (isinstance(s, Blots) and s.value < 128))
    return Recipe(recipe.size, recipe.staff_space, steps)


def covered(recipe, items):
    """Output pixels inside some label's envelope."""
    w, h = recipe.geometry.size
    mask = np.zeros((h, w), bool)
    for _, box, _ in items:
        label = recipe.map_label(corners(box))
        if label is None:
            continue
        x0, y0, x1, y1 = label["envelope"]
        mask[int(y0) : int(np.ceil(y1)), int(x0) : int(np.ceil(x1))] = True
    return mask


# --- Warp ------------------------------------------------------------------------------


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


def test_fan_turns_rows_by_the_stated_angle():
    """Fan only: the slope of a line near the bottom minus that of a line near the top is the
    fan angle scaled by their distance as a share of the height."""
    size = (800, 600)
    image = Image.new("L", size, 255)
    d = ImageDraw.Draw(image)
    for y in (60, 540):
        d.line((20, y, 780, y), fill=0, width=2)
    fan = 0.6
    recipe = Recipe(size, SPACE, (Warp(fan),))
    ink = 255 - np.asarray(apply_recipe(image, recipe, 0)).astype(float)
    slopes = []
    for y0, y1 in ((30, 300), (300, 580)):
        band = ink[y0:y1]
        cols = np.arange(40, 760)
        centres = (np.arange(y0, y1) + 0.5) @ band[:, cols] / band[:, cols].sum(axis=0)
        slopes.append(np.polyfit(cols, centres, 1)[0])
    expected = np.tan(np.radians(fan)) * (540 - 60) / 600
    assert slopes[1] - slopes[0] == pytest.approx(expected, rel=0.05)


def test_warp_inverse_and_round_trip():
    recipe = Recipe(SIZE, SPACE, (Scale(20), Warp(-0.6, (3, 1, -2, 2)), Scale(25)))
    points = np.random.default_rng(1).uniform(0, 300, (50, 2))
    mapped = recipe.geometry.map_points(points)
    back = np.column_stack(_transform(recipe.geometry.inverse, *mapped.T))
    np.testing.assert_allclose(back, points, atol=1e-5)
    copy = Recipe.from_dict(json.loads(json.dumps(recipe.to_dict())))
    assert copy == recipe
    with pytest.raises(ValueError, match="pairs"):
        Warp(0.1, (1, 2, 3))


def test_folding_warp_rejected_and_inverse_must_converge():
    with pytest.raises(ValueError, match="folding"):
        compile_geometry((1280, 100), SPACE, [Warp(0, (0, 0, 0, 0, 30, 30))])
    field = _Field(1280, 100, Warp(0, (0, 0, 0, 0, 0, 0, 40, 40)), inverse=True)
    with pytest.raises(RuntimeError, match="converge"):
        x, y = np.meshgrid(np.linspace(0, 1280, 65), np.linspace(0, 100, 65))
        field(x, y)


@pytest.mark.parametrize("size", [(1280, 100), (1280, 400), (400, 1280), (2480, 3508)])
@pytest.mark.parametrize("preset", ["engraved_full", "engraved_low"])
def test_sampled_maps_never_fold(size, preset):
    """1 + d(dy)/dy stays positive over the whole canvas for many seeds (seed 275 folded a
    1280 x 100 strip before the bound), and the inverse returns every pixel to within 1e-4."""
    for seed in [275, *range(0, 400, 7)]:
        recipe = sample_recipe(preset, size, SPACE, seed)
        warp = next(s for s in recipe.steps if isinstance(s, Warp))
        canvas = next(s for s in recipe.steps if isinstance(s, Scale))
        w = max(1, round(size[0] * canvas.target_staff_space / SPACE * canvas.aspect))
        h = max(1, round(size[1] * canvas.target_staff_space / SPACE))
        assert warp.slope_bound(w, h) <= ENGRAVED["warp_slope"] + 1e-9
        field = _Field(w, h, warp)
        x, y = np.meshgrid(np.linspace(0, w, 129), np.linspace(0, h, 129))
        d = 0.25
        jac = 1 + (field.dy(x, y + d) - field.dy(x, y - d)) / (2 * d)
        assert jac.min() > 0.5, (seed, jac.min())
        out = recipe.geometry.map_points(np.column_stack((x.ravel(), y.ravel())))
        back = np.column_stack(_transform(recipe.geometry.inverse, *out.T))
        assert np.abs(back - np.column_stack((x.ravel(), y.ravel()))).max() < 1e-4


# --- print steps -------------------------------------------------------------------------


def test_print_steps():
    image = draw(shapes())
    clean = np.asarray(image)
    grow = np.asarray(apply_recipe(image, Recipe(SIZE, SPACE, (Spread(2.5, 0.6),)), 3))
    thin = np.asarray(apply_recipe(image, Recipe(SIZE, SPACE, (Spread(-1.5, 1.0),)), 3))
    assert (grow <= clean).all() and (grow < 128).sum() > (clean < 128).sum()
    assert (thin >= clean).all() and (thin < 128).sum() < (clean < 128).sum()
    patchy = np.asarray(apply_recipe(image, Recipe(SIZE, SPACE, (Spread(2.5, 1, 0.4, 20),)), 3))
    changed, full = (patchy != clean).sum(), (grow != clean).sum()
    assert (patchy <= clean).all() and 0 < changed < full
    holes = np.asarray(apply_recipe(image, Recipe(SIZE, SPACE, (Blots(40000, 2, 255),)), 3))
    assert (holes >= clean).all() and (holes != clean).any()
    specks = np.asarray(apply_recipe(image, Recipe(SIZE, SPACE, (Blots(4000, 2, 0),)), 3))
    assert (specks <= clean).all() and (specks != clean).any()
    # FieldNoise with three sigma below the distance from the threshold to white and black
    # flips no pixel away from an edge: only pixels next to clean ink change.
    steps = (GaussianBlur(1.5), FieldNoise(15, 3), Threshold(170))
    out = np.asarray(apply_recipe(image, Recipe(SIZE, SPACE, steps), 3))
    assert set(np.unique(out)) <= {0, 255}
    near = np.asarray(image.filter(ImageFilter.MinFilter(9))) < 255
    assert ((out < 128) <= near).all()


@pytest.mark.parametrize(
    "step",
    [FieldNoise(12, 3), Spread(2.5, 0.6), Spread(2, 1, 0.5, 15), Blots(20000, 2, 255)],
    ids=["noise", "spread", "patchy", "holes"],
)
def test_keyed_steps_are_positional(step):
    """A window of a page, processed with its true origin, equals that window of the page."""
    pixels = np.asarray(draw(shapes()))
    whole = region_step(pixels, step, 99)
    x0, y0, x1, y1 = 90, 40, 330, 230
    pad = 12
    window = pixels[y0 - pad : y1 + pad, x0 - pad : x1 + pad]
    part = region_step(window, step, 99, (x0 - pad, y0 - pad))[pad:-pad, pad:-pad]
    np.testing.assert_array_equal(part, whole[y0:y1, x0:x1])


def test_contrast_keeps_ink():
    grey = Image.fromarray(np.arange(256, dtype=np.uint8).reshape(16, 16))
    out = np.asarray(apply_recipe(grey, Recipe(grey.size, 8, (Exposure(1.6),)), 0))
    np.testing.assert_array_equal(out < 128, np.asarray(grey) < 128)


# --- the label rule ------------------------------------------------------------------------


@pytest.mark.parametrize("preset", ["engraved_full", "engraved_low"])
@pytest.mark.parametrize("seed", range(6))
def test_each_label_envelope_holds_its_ink(preset, seed):
    """Each shape damaged alone with the same recipe and seed (the same noise field): all its
    damaged ink (darker than 128) lies inside its envelope."""
    recipe = without_specks(sample_recipe(preset, SIZE, SPACE, seed))
    margin = recipe.ink_margin
    space_out = SPACE * recipe.geometry.scale_xy[1]
    assert 0 < margin <= 0.5 * space_out  # finite, and below half a staff space
    worst = 0.0
    for item in shapes():
        ink = np.asarray(apply_recipe(draw([item]), recipe, seed)) < 128
        label = recipe.map_label(corners(item[1]))
        ys, xs = np.nonzero(ink)
        if not len(xs):
            continue
        x0, y0, x1, y1 = label["box"]
        excess = max(x0 - xs.min(), y0 - ys.min(), xs.max() + 1 - x1, ys.max() + 1 - y1, 0)
        worst = max(worst, excess)
        assert excess <= margin, (item[0], excess, margin)
    print(f"{preset} seed {seed}: margin {margin:.2f} px, worst excess {worst:.2f} px")


@pytest.mark.parametrize("preset", ["engraved_full", "engraved_low"])
def test_neighbours_darkening_a_gap_stay_covered(preset):
    """Every black pixel of four blocks around a white gap lies in some envelope, for many
    seeds, with specks removed (the case that escaped the earlier half-plane bound)."""
    items = gap_shapes()
    image = draw(items)
    for seed in range(40):
        recipe = without_specks(sample_recipe(preset, SIZE, SPACE, seed))
        ink = np.asarray(apply_recipe(image, recipe, seed)) < 128
        assert not (ink & ~covered(recipe, items)).any(), seed


def test_ink_outside_every_envelope_is_specks():
    """With specks on, ink outside every envelope exists only where specks were drawn: the
    same recipe without them leaves those pixels white."""
    items = shapes() + gap_shapes()
    image = draw(items, (420, 300))
    found = 0
    for seed in range(12):
        recipe = sample_recipe("engraved_full", SIZE, SPACE, seed)
        steps = tuple(
            Blots(s.per_mpx * 200, s.radius, 0) if isinstance(s, Blots) and s.value < 128 else s
            for s in recipe.steps
        )
        recipe = Recipe(recipe.size, recipe.staff_space, steps)
        outside = (np.asarray(apply_recipe(image, recipe, seed)) < 128) & ~covered(recipe, items)
        bare = np.asarray(apply_recipe(image, without_specks(recipe), seed)) < 128
        assert not (outside & bare).any()
        found += outside.sum()
    assert found > 0  # specks did land outside the envelopes


def test_partial_and_lost_labels():
    recipe = Recipe((100, 100), 12, (Translate(-20, 0),))
    inside = recipe.map_label(corners((40, 10, 60, 30)))
    assert inside["box"] == pytest.approx((20, 10, 40, 30)) and not inside["cut"]
    partial = recipe.map_label(corners((10, 10, 40, 30)))
    assert partial["box"] == pytest.approx((0, 10, 20, 30)) and partial["cut"]
    assert recipe.map_label(corners((0, 10, 15, 30))) is None


# --- presets ------------------------------------------------------------------------------


@pytest.mark.parametrize("preset", ["engraved_full", "engraved_low"])
def test_presets_sample_within_ranges(preset):
    r = ENGRAVED
    for seed in range(40):
        recipe = sample_recipe(preset, SIZE, SPACE, seed)
        steps = recipe.steps
        lo, hi = ENGRAVED_TARGET[preset]
        scale = next(s for s in steps if isinstance(s, Scale))
        assert lo <= scale.target_staff_space <= hi
        blur, noise, level, spread, thin = steps[:5]
        assert r["blur"][0] <= blur.sigma / SPACE <= r["blur"][1]
        assert r["noise"][0] <= noise.sigma <= r["noise"][1]
        assert r["noise_scale"][0] <= noise.scale / SPACE <= r["noise_scale"][1]
        assert level.level <= r["level"][1] and level.level + 3 * noise.sigma <= 230
        assert r["spread"][0] <= spread.radius / SPACE <= r["spread"][1]
        assert r["spread_patch"][0] <= spread.patch <= r["spread_patch"][1]
        assert r["thin"][0] <= -thin.radius / SPACE <= r["thin"][1]
        warp = next(s for s in steps if isinstance(s, Warp))
        assert abs(warp.fan) <= r["fan"][1] and len(warp.bends) == 2 * r["bend_modes"]
        assert np.isfinite(recipe.ink_margin)
        assert (steps[-1] == Threshold(128)) == (preset == "engraved_full")
        if preset == "engraved_low":
            assert r["contrast"][0] <= steps[-1].contrast <= r["contrast"][1]
            assert (steps[-1].brightness, steps[-1].gamma) == (0, 1)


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
