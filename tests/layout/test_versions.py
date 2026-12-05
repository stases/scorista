"""Printed versions of layout pages and the loader's version mix (no data needed)."""

import json

import cv2
import numpy as np
import pytest

from scorista import scanaug
from scorista.damage import apply_fast, sample_recipe
from scorista.damage.geometry import Spatial
from scorista.layout import versions
from scorista.layout.dataset import yolo_lines

PRESETS = (
    "scan_low",
    "scan_full",
    "engraved_full",
    "engraved_low",
    "engraved_inked_full",
    "engraved_inked_low",
)
SP = versions.PRINT_STAFF_SPACE


def score_page(space: float, width: int = 600, height: int = 420):
    """A white page with two staves (lines 0.2 spaces thick), barlines, noteheads and one
    staccato dot, drawn at `space` px per staff space; and label boxes (x0, y0, x1, y1)."""
    s = space
    img = np.full((height, width), 255, np.uint8)
    boxes = []
    for top in (2 * s, 8 * s):
        for k in range(5):
            y = int(top + k * s)
            img[y : y + max(1, round(0.2 * s)), int(s) : width - int(s)] = 0
        boxes.append((s, top, width - s, top + 4 * s))  # staff
        for x in (int(s), width // 2, width - int(s) - 3):
            img[int(top) : int(top + 4 * s) + 2, x : x + max(1, round(0.25 * s))] = 0
            boxes.append((x - s / 2, top, x + s / 2, top + 4 * s))  # barline
        for x in (4 * s, 7 * s, 12 * s):
            centre = (int(x), int(top + 2 * s))
            cv2.ellipse(img, centre, (int(0.6 * s), int(0.45 * s)), -20, 0, 360, 0, -1)
    dot = (int(9 * s), int(7 * s))
    cv2.circle(img, dot, max(1, int(0.15 * s)), 0, -1)
    r = 0.2 * s
    boxes.append((dot[0] - r, dot[1] - r, dot[0] + r, dot[1] + r))
    return img, np.array(boxes, float)


def write_dataset(root, stored, boxes, prints):
    """A one-page dataset folder as `dataset.build` writes it: images/train/p.png, its labels,
    and the prints with their record; returns the image path and the label rows."""
    h, w = stored.shape
    (root / "images/train").mkdir(parents=True)
    (root / "versions/train/p").mkdir(parents=True)
    image = root / "images/train/p.png"
    cv2.imwrite(str(image), stored)
    cls = [1, 3, 3, 3, 1, 3, 3, 3, 10]
    keep = np.ones(len(boxes), bool)
    rows = yolo_lines(boxes, keep, cls, w, h).splitlines()
    record = []
    for k, (img, gone) in enumerate(prints):
        cv2.imwrite(str(root / f"versions/train/p/{k}.png"), img)
        lines = yolo_lines(boxes, gone, cls, w, h).splitlines()
        record.append({"seed": [k], "recipe": {}, "vanished": lines})
    (root / "versions/train/p.json").write_text(json.dumps({"prints": record}))
    parsed = np.array([[float(v) for v in r.split()] for r in rows])
    return image, parsed[:, :1], parsed[:, 1:]


@pytest.mark.parametrize("preset", ["engraved_inked_full", "engraved_inked_low"])
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_split_equals_the_whole_recipe_at_print_resolution(preset, seed):
    page, _ = score_page(SP)
    recipe = sample_recipe(preset, page.shape[::-1], SP, seed)
    whole = np.asarray(apply_fast(page, recipe, seed))
    printed, scanned = scanaug.split(recipe)
    assert printed.steps and not any(isinstance(s, Spatial) for s in printed.steps)
    assert isinstance(scanned.steps[0], Spatial)
    assert printed.steps + scanned.steps == recipe.steps
    two = np.asarray(apply_fast(np.asarray(apply_fast(page, printed, seed)), scanned, seed))
    assert np.array_equal(two, whole)


@pytest.mark.parametrize("seed", range(4))
def test_print_leaves_labels_and_size(seed):
    hi, boxes = score_page(SP)
    size = (round(hi.shape[1] * 10 / SP), round(hi.shape[0] * 10 / SP))
    p = versions.print_page(hi, boxes, size, seed)
    assert p["image"].shape == size[::-1] and p["image"].dtype == np.uint8
    assert not any(isinstance(s, Spatial) for s in p["recipe"].steps)
    mapped, keep = scanaug.map_boxes(p["recipe"].geometry, boxes)
    assert keep.all() and np.allclose(mapped, boxes)  # the print moves no label
    printed = np.asarray(apply_fast(hi, p["recipe"], np.random.default_rng(seed)))
    assert set(np.unique(printed)) <= {0, 255}  # bilevel: a threshold after it changes nothing


def test_vanished_flags_only_labels_whose_ink_went():
    hi, boxes = score_page(SP)
    printed = hi.copy()
    x0, y0, x1, y1 = boxes[-1].astype(int)
    printed[y0 - 1 : y1 + 2, x0 - 1 : x1 + 2] = 255  # the dot erased
    x = int(boxes[1, 0] + SP / 2)  # 60% of a barline erased: still there
    printed[int(boxes[1, 1]) : int(boxes[1, 1] + 0.6 * 4 * SP), x - 4 : x + 12] = 255
    gone = versions.vanished(versions.ink_px(hi, boxes), versions.ink_px(printed, boxes))
    assert gone.tolist() == [False] * (len(boxes) - 1) + [True]
    empty = np.array([[5.0, 5.0, 8.0, 8.0]])  # no ink on the clean page: never flagged
    assert not versions.vanished(versions.ink_px(hi, empty), versions.ink_px(printed, empty)).any()


def test_version_choice_is_deterministic_and_follows_the_mix():
    mix = versions.MIX_DAMAGE

    def choice(seed, epoch, index):  # the loader's generator (reader.train.damage_label)
        return mix.choose(np.random.default_rng([seed, index, epoch]))

    first = [choice(0, e, i) for e in range(3) for i in range(200)]
    assert first == [choice(0, e, i) for e in range(3) for i in range(200)]
    assert [choice(0, 0, i) for i in range(200)] != [choice(0, 1, i) for i in range(200)]
    n = 20000
    drawn = [choice(1, 0, i) for i in range(n)]
    for name, share in versions.MIX.items():
        assert drawn.count(name) / n == pytest.approx(share, abs=0.012)


def test_loader_sample_is_deterministic_and_drops_vanished_labels(tmp_path):
    clean, boxes = score_page(10.0, 900, 600)
    raw = clean.copy()
    gone = np.zeros(len(boxes), bool)
    gone[-1] = True
    dotless = clean.copy()
    x0, y0, x1, y1 = boxes[-1].astype(int)
    dotless[y0:y1, x0:x1] = 255
    prints = [(clean, np.zeros(len(boxes), bool)), (dotless, gone)] * 2
    image, cls, xywhn = write_dataset(tmp_path, clean, boxes, prints)
    mix = versions.MIX_DAMAGE
    seen = set()
    for index in range(40):
        a = mix.sample(raw, image, cls, xywhn, 10.0, np.random.default_rng([0, index, 3]))
        b = mix.sample(raw, image, cls, xywhn, 10.0, np.random.default_rng([0, index, 3]))
        assert np.array_equal(a[0], b[0]) and a[4] == b[4]
        assert np.array_equal(a[1], b[1]) and np.array_equal(a[2], b[2])
        seen.add(a[4])
        if a[4] not in versions.PRINTED:
            assert a[2].all()
    assert seen == set(versions.MIX)
    prints_drawn = set()
    for seed in range(20):  # a forced version draws the print first; the dot is gone on 1, 3
        k = int(np.random.default_rng(seed).integers(4))
        prints_drawn.add(k)
        r = np.random.default_rng(seed)
        _, _, keep, _, _ = mix.sample(raw, image, cls, xywhn, 10.0, r, "engraved_inked_full")
        assert keep[:-1].all() and keep[-1] == (k % 2 == 0)
    assert prints_drawn == {0, 1, 2, 3}


@pytest.mark.parametrize("preset", PRESETS)
def test_loader_geometry_never_raises_at_9_px(preset):
    """200 seeds of the loader's recipe (scan part, redrawn at 9 px per staff space) on a page
    stored at 12 px per staff space: drawn, applied and boxes mapped without an error."""
    stored, boxes = score_page(12.0, 700, 500)
    damage = scanaug.ScanDamage((9.0, 9.0), 0.0, preset, 0)
    for seed in range(200):
        out, mapped, keep, recipe = scanaug.damage_page(
            damage, stored, boxes, 12.0, np.random.default_rng(seed)
        )
        assert keep.all() and out.dtype == np.uint8
        assert abs(out.shape[0] / stored.shape[0] - 0.75) < 0.05


def test_versions_geometry_at_9_px_has_no_print_steps_and_no_bilevel_scan():
    for version in versions.MIX:
        damage = versions.MIX_DAMAGE.damage(version)
        for seed in range(50):
            recipe = damage.draw((700, 500), 12.0, np.random.default_rng(seed))
            printed, _ = scanaug.split(recipe)
            assert not printed.steps
            if version != "scan_low":
                assert not any(isinstance(s, scanaug.Threshold) for s in recipe.steps)


def test_redrawn_geometry_is_the_same_map_in_staff_spaces():
    rng = np.random.default_rng(5)
    recipe = sample_recipe("engraved_inked_full", (2000, 2800), 30.0, rng)
    _, scan = scanaug.split(recipe)
    small = scanaug.at_staff_space(scan.steps, 9.0)
    a = scanaug.Recipe((2000, 2800), 30.0, scan.steps).geometry
    b = scanaug.Recipe((2000, 2800), 30.0, small).geometry
    target = next(s for s in scan.steps if isinstance(s, scanaug.Scale)).target_staff_space
    points = rng.uniform(0, 1, (200, 2)) * (2000, 2800)
    # crop margins are whole pixels: at most one pixel of difference at 9 px
    assert np.abs(b.map_points(points) - a.map_points(points) * 9.0 / target).max() < 1.0
