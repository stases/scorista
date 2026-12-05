"""The inked presets and their three steps (regional inking, joint fill, edge bumps): what each
step does to ink, that the ink margin bounds it, that a region equals that window of the page,
that labels do not move, and that the sampled strengths stay in the study's ranges."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw

from scorista.damage import (
    INKED,
    INKED_BASE,
    Blots,
    EdgeBumps,
    GaussianBlur,
    JointFill,
    Recipe,
    RegionalInk,
    Spread,
    apply_fast,
    apply_recipe,
    sample_recipe,
)
from scorista.damage.pixels import region_step, smooth_noise, support

SPACE = 30.0
SIZE = (420, 300)
PRESETS = list(INKED_BASE)
NEW = (RegionalInk, JointFill, EdgeBumps)


def shapes():
    """(box, kind, drawn box) in clean pixels: a staff, a beamed pair with stems and heads, two
    parallel beams far from any stem, a barline, a slur, a dot, and four blocks around a gap."""
    items = [((20, y - 3, 400, y + 3), "rect") for y in range(30, 160, 30)]
    items += [
        ((100, 38, 220, 51), "rect"),  # beam, 0.2 spaces above the second line
        ((100, 38, 104, 165), "rect"),  # stems
        ((216, 38, 220, 165), "rect"),
        ((67, 150, 103, 180), "ellipse"),  # heads on their stems
        ((183, 150, 219, 180), "ellipse"),
        ((300, 25, 306, 155), "rect"),  # barline
        ((250, 200, 400, 215), "rect"),  # two beams 0.3 spaces apart, no stem near
        ((250, 224, 400, 239), "rect"),
        ((60, 200, 220, 260), "arc"),
        ((240, 270, 246, 276), "ellipse"),  # dot
        ((20, 190, 40, 290), "rect"),  # four blocks around a 20 px gap
        ((60, 190, 80, 290), "rect"),
        ((40, 190, 60, 230), "rect"),
        ((40, 250, 60, 290), "rect"),
    ]
    return items


def draw(items, size=SIZE):
    image = Image.new("L", size, 255)
    d = ImageDraw.Draw(image)
    for (x0, y0, x1, y1), kind in items:
        if kind == "rect":
            d.rectangle((x0, y0, x1 - 1, y1 - 1), fill=0)
        elif kind == "ellipse":
            d.ellipse((x0, y0, x1 - 1, y1 - 1), fill=0)
        else:
            d.arc((x0, y0 - 30, x1, y1), 20, 160, fill=0, width=5)
    return image


def corners(box):
    x0, y0, x1, y1 = box
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def all_on(preset, count, size=SIZE, space=SPACE):
    """The first `count` seeds whose sampled recipe holds all three new steps."""
    seeds = []
    for seed in range(1000):
        steps = sample_recipe(preset, size, space, seed).steps
        if all(any(isinstance(s, t) for s in steps) for t in NEW):
            seeds.append(seed)
            if len(seeds) == count:
                return seeds
    raise AssertionError("too few seeds with all three steps")


def without(recipe, kinds):
    steps = tuple(s for s in recipe.steps if not isinstance(s, kinds))
    return Recipe(recipe.size, recipe.staff_space, steps)


def without_specks(recipe):
    steps = tuple(s for s in recipe.steps if not (isinstance(s, Blots) and s.value < 128))
    return Recipe(recipe.size, recipe.staff_space, steps)


def ink_of(pixels):
    return np.asarray(pixels) < 128


def distance_to(ink):
    """Euclidean distance of every pixel to the nearest ink pixel."""
    return cv2.distanceTransform((~ink).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)


# --- the steps alone ------------------------------------------------------------------------


def test_regional_ink_keeps_paper_and_varies_darkness():
    grey = np.tile(np.linspace(0, 255, SIZE[0]).astype(np.uint8), (SIZE[1], 1))
    grey[:, :20] = 255
    out = region_step(grey, RegionalInk(0.5, 40), 5)
    assert (out[grey == 255] == 255).all()
    lighter, darker = (out > grey).mean(), (out < grey).mean()
    assert lighter > 0.1 and darker > 0.1  # pale regions and heavy regions
    z = smooth_noise(5, 0, 0, 2000, 2000, 40)
    assert np.abs(z).max() <= 3 and 0.7 < z.std() < 1.3


def test_joint_fill_fills_junctions_only_and_within_its_radius():
    image = np.asarray(draw(shapes()))
    radius = 0.25 * SPACE
    out = region_step(image, JointFill(radius, 1.0, 30, SPACE), 3)
    before, after = ink_of(image), ink_of(out)
    added = after & ~before
    assert (out <= image).all() and added.sum() > 20
    assert distance_to(before)[added].max() <= radius
    # corners of the beam with its stems are filled; the two parallel beams stay apart
    assert added[51:57, 104:112].any()
    assert not after[215:224, 250:400].any()


def dot_page(gap):
    """A beam on a stem whose head ends `gap` px above a staccato dot (0.37 spaces across)
    under the stem. Without the dot rule joint fill joined them: alone at a 2 px gap, and after
    the preset's print stage at a 6 px clean gap (21 of 30 draws in the review)."""
    return draw(
        [
            ((100, 40, 220, 52), "rect"),  # beam
            ((100, 40, 104, 160), "rect"),  # stem, into the head
            ((68, 145, 104, 170), "ellipse"),  # head
            ((96, 170 + gap, 107, 181 + gap), "ellipse"),  # dot
        ]
    )


