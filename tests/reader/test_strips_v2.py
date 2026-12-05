"""Reader input version 2 (strips_v2): sampling, damage, labels and ignore regions, on the trio
fixture page (CPU, no data)."""

import math
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from scorista import formats
from scorista.cells import cut_sample, iter_cuts
from scorista.reader import strips_v2 as sv
from scorista.reader.deepscores_strips import kind_of
from scorista.reader.diagnostics import GROUPS_V2, class_groups

PAGE = Path(__file__).parents[1] / "data/fixtures/trio/pages/0001"
MIDDLE_ROW = sv.INPUT_HEIGHT // 2
STEP = sv.PARAMS.staff_space / 2


@pytest.fixture(scope="module")
def page():
    return sv.Page.load(PAGE)


def staves(page):
    return [s["id"] for system in page.layout["systems"] for s in system["staves"]]


def same(a: sv.Strip, b: sv.Strip) -> bool:
    return (
        np.array_equal(a.image, b.image)
        and a.targets == b.targets
        and a.ignore == b.ignore
        and a.counts == b.counts
    )


def test_strip_geometry_is_the_first_readers(page):
    assert (sv.PARAMS.staff_space, sv.PARAMS.vertical_margin) == (20, 8)
    assert (sv.PARAMS.max_width, sv.PARAMS.overlap) == (1280, 160)
    s = sv.make_strip(page, sv.StripRef(str(PAGE), "st1", 0), "clean", 0)
    assert s.image.shape == (sv.INPUT_HEIGHT, sv.INPUT_WIDTH)
    # staff lines on rows 160..240 of the 400 px strip, padded by 8 above
    ink = (s.image < 128).mean(axis=1)
    for row in range(168, 249, 20):
        assert ink[row - 1 : row + 2].max() > 0.5


@pytest.mark.parametrize("preset", list(sv.MIX))
def test_deterministic_per_seed(page, preset):
    ref = sv.StripRef(str(PAGE), "st2", 0)
    a = sv.make_strip(page, ref, preset, [0, 3, 7])
    b = sv.make_strip(page, ref, preset, [0, 3, 7])
    assert same(a, b)
    if preset != "clean":
        assert not np.array_equal(a.image, sv.make_strip(page, ref, preset, [0, 3, 8]).image)


def test_clean_labels_are_the_cutters(page):
    """Without damage the targets and ignore regions are those of cells.cut_sample (the
    stored-dataset path of the first reader's successor), moved by the padding."""
    from PIL import Image

    for staff in staves(page):
        cuts = [c for c in iter_cuts(page.layout, None, sv.PARAMS) if c["staff"] == staff]
        with Image.open(PAGE / "page.png") as im:
            for k, cut in enumerate(cuts):
                s = sv.make_strip(page, sv.StripRef(str(PAGE), staff, k), "clean", 0)
                _, labels = cut_sample(im, page.layout, page.symbols, cut)
                left = (sv.INPUT_WIDTH - cut["width"]) // 2
                top = (sv.INPUT_HEIGHT - cut["height"]) // 2
                want = [
                    (sv.training_class(t["cls"], t["position"]), t["box"])
                    for t in labels["targets"]
                ]
                got = [
                    (n, [b[0] - left, b[1] - top, b[2] - left, b[3] - top]) for n, b in s.targets
                ]
                assert [n for n, _ in got] == [n for n, _ in want]
                # strokes and curves are re-boxed from sampled outlines: within 0.01 px
                np.testing.assert_allclose([b for _, b in got], [b for _, b in want], atol=0.01)
                ids = {m["id"] for m in page.symbols["marks"]}
                assert len(s.ignore) == sum(o["id"] in ids for o in labels["ignore"])


