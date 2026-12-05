"""Printed versions of layout pages and the loader's version mix (no data needed)."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from scorista import scanaug
from scorista.damage import apply_fast, sample_recipe
from scorista.damage.geometry import Spatial
from scorista.layout import dataset, versions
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


NAME = "orchestra_Bach_BWV.1048_2_k0_p001"  # dotted, as real page names are


def write_dataset(root, stored, boxes, prints):
    """A one-page dataset folder as `dataset.build` writes it: images/train/<NAME>.png, its
    labels, and the prints with their record; returns the image path and the label rows."""
    h, w = stored.shape
    (root / "images/train").mkdir(parents=True)
    (root / f"versions/train/{NAME}").mkdir(parents=True)
    image = root / f"images/train/{NAME}.png"
    cv2.imwrite(str(image), stored)
    cls = [1, 3, 3, 3, 1, 3, 3, 3, 10]
    keep = np.ones(len(boxes), bool)
    rows = yolo_lines(boxes, keep, cls, w, h).splitlines()
    record = []
    for k, (img, gone) in enumerate(prints):
        cv2.imwrite(str(root / f"versions/train/{NAME}/{k}.png"), img)
        lines = yolo_lines(boxes, gone, cls, w, h).splitlines()
        record.append({"seed": [k], "recipe": {}, "dropped": lines, "low_ink": []})
    (root / f"versions/train/{NAME}.json").write_text(json.dumps({"prints": record}))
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
    p = versions.print_page(hi, boxes, versions.staff_boxes(CLS, boxes), 10 / SP, size, [seed])
    assert p["image"].shape == size[::-1] and p["image"].dtype == np.uint8
    assert not any(isinstance(s, Spatial) for s in p["recipe"].steps)
    mapped, keep = scanaug.map_boxes(p["recipe"].geometry, boxes)
    assert keep.all() and np.allclose(mapped, boxes)  # the print moves no label
    printed = np.asarray(apply_fast(hi, p["recipe"], np.random.default_rng(seed)))
    assert set(np.unique(printed)) <= {0, 255}  # bilevel: a threshold after it changes nothing


CLS = [1, 3, 3, 3, 1, 3, 3, 3, 10]  # the classes of score_page's boxes (the dot is text)


def test_text_is_dropped_only_when_erased_and_structure_is_always_kept():
    hi, boxes = score_page(SP)
    printed = hi.copy()
    x0, y0, x1, y1 = boxes[0].astype(int)
    printed[y0 - 1 : y1 + 2, x0 - 1 : x1 - 40] = 255  # 85% of the first staff erased
    x0, y0, x1, y1 = boxes[-1].astype(int)
    printed[y0 - 1 : y1 + 2, x0 - 1 : x1 + 2] = 255  # the dot erased
    clean_ink, printed_ink = versions.ink_px(hi, boxes), versions.ink_px(printed, boxes)
    dropped, low = versions.ink_flags(CLS, clean_ink, printed_ink)
    assert dropped.tolist() == [False] * (len(boxes) - 1) + [True]
    # a pale staff is still a staff (and its barlines, erased with it): logged, kept; the
    # second staff, its barlines and the text are untouched
    assert low[0] and not low[4:].any()
    printed[int(boxes[-1, 1]) + 4, int(boxes[-1, 0]) + 4] = 0  # one ink pixel of the dot left
    dropped, _ = versions.ink_flags(CLS, clean_ink, versions.ink_px(printed, boxes))
    assert not dropped.any()
    empty = np.array([[5.0, 5.0, 8.0, 8.0]])  # no ink on the clean page: never flagged
    flags = versions.ink_flags([10], versions.ink_px(hi, empty), versions.ink_px(printed, empty))
    assert not flags[0].any() and not flags[1].any()


@pytest.mark.parametrize("width", [901, 904])
def test_reduction_keeps_the_labels_scale_on_odd_widths(width):
    """Pixels and labels of a print go through one scale: bar centres after the reduction
    stay where the boxes go (regression: resizing to the rounded size drifted 0.39 px)."""
    page = np.full((300, width), 255, np.uint8)
    xs = np.arange(20, width - 20, 87)
    for x in xs:
        page[:, x : x + 3] = 0
    scale = 0.3
    size = (round(width * scale), round(300 * scale))
    out = versions.reduce(page, scale, size).astype(float)
    assert out.shape == size[::-1]
    ink = 255 - out[45]
    for x in xs:
        lo, hi = int((x - 4) * scale), int(np.ceil((x + 7) * scale))
        cols = np.arange(lo, hi)
        centre = (ink[cols] * (cols + 0.5)).sum() / ink[cols].sum()
        assert centre == pytest.approx((x + 1.5) * scale, abs=0.05)


def test_dotted_page_names_keep_their_own_record():
    a = versions.version_dir(Path("d/images/train/orchestra_Bach_BWV.1048_2_k0_p001.png"))
    b = versions.version_dir(Path("d/images/train/orchestra_Bach_BWV.1048_3_k0_p017.png"))
    assert a == Path("d/versions/train/orchestra_Bach_BWV.1048_2_k0_p001")
    assert versions.record_path(a) == Path(
        "d/versions/train/orchestra_Bach_BWV.1048_2_k0_p001.json"
    )
    assert versions.record_path(a) != versions.record_path(b)


@pytest.mark.parametrize("thickness", [0.2, 0.3, 0.5, 1.1])
def test_line_thickness_measures_staff_lines_where_they_are_bare(thickness):
    """Lines printed `thickness` spaces thick over a clean page with lines of 0.2: measured at
    the line centres in columns without symbols; lines so heavy that they close the spaces
    (1.1) count in full, up to the measuring window."""

    def page(t):
        img = np.full((420, 600), 255, np.uint8)
        for top in (60, 240):
            for k in range(5):
                y = round(top + k * SP - t * SP / 2)
                img[y : y + round(t * SP), 30:570] = 0
            img[top : top + 125, 300:308] = 0  # a barline
            img[top + 100 : top + 115, 380:500] = 0  # a beam on a line
            cv2.ellipse(img, (200, top + 60), (18, 13), -20, 0, 360, 0, -1)  # a notehead
        return img

    staves = [(30, 60, 570, 60 + 4 * SP), (30, 240, 570, 240 + 4 * SP)]
    measured = versions.line_thickness(page(thickness), page(0.2), staves)
    if thickness > 1:  # neighbouring lines merge: the run reaches the window's edges
        assert measured == pytest.approx((2 * int(SP) + 1) / SP, abs=1.5 / SP)
    else:
        assert measured == pytest.approx(round(thickness * SP) / SP, abs=1.5 / SP)


def test_heavy_prints_are_redrawn_at_most_redraws_times(monkeypatch):
    hi, boxes = score_page(SP)
    staff = versions.staff_boxes(CLS, boxes)
    size = (200, 140)
    light = versions.print_page(hi, boxes, staff, 10 / SP, size, [1])
    assert light["redraws"] == 0 and light["seed"] == [1]  # lines of 0.2 spaces pass
    monkeypatch.setattr(versions, "MAX_LINE", 0.0)  # every draw too heavy: capped
    heavy = versions.print_page(hi, boxes, staff, 10 / SP, size, [1])
    assert heavy["redraws"] == versions.REDRAWS
    lines = []
    for r in range(versions.REDRAWS + 1):
        rng = np.random.default_rng([1] + ([r] if r else []))
        recipe, _ = scanaug.split(sample_recipe(versions.PRINT_PRESET, hi.shape[::-1], SP, rng))
        printed = np.asarray(apply_fast(hi, recipe, rng))
        lines.append(versions.line_thickness(printed, hi, staff))
    assert heavy["line"] == min(lines)  # the lightest draw is kept
    assert heavy["seed"] == [1] + ([lines.index(min(lines))] if lines.index(min(lines)) else [])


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


def marked(page, value, box=(300, 420, 600, 560)):
    """The page with a filled rectangle of grey `value` where it is white."""
    out = page.copy()
    x0, y0, x1, y1 = box
    out[y0:y1, x0:x1] = value
    return out


def test_loader_sample_is_deterministic_uses_the_prints_and_drops_erased_text(tmp_path):
    clean, boxes = score_page(10.0, 900, 600)
    gone = np.zeros(len(boxes), bool)
    gone[-1] = True
    dotless = clean.copy()
    x0, y0, x1, y1 = boxes[-1].astype(int)
    dotless[y0:y1, x0:x1] = 255
    prints = [(marked(clean, 0), np.zeros(len(boxes), bool)), (marked(dotless, 0), gone)] * 2
    image, cls, xywhn = write_dataset(tmp_path, clean, boxes, prints)
    mix = versions.MIX_DAMAGE
    seen = set()
    for index in range(40):
        a = mix.sample(clean, image, cls, xywhn, 10.0, np.random.default_rng([0, index, 3]))
        b = mix.sample(clean, image, cls, xywhn, 10.0, np.random.default_rng([0, index, 3]))
        assert np.array_equal(a[0], b[0]) and a[4] == b[4]
        assert np.array_equal(a[1], b[1]) and np.array_equal(a[2], b[2])
        version = a[4]["version"]
        seen.add(version)
        lower = a[0][int(0.62 * a[0].shape[0]) :]  # the marker is there; no ink on the page
        if version in versions.PRINTED:
            assert (lower < 128).sum() > 1000  # the print's pixels, not the clean page's
        else:
            assert (lower < 128).sum() < 100 and a[2].all()
    assert seen == set(versions.MIX)
    prints_drawn = set()
    for seed in range(20):  # a forced version draws the print first; the dot is gone on 1, 3
        k = int(np.random.default_rng(seed).integers(4))
        prints_drawn.add(k)
        r = np.random.default_rng(seed)
        _, _, keep, _, _ = mix.sample(clean, image, cls, xywhn, 10.0, r, "engraved_inked_full")
        assert keep[:-1].all() and keep[-1] == (k % 2 == 0)
    assert prints_drawn == {0, 1, 2, 3}


def test_low_preset_keeps_its_contrast_also_when_the_geometry_falls_back(tmp_path):
    clean, boxes = score_page(10.0, 900, 600)
    grey = marked(clean, 60)
    image, cls, xywhn = write_dataset(tmp_path, clean, boxes, [(grey, np.zeros(9, bool))] * 4)
    h, w = clean.shape
    corners = np.array(
        [[0, 0, 20, 20], [w - 20, 0, w, 20], [0, h - 20, 20, h], [w - 20, h - 20, w, h]]
    )
    corner_rows = np.column_stack(
        [(corners[:, :2] + corners[:, 2:]) / 2, corners[:, 2:] - corners[:, :2]]
    )
    corner_rows = corner_rows / [w, h, w, h]
    mix = versions.MIX_DAMAGE
    for labels_cls, labels in ((cls, xywhn), (np.ones((4, 1)), corner_rows)):
        patch, fallbacks = {}, 0
        for version in versions.PRINTED:
            values = []
            for seed in range(30):
                out, _, _, recipe, record = mix.sample(
                    clean, image, labels_cls, labels, 10.0, np.random.default_rng(seed), version
                )
                fallbacks += record["fallback"]
                low = version == "engraved_inked_low"
                assert any(isinstance(s, scanaug.Exposure) for s in recipe.steps) == low
                f = out.shape[0] / h
                values.append(
                    np.median(out[int(470 * f) : int(510 * f), int(420 * f) : int(480 * f)])
                )
            patch[version] = np.mean(values)
        assert patch["engraved_inked_low"] < patch["engraved_inked_full"] - 3
        if labels is corner_rows:
            assert fallbacks > 40  # boxes in the corners: most draws fall back to the scale


def test_loader_names_missing_or_short_print_sets(tmp_path):
    clean, boxes = score_page(10.0, 900, 600)
    image, cls, xywhn = write_dataset(tmp_path, clean, boxes, [(clean, np.zeros(9, bool))] * 4)
    mix, rng = versions.MIX_DAMAGE, np.random.default_rng
    (tmp_path / f"versions/train/{NAME}/2.png").unlink()
    with pytest.raises(FileNotFoundError, match="2.png"):
        for seed in range(20):
            mix.sample(clean, image, cls, xywhn, 10.0, rng(seed), "engraved_inked_full")
    record = tmp_path / f"versions/train/{NAME}.json"
    data = json.loads(record.read_text())
    record.write_text(json.dumps({"prints": data["prints"][:1]}))
    with pytest.raises(ValueError, match="1 prints"):
        mix.sample(clean, image, cls, xywhn, 10.0, rng(0), "engraved_inked_full")
    record.unlink()
    with pytest.raises(FileNotFoundError, match="no print record"):
        mix.sample(clean, image, cls, xywhn, 10.0, rng(0), "engraved_inked_low")


def test_build_is_published_only_complete(tmp_path):
    ok = [
        {"name": "orchestra_Bach_BWV.1048_2_k0_p001", "split": "train", "damaged_view": None},
        {"name": "song_x.1_k0_p002", "split": "val", "damaged_view": {"steps": []}},
    ]
    for r in ok:
        for rel in dataset.expected_files(r):
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / rel).write_bytes(b"x")
    record = tmp_path / f"versions/train/{ok[0]['name']}.json"
    record.write_text(json.dumps({"prints": [{}] * versions.K}))
    orphans = ["images/train/failed.png", "raw/train/failed.npy", "versions/train/failed/0.png"]
    for rel in orphans:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b"x")
    assert dataset.check_complete(tmp_path, ok) == 3
    assert not (tmp_path / "versions/train/failed").exists()
    assert all((tmp_path / rel).is_file() for r in ok for rel in dataset.expected_files(r))
    record.write_text(json.dumps({"prints": [{}]}))
    with pytest.raises(SystemExit, match="1 prints"):
        dataset.check_complete(tmp_path, ok)
    record.write_text(json.dumps({"prints": [{}] * versions.K}))
    (tmp_path / f"versions/train/{ok[0]['name']}/2.png").unlink()
    with pytest.raises(SystemExit, match="2.png is missing"):
        dataset.check_complete(tmp_path, ok)


def test_validation_scan_low_view_is_the_draw_that_passed_the_ink_check(monkeypatch):
    page, boxes = score_page(20.0, 900, 600)
    accepted = []

    def checked(clean, damaged, recipe, cls, boxes):
        ok = dataset.ink_ok.__wrapped__(clean, damaged, recipe, cls, boxes)
        if ok:
            accepted.append(damaged)
        return ok

    checked.__wrapped__ = dataset.ink_ok
    monkeypatch.setattr(dataset, "ink_ok", checked)
    for seed in range(15):
        accepted.clear()
        (recipe, image), rejected = dataset.val_scan_low(
            page, (900, 600), 20.0, 12.0, CLS, boxes, np.random.default_rng(seed)
        )
        if rejected < scanaug.DRAWS:
            assert image is accepted[-1]


@pytest.mark.parametrize("preset", PRESETS)
def test_loader_geometry_never_raises_at_9_px(preset):
    """200 seeds of the loader's recipe (scan part, redrawn at 9 px per staff space) on a page
    stored at 12 px per staff space: drawn, applied and boxes mapped without an error."""
    stored, boxes = score_page(12.0, 700, 500)
    damage = scanaug.ScanDamage((9.0, 9.0), 0.0, preset, 0)
    for seed in range(200):
        out, mapped, keep, recipe, _ = scanaug.damage_page(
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