def dot_apart(ink, gap):
    labels = components(ink)
    return labels[175 + gap, 101] != labels[160, 90]


def components(ink):
    return cv2.connectedComponents(ink.astype(np.uint8), connectivity=8)[1]


def test_joint_fill_keeps_dots_apart_and_still_fills_corners():
    for gap in (2, 6):
        image = np.asarray(dot_page(gap))
        for radius in (0.15 * SPACE, 0.25 * SPACE):
            out = region_step(image, JointFill(radius, 1.0, 30, SPACE), 3)
            before, after = ink_of(image), ink_of(out)
            assert dot_apart(after, gap)
            assert (after & ~before)[52:58, 104:110].any()  # the beam and stem corner fills


def test_preset_joint_fill_keeps_dots_apart():
    """The preset's print stage up to joint fill, then with it (same keys): a dot still apart
    before joint fill is still apart after it."""
    image = dot_page(6)
    checked = 0
    for seed in range(40):
        steps = sample_recipe("engraved_inked_full", SIZE, SPACE, seed).steps
        k = next((i for i, s in enumerate(steps) if isinstance(s, JointFill)), None)
        if k is None:
            continue
        before = ink_of(apply_recipe(image, Recipe(SIZE, SPACE, steps[:k]), seed))
        if not dot_apart(before, 6):
            continue
        checked += 1
        after = ink_of(apply_recipe(image, Recipe(SIZE, SPACE, steps[: k + 1]), seed))
        assert dot_apart(after, 6), seed
    assert checked >= 10


def test_joint_fill_keep():
    image = np.asarray(dot_page(6))
    none = region_step(image, JointFill(7.5, 0.0, 30, SPACE), 3)
    np.testing.assert_array_equal(none, image)
    full = region_step(image, JointFill(7.5, 1.0, 30, SPACE), 3)
    assert (ink_of(full) & ~ink_of(image))[52:58, 104:110].any()
    some = region_step(image, JointFill(7.5, 0.5, 30, SPACE), 3)
    assert (full <= some).all() and (some <= image).all()