@pytest.mark.parametrize("preset", ["engraved_inked_full", "engraved_inked_low", "scan_low"])
def test_labels_follow_the_damage(page, preset):
    """After damage every notehead sits on the row of its staff position (the cut fixes the
    staff lines on rows) and every glyph target box holds dark pixels."""
    offsets = []
    for seed in range(4):
        for staff in staves(page)[:3]:
            s = sv.make_strip(page, sv.StripRef(str(PAGE), staff, 0), preset, [5, seed])
            assert s.targets
            for name, (x0, y0, x1, y1) in s.targets:
                if name.startswith("notehead.") and "_p" in name:
                    p = int(name.split("_p")[1])
                    offsets.append((y0 + y1) / 2 - (MIDDLE_ROW - STEP * p))
                if name not in ("curve", "ledger", "hairpin.cresc", "hairpin.dim"):
                    box = s.image[int(y0) : math.ceil(y1), int(x0) : math.ceil(x1)]
                    assert (box < 160).any(), (preset, seed, staff, name)
    assert max(abs(o) for o in offsets) < STEP / 2


def test_neighbour_marks_are_ignored_not_targets(page):
    owned = {m["id"] for m in page.symbols["marks"] if m["staff"] == "st2"}
    cut = next(c for c in iter_cuts(page.layout, None, sv.PARAMS) if c["staff"] == "st2")
    from scorista.cells.labels import annotations

    labels = annotations(page.symbols["marks"], cut, sv.PARAMS.min_visible)
    others = [o for o in labels["ignore"] if o["id"] not in owned]
    assert others, "the fixture's middle staff should see marks of its neighbours"
    s = sv.make_strip(page, sv.StripRef(str(PAGE), "st2", 0), "clean", 0)
    assert s.counts["ignored_other_staff"] == len(others)
    assert s.counts["targets"] == len(labels["targets"])
    assert len(s.ignore) == len(labels["ignore"])  # layout objects are not in either list


def test_ignore_reasons():
    canvas = (1000, 800)
    classes = {"stem": 0}
    assert sv.ignore_reason([10, 10, 20, 20], canvas, 1.0, "stem", classes) is None
    assert sv.ignore_reason([10, 10, 20, 20], canvas, math.nan, "stem", classes) is None
    assert sv.ignore_reason([-3, 10, 20, 20], canvas, 1.0, "stem", classes) == "ignored_page_edge"
    assert sv.ignore_reason([10, 10, 20, 801], canvas, 1.0, "stem", classes) == "ignored_page_edge"
    assert sv.ignore_reason([10, 10, 20, 20], canvas, 0.1, "stem", classes) == "ignored_ink"
    assert sv.ignore_reason([10, 10, 20, 20], canvas, 1.0, "beam", classes) == (
        "ignored_unknown_class"
    )


def test_unknown_classes_become_ignore_regions(page):
    ref = sv.StripRef(str(PAGE), "st1", 0)
    full = sv.make_strip(page, ref, "clean", 0)
    classes = {n: i for i, n in enumerate(c for c in sv.CLASSES if c != "stem")}
    s = sv.make_strip(page, ref, "clean", 0, classes)
    stems = sum(n == "stem" for n, _ in full.targets)
    assert stems and s.counts["ignored_unknown_class"] == stems
    assert len(s.ignore) == len(full.ignore) + stems
    assert s.counts["targets"] == full.counts["targets"] - stems


def test_class_mapping():
    assert sv.notehead_class("notehead.black", 12) == "notehead.black_p+12"
    assert sv.notehead_class("notehead.black", 13) == "notehead.black_above"
    assert sv.notehead_class("notehead.half", -13) == "notehead.half_below"
    assert sv.notehead_class("notehead.half", 0) == "notehead.half_p+00"
    assert sv.training_class("accidental.sharp", 3) == "accidental.sharp"
    assert kind_of("notehead.black_p-03")[0::2] == ("notehead", -3)
    assert kind_of("notehead.black.small_above")[0] == "notehead_above"
    assert kind_of("accidental.sharp")[0] == "other"
    assert len(set(sv.CLASSES)) == len(sv.CLASSES)
    groups = class_groups(dict(enumerate(sv.CLASSES)), GROUPS_V2)
    assert {g for i, g in groups.items() if sv.CLASSES[i].startswith("notehead.")} == {"noteheads"}
    for name in ("stem", "beam", "curve", "dot", "ledger", "clef.g", "rest.8th", "flag.8th.up"):
        assert name in sv.CLASSES