def test_edge_bumps_move_edges_by_less_than_three_sigma():
    image = np.asarray(draw(shapes()))
    sigma = 0.025 * SPACE
    out = region_step(image, EdgeBumps(sigma, 3), 4)
    before, after = ink_of(image), ink_of(out)
    assert set(np.unique(out)) <= {0, 255}
    assert (after & ~before).any() and (before & ~after).any()
    assert distance_to(before)[after & ~before].max() < 3 * sigma
    inside = cv2.distanceTransform(before.astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    assert inside[before & ~after].max() < 3 * sigma


def test_edge_bumps_limits():
    """Below 1/3 px of sigma no edge can move (a bilevel page comes back as it was); above about
    6 px the step refuses rather than overflow its counts."""
    image = np.asarray(draw(shapes()))
    np.testing.assert_array_equal(region_step(image, EdgeBumps(0.3, 3), 4), image)
    with pytest.raises(ValueError, match="too large"):
        region_step(image, EdgeBumps(7, 20), 4)


@pytest.mark.parametrize(
    "step",
    [RegionalInk(0.4, 120), RegionalInk(0.3, 2.5), JointFill(6, 0.7, 25, SPACE), EdgeBumps(0.6, 3)],
    ids=["regional", "regional-fine", "joint", "bumps"],
)
def test_keyed_steps_are_positional(step):
    """A window of a page, processed with its true origin and the step's padding, equals that
    window of the page."""
    pixels = np.asarray(draw(shapes()))
    whole = region_step(pixels, step, 99)
    pad = support(step)
    x0, y0, x1, y1 = 130, 70, 330, 230
    sx0, sy0 = max(0, x0 - pad), max(0, y0 - pad)
    window = pixels[sy0 : y1 + pad, sx0 : x1 + pad]
    part = region_step(window, step, 99, (sx0, sy0))
    np.testing.assert_array_equal(
        part[y0 - sy0 : y1 - sy0, x0 - sx0 : x1 - sx0], whole[y0:y1, x0:x1]
    )


def test_margin_rules():
    joint, bumps = JointFill(6.5, 1, 20, SPACE), EdgeBumps(0.6, 3)
    assert Recipe(SIZE, SPACE, (joint,)).ink_margin == pytest.approx(1 + 6.5)
    assert Recipe(SIZE, SPACE, (bumps,)).ink_margin == pytest.approx(1 + 1.8)
    assert Recipe(SIZE, SPACE, (RegionalInk(0.5, 90),)).ink_margin == 1
    for step in (joint, bumps, RegionalInk(0.5, 90)):  # after a pending blur: not bounded
        assert Recipe(SIZE, SPACE, (GaussianBlur(1), step)).ink_margin == float("inf")


# --- the presets ----------------------------------------------------------------------------


@pytest.mark.parametrize("preset", PRESETS)
def test_inked_is_the_engraved_recipe_plus_the_steps(preset):
    """Same seed, same base recipe; each step on a page with the study's probability."""
    counts = np.zeros(3)
    n = 400
    for seed in range(n):
        recipe = sample_recipe(preset, SIZE, SPACE, seed)
        assert without(recipe, NEW) == sample_recipe(INKED_BASE[preset], SIZE, SPACE, seed)
        counts += [any(isinstance(s, t) for s in recipe.steps) for t in NEW]
    for k, p in zip(counts, (INKED["regional"], INKED["joint"], INKED["bumps"]), strict=True):
        assert abs(k - n * p) <= 4 * np.sqrt(n * p * (1 - p)), (k, p)


@pytest.mark.parametrize("preset", PRESETS)
def test_strengths_stay_in_the_study_ranges(preset):
    r = INKED
    for seed in range(300):
        steps = sample_recipe(preset, SIZE, SPACE, seed).steps
        thin = max(i for i, s in enumerate(steps) if isinstance(s, Spread))
        blots = min(i for i, s in enumerate(steps) if isinstance(s, Blots))
        for i, s in enumerate(steps):
            match s:
                case RegionalInk(sigma, scale):
                    assert i == 0
                    assert r["regional_sigma"][0] <= sigma <= r["regional_sigma"][1] <= 0.35
                    assert r["regional_scale"][0] <= scale / SPACE <= r["regional_scale"][1]
                case JointFill(radius, keep, patch, space):
                    assert thin < i < blots and space == SPACE
                    assert r["joint_radius"][0] <= radius / SPACE <= r["joint_radius"][1]
                    assert r["joint_keep"][0] <= keep <= r["joint_keep"][1]
                    assert r["joint_patch"][0] <= patch / SPACE <= r["joint_patch"][1]
                case EdgeBumps(sigma, scale):
                    assert thin < i < blots
                    assert 0.01 <= sigma / SPACE <= 0.025  # the full strength broke the reader
                    assert r["bumps_scale"][0] <= scale / SPACE <= r["bumps_scale"][1]
    assert r["bumps_sigma"] == (0.01, 0.025)


@pytest.mark.parametrize("preset", PRESETS)
def test_replay_and_labels(preset):
    image = draw(shapes())
    seed = all_on(preset, 1)[0]
    recipe = sample_recipe(preset, SIZE, SPACE, np.random.default_rng(seed))
    assert recipe == sample_recipe(preset, SIZE, SPACE, seed)
    copy = Recipe.from_dict(json.loads(json.dumps(recipe.to_dict())))
    assert copy == recipe and copy.ink_margin == recipe.ink_margin
    out = apply_recipe(image, recipe, 11).tobytes()
    assert out == apply_recipe(image, copy, 11).tobytes()
    assert out != apply_recipe(image, copy, 12).tobytes()
    assert apply_fast(image, recipe, 11).tobytes() == apply_fast(image, copy, 11).tobytes()
    # the steps change pixels only: every label maps to the same box as without them
    base = without(recipe, NEW)
    assert base.geometry.size == recipe.geometry.size
    assert apply_recipe(image, base, 11).tobytes() != out
    for box, _ in shapes():
        a, b = recipe.map_label(corners(box)), base.map_label(corners(box))
        assert a["box"] == b["box"] and a["cut"] == b["cut"]


@pytest.mark.parametrize("preset", PRESETS)
def test_each_label_envelope_holds_its_ink(preset):
    """Each shape damaged alone with the same recipe and seed: all its ink lies inside its
    envelope, on seeds where all three steps are on."""
    for seed in all_on(preset, 6):
        recipe = without_specks(sample_recipe(preset, SIZE, SPACE, seed))
        margin = recipe.ink_margin
        # the engraved margin (0.2-0.43 sp) plus joint fill and edge bumps (up to 0.33 sp)
        assert 0 < margin <= 0.8 * SPACE * recipe.geometry.scale_xy[1]
        for item in shapes():
            ink = ink_of(apply_recipe(draw([item]), recipe, seed))
            ys, xs = np.nonzero(ink)
            if not len(xs):
                continue
            x0, y0, x1, y1 = recipe.map_label(corners(item[0]))["box"]
            excess = max(x0 - xs.min(), y0 - ys.min(), xs.max() + 1 - x1, ys.max() + 1 - y1, 0)
            assert excess <= margin, (seed, item, excess, margin)


def covered(recipe, boxes):
    w, h = recipe.geometry.size
    mask = np.zeros((h, w), bool)
    for box in boxes:
        label = recipe.map_label(corners(box))
        if label is not None:
            x0, y0, x1, y1 = label["envelope"]
            mask[int(y0) : int(np.ceil(y1)), int(x0) : int(np.ceil(x1))] = True
    return mask


@pytest.mark.parametrize("preset", PRESETS)
def test_all_ink_inside_some_envelope(preset):
    """Every black pixel of the whole drawing (shapes meeting, a closed gap) lies in some
    envelope, over many seeds with all steps on, and with every step at its strongest."""
    items = shapes()
    image = draw(items)
    boxes = [box for box, _ in items]
    recipes = [(s, sample_recipe(preset, SIZE, SPACE, s)) for s in all_on(preset, 20)]
    r = INKED
    strongest = [
        RegionalInk(r["regional_sigma"][1], r["regional_scale"][0] * SPACE),
        JointFill(r["joint_radius"][1] * SPACE, 1.0, SPACE, SPACE),
        EdgeBumps(r["bumps_sigma"][1] * SPACE, r["bumps_scale"][0] * SPACE),
    ]
    for seed, recipe in recipes[:5]:
        steps = tuple(
            next((t for t in strongest if isinstance(s, type(t))), s) for s in recipe.steps
        )
        recipes.append((seed, Recipe(SIZE, SPACE, steps)))
    for seed, recipe in recipes:
        recipe = without_specks(recipe)
        ink = ink_of(apply_recipe(image, recipe, seed))
        assert not (ink & ~covered(recipe, boxes)).any(), seed


@pytest.mark.parametrize("preset", PRESETS)
def test_fast_path_matches_and_regions_are_windows(preset):
    """The tolerance of tests/damage/test_fast.py, and a region equals that window exactly."""
    size = (600, 800)
    image = draw(shapes(), size)
    for seed in all_on(preset, 3, size, 21):
        recipe = sample_recipe(preset, size, 21, seed)
        ref = np.asarray(apply_recipe(image, recipe, seed)).astype(int)
        whole = np.asarray(apply_fast(image, recipe, seed))
        fast = whole.astype(int)
        flips = ((ref < 128) != (fast < 128)).sum() / max((ref < 128).sum(), 1)
        diff = np.abs(ref - fast)
        if preset == "engraved_inked_full":
            assert flips <= 0.002, flips
        else:
            assert diff.max() <= 16 and diff.mean() <= 0.5 and flips <= 0.02
        w, h = recipe.geometry.size
        for x0, y0, x1, y1 in ((0, 0, w, h // 3), (w // 5, h // 4, w - 3, h // 2 + 7)):
            part = np.asarray(apply_fast(image, recipe, seed, (x0, y0, x1, y1)))
            np.testing.assert_array_equal(part, whole[y0:y1, x0:x1])


@pytest.mark.parametrize("preset", ["engraved_full", "engraved_low", *PRESETS])
def test_single_pixel_regions(preset):
    """1 x 1 regions at corners, edges and inside equal that pixel of the page (OpenCV reads a
    1 x 1 array as a scalar, which once gave 4 x 1 results or errors)."""
    size = (600, 800)
    image = draw(shapes(), size)
    for seed in all_on("engraved_inked_full", 2, size, 21):
        recipe = sample_recipe(preset, size, 21, seed)
        whole = np.asarray(apply_fast(image, recipe, seed))
        w, h = recipe.geometry.size
        for x, y in ((0, 0), (w - 1, h - 1), (0, h // 2), (w // 2, 0), (w // 2, h // 3)):
            part = np.asarray(apply_fast(image, recipe, seed, (x, y, x + 1, y + 1)))
            assert part.shape == (1, 1) and part.tobytes() == whole[y : y + 1, x : x + 1].tobytes()
    for step in (RegionalInk(0.3, 50), JointFill(5, 0.7, 20, SPACE), EdgeBumps(0.6, 3)):
        for value in (0, 255):
            out = region_step(np.full((1, 1), value, np.uint8), step, 1)
            assert out.shape == (1, 1)


@pytest.mark.parametrize("preset", PRESETS)
def test_rendered_page_ink_inside_envelopes(preset):
    """On the rendered stress page, every damaged ink pixel other than specks lies in the
    envelope of a symbol label or of one staff line (as tests/damage/test_page.py)."""
    from scorista.generator import render, svglabels

    path = Path(__file__).parents[1] / "data" / "stress.mei"
    tk = render.load(render.make_toolkit("Leipzig", {"xmlIdSeed": 1}), path)
    svg, zoom = render.render_page(tk, 1)
    page = svglabels.parse_page(svg, zoom)
    clean = render.rasterise(page.svg(), zoom).convert("L")
    space = float(np.median([np.median(np.diff(s.line_ys)) for s in page.staves.values()]))
    boxes = [label.box for label in page.labels]
    for staff in page.staves.values():
        half = (staff.line_box[3] - staff.line_box[1] - (staff.line_ys[-1] - staff.line_ys[0])) / 2
        boxes += [(staff.x0, y - half, staff.x1, y + half) for y in staff.line_ys]
    seed = all_on(preset, 1, clean.size, space)[0]
    recipe = without_specks(sample_recipe(preset, clean.size, space, seed))
    ink = ink_of(apply_recipe(clean, recipe, seed))
    assert not (ink & ~covered(recipe, boxes)).any()