def test_mix_probabilities():
    n = 20000
    drawn = Counter(sv.draw_preset(np.random.default_rng([9, i])) for i in range(n))
    for preset, p in sv.MIX.items():
        assert abs(drawn[preset] / n - p) < 4 * math.sqrt(p * (1 - p) / n)
    assert sum(sv.MIX.values()) == pytest.approx(1)
    assert sv.draw_preset(np.random.default_rng(0), {"clean": 0.0, "scan_low": 1.0}) == "scan_low"


def test_epoch_order():
    pages = [[[0, 1, 2, 3, 4], [5, 6], [7, 8, 9, 10, 11, 12, 13]]]
    a = sv.epoch_order(pages, [1.0], 0, 3)
    assert a == sv.epoch_order(pages, [1.0], 0, 3)
    assert sorted(a) == list(range(14))  # one set: every strip once per epoch
    assert a != sv.epoch_order(pages, [1.0], 0, 4)
    assert a != sv.epoch_order(pages, [1.0], 1, 3)
    # runs of at most GROUP consecutive strips of one page
    page_of = {i: k for k, p in enumerate(pages[0]) for i in p}
    runs, k = [], 0
    while k < len(a):
        j = k
        while j + 1 < len(a) and page_of[a[j + 1]] == page_of[a[k]] and j + 1 - k < sv.GROUP:
            j += 1
        runs.append(a[k : j + 1])
        k = j + 1
    assert all(len(r) <= sv.GROUP for r in runs)
    # two sets by weight: the epoch keeps its length, set 1 gets three quarters
    two = [pages[0], [[100 + i for i in range(6)]]]
    order = sv.epoch_order(two, [1.0, 3.0], 0, 0)
    assert len(order) == 20
    assert sum(i >= 100 for i in order) == 15  # set 1 has 6 strips: drawn in passes
    assert Counter(i for i in order if i >= 100).most_common(1)[0][1] <= 3


def test_draws_do_not_depend_on_order_or_worker(page):
    """A sample depends only on its seed (run seed, epoch, slot): the order in which a worker
    makes samples, or which worker makes them, changes nothing; slots draw differently."""
    ref = sv.StripRef(str(PAGE), "st3", 0)
    first = [sv.make_strip(page, ref, "engraved_inked_low", [0, 1, k]) for k in (5, 3)]
    other = sv.Page.load(PAGE)  # another worker's copy of the page
    again = [sv.make_strip(other, ref, "engraved_inked_low", [0, 1, k]) for k in (3, 5)]
    assert same(first[0], again[1]) and same(first[1], again[0])
    assert not np.array_equal(first[0].image, first[1].image)
    rngs = [np.random.default_rng([0, 1, k]) for k in range(200)]
    assert len({sv.draw_preset(r) + str(r.random()) for r in rngs}) == 200


def test_page_strips_checks_the_split(tmp_path):
    import shutil

    folder = shutil.copytree(PAGE, tmp_path / "0001")
    with pytest.raises(ValueError, match="split None"):
        sv.page_strips(folder, "train")
    page = formats.load(folder / "page.json")
    page["split"] = "render_validation"
    formats.dump(page, folder / "page.json")
    with pytest.raises(ValueError):
        sv.page_strips(folder, "train")
    refs = sv.page_strips(folder, "val")
    pieces = Counter(r.staff for r in refs)
    for staff, n in pieces.items():
        assert [r.piece for r in refs if r.staff == staff] == list(range(n))
    cuts = Counter(
        c["staff"] for c in iter_cuts(formats.load(folder / "layout.json"), None, sv.PARAMS)
    )
    assert pieces == cuts
