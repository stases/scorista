import shutil
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from scorista import formats
from scorista.cells import CutParams, cut_page, iter_cuts
from scorista.cells.labels import IGNORE, annotations
from scorista.formats import geometry as geo

PAGE = Path(__file__).parents[1] / "data/fixtures/trio/pages/0001"


@pytest.fixture(scope="module")
def trio(tmp_path_factory):
    folder = shutil.copytree(PAGE, tmp_path_factory.mktemp("cuts") / "0001")
    cuts = cut_page(folder)["cuts"]
    return folder, cuts, formats.load(folder / "cut-labels.json")["cuts"]


def measure_rows(path, rows):
    # Median across columns suppresses the notation. Weight pixel *centres* by darkness.
    with Image.open(path) as image:
        ink = 255 - np.asarray(image)
    for row in rows:
        band = np.arange(row - 5, row + 5)
        weights = np.median(ink[band], axis=1)
        assert weights.sum() > 0
        assert np.average(band + 0.5, weights=weights) == pytest.approx(row, abs=0.5)


def test_fixture_raster_and_format(trio):
    folder, cuts, records = trio
    assert formats.validate_page_set(folder) == []
    assert formats.validate_file(folder / "cells.json") == []
    assert Counter(c["kind"] for c in cuts) == dict(cell=18, cell_margin=18, window=12, strip=6)
    idx = formats.LayoutIndex(formats.load(folder / "layout.json"))
    for cut in cuts:
        measure_rows(folder / cut["image"], range(160, 241, 20))
        fit = records[cut["id"]]["line_fit"]
        lines = idx.staves[cut["staff"]]["lines"]
        to_cut = geo.invert(cut["to_page"])
        sample_count = sum(0 <= geo.apply(to_cut, p)[0] <= cut["width"] for p in lines[0])
        if sample_count < 3:
            assert fit is None
        else:
            assert fit["max_spaces"] < 0.001
        if cut["kind"] == "window":
            left, inner = idx.cell_x_range(cut["cells"][0])
            _, right = idx.cell_x_range(cut["cells"][1])
            assert cut["width"] == round(
                (right - left) * 20 / idx.staves[cut["staff"]]["staff_space"]
            )
            assert geo.apply(to_cut, (inner, 0))[0] == pytest.approx(
                cut["width"] * (inner - left) / (right - left), abs=0.5
            )


def fixture_objects(idx, marks):
    # The fixture has straight, vertical barlines. Build the expected intervals
    # directly from the stage file so a missing source in the cutter is detectable.
    for obj in [*marks.values(), *idx.groups.values(), *idx.text_blocks.values()]:
        yield obj["id"], obj["box"]
    for bar in idx.barlines.values():
        xs = {c["x"] for c in bar["crossings"]}
        assert len(xs) == 1
        x = xs.pop()
        for top, bottom in bar["ink"]:
            yield bar["id"], [x - bar["width"] / 2, top, x + bar["width"] / 2, bottom]


def check_ink(image, labels, idx, to_cut):
    with Image.open(image) as im:
        ink = np.asarray(im) < 160
    h, w = ink.shape
    for obj in labels:
        x0, y0, x1, y1 = obj["box"]
        # One pixel covers antialiasing and resampling at an object boundary.
        ink[
            max(0, int(y0) - 1) : int(np.ceil(y1)) + 1, max(0, int(x0) - 1) : int(np.ceil(x1)) + 1
        ] = False
    for staff in idx.staves.values():
        for line in staff["lines"]:
            points = np.array([geo.apply(to_cut, p) for p in line])
            cols = np.arange(max(0, int(points[0, 0]) - 1), min(w, int(points[-1, 0]) + 2))
            rows = np.interp(cols + 0.5, *points.T).astype(int)
            for delta in range(-2, 3):
                rr = rows + delta
                inside = (0 <= rr) & (rr < h)
                ink[rr[inside], cols[inside]] = False
    assert not ink.any(), (image, np.count_nonzero(ink))


def test_mark_ownership_and_maps(trio, tmp_path):
    folder, cuts, records = trio
    idx = formats.LayoutIndex(formats.load(folder / "layout.json"))
    marks = {m["id"]: m for m in formats.load(folder / "symbols.json")["marks"]}
    counts = {kind: Counter() for kind in ("cell", "cell_margin", "window", "strip")}
    for cut in cuts:
        labels = records[cut["id"]]
        to_page = cut["to_page"]
        to_cut = geo.invert(to_page)
        objects = labels["targets"] + labels["ignore"]
        have = Counter(o["id"] for o in objects)
        expected_objects = Counter()
        for oid, (x0, y0, x1, y1) in fixture_objects(idx, marks):
            # The clean fixture cuts are axis-aligned.
            lo, top = geo.apply(to_cut, (x0, y0))
            hi, bottom = geo.apply(to_cut, (x1, y1))
            if hi > 0 and lo < cut["width"] and bottom > 0 and top < cut["height"]:
                expected_objects[oid] += 1
        assert have == expected_objects, cut["id"]
        check_ink(folder / cut["image"], objects, idx, to_cut)
        for t in labels["targets"]:
            m = marks[t["id"]]
            assert m["staff"] == cut["staff"]
            assert cut["kind"] == "strip" or m["cell"] in cut["cells"]
            assert t["cls"] == m["cls"] and t["position"] == m["position"]
            p = geo.anchor(m)
            assert geo.apply(to_page, geo.apply(to_cut, p)) == pytest.approx(p, abs=1e-10, rel=0)
            counts[cut["kind"]][t["id"]] += 1
        assert all(m["cls"] == IGNORE for m in labels["ignore"])
    expected = Counter(m["id"] for m in marks.values() if m["cell"] is not None)
    assert counts["strip"] == Counter(m["id"] for m in marks.values() if m["staff"] is not None)
    for kind in ("cell", "cell_margin"):
        assert counts[kind] == expected
    for mid in expected:
        m = marks[mid]
        row = idx.staff_cells[m["staff"]]
        expected[mid] = 1 if m["cell"] in (row[0], row[-1]) else 2
    assert counts["window"] == expected
    check_cross_bar_curve_ownership(tmp_path)


def check_cross_bar_curve_ownership(tmp_path):
    page = shutil.copytree(PAGE, tmp_path / "page")
    idx = formats.LayoutIndex(formats.load(page / "layout.json"))
    staff = next(iter(idx.staves.values()))
    first, second, *_ = idx.staff_cells[staff["id"]]
    border = idx.cell_x_range(first)[1]
    y = geo.line_y(staff["lines"][2], border)
    symbols = formats.load(page / "symbols.json")
    curve = next(m.copy() for m in symbols["marks"] if m["cls"] == "curve")
    geometry = dict(
        kind="curve",
        width=2,
        points=[
            [border - 8, y],
            [border, y - 5],
            [border + 10, y - 5],
            [border + 18, y],
        ],
    )
    curve.update(
        id="crossing",
        staff=staff["id"],
        cell=first,
        geometry=geometry,
        box=geo.derived_box(geometry),
    )
    symbols["marks"].append(curve)
    formats.dump(symbols, page / "symbols.json")
    cuts = cut_page(page)["cuts"]
    side = formats.load(page / "cut-labels.json")
    for cut in cuts:
        if cut["staff"] != staff["id"] or cut["cells"] not in ([first], [second]):
            continue
        rec = side["cuts"][cut["id"]]
        key = "targets" if cut["kind"] == "cell_margin" and cut["cells"] == [first] else "ignore"
        assert curve["id"] in {m["id"] for m in rec[key]}, cut["id"]
    assert side["owned_without_target"] == dict(cell=1, cell_margin=0, window=0, strip=0)


def test_strip_max_plus_one(trio, tmp_path):
    folder, cuts, _ = trio
    whole = next(c for c in cuts if c["kind"] == "strip")
    page = shutil.copytree(PAGE, tmp_path / "0001")
    maximum = whole["width"] - 1
    cuts = cut_page(page, CutParams(kinds=("strip",), max_width=maximum, overlap=160))["cuts"]
    assert formats.validate_page_set(page) == []
    parent = cuts[0]
    records = formats.load(page / "cut-labels.json")["cuts"]
    pieces = [r["piece"] for r in records.values() if r.get("parent") == parent["id"]]
    half = (maximum + 1) // 2
    assert [p["width"] for p in pieces] == [maximum, half]
    left, right = pieces
    inv = geo.invert(parent["to_page"])
    starts = [geo.apply(inv, geo.apply(p["to_page"], (0, 0)))[0] for p in pieces]
    assert starts == pytest.approx([0, parent["width"] - half], abs=0.001)
    assert starts[1] + right["width"] == pytest.approx(parent["width"], abs=0.001)
    with Image.open(page / left["image"]) as a, Image.open(page / right["image"]) as b:
        overlap = half - 1
        np.testing.assert_array_equal(np.asarray(a)[:, -overlap:], np.asarray(b)[:, :overlap])


def tilted_page(folder, bow):
    # Six equal bars, sampled at their borders. Every line has subpixel ink coverage.
    xs = np.arange(10, 371, 60)
    bend = np.array([0, 0, 0, bow, 0, 0, 0])
    top = 60 + (xs - 10) / 10 + bend
    lines = [np.column_stack((xs, top + i * 10)).tolist() for i in range(5)]
    agent = dict(by="rule", score=None)
    staff = dict(id="s", part=None, lines=lines, staff_space=10, **agent)
    bars = [
        dict(
            id=f"b{i}",
            kind="start" if i == 0 else "single",
            crossings=[dict(staff="s", x=int(x))],
            ink=[[y, y + 40]],
            width=2,
            **agent,
        )
        for i, (x, y) in enumerate(zip(xs.tolist(), top.tolist(), strict=True))
    ]
    cells = [
        dict(
            id=f"c{i}",
            staff="s",
            left=f"b{i}",
            right=f"b{i + 1}",
            bar=dict(number=None, index=None, count=1),
        )
        for i in range(6)
    ]
    layout = dict(
        format="scorista-layout",
        version=1,
        page="example",
        kind="prediction",
        producer=dict(kind="rule", name="layout", version="1"),
        edited_by=[],
        systems=[dict(id="sy", staves=[staff], barlines=bars, groups=[], **agent)],
        cells=cells,
        text_blocks=[],
    )
    formats.dump(layout, folder / "layout.json")
    x = np.arange(380) + 0.5
    y = np.arange(200)[:, None] + 0.5
    distance = np.minimum.reduce([abs(y - np.interp(x, xs, top) - i * 10) for i in range(5)])
    ink = np.clip(1 - distance, 0, 1)
    Image.fromarray(np.round(255 * (1 - ink)).astype("uint8")).save(folder / "page.png")


@pytest.mark.parametrize("bow", [0, 5])
def test_six_bar_prediction_and_local_fit(tmp_path, bow):
    tilted_page(tmp_path, bow)
    params = CutParams(kinds=("window", "strip"), staff_space=15, vertical_margin=2)
    result = cut_page(tmp_path, params)
    records = formats.load(tmp_path / "cut-labels.json")["cuts"]
    assert result["kind"] == "prediction"
    assert all("targets" not in r and "ignore" not in r for r in records.values())
    *windows, strip = result["cuts"]
    assert len(windows) == 5
    for i, cut in enumerate(windows):
        assert cut["cells"] == [f"c{i}", f"c{i + 1}"]
        border = (10 + 60 * (i + 1), 80 + 6 * (i + 1))
        assert geo.apply(geo.invert(cut["to_page"]), border)[0] == pytest.approx(
            cut["width"] / 2, abs=1
        )
        assert cut["to_page"][1][0] != 0
        if not bow or i == 0:
            measure_rows(tmp_path / cut["image"], range(30, 91, 15))
            assert records[cut["id"]]["line_fit"]["max_spaces"] < 1e-10
    residual = records[strip["id"]]["line_fit"]
    if bow:
        assert residual["max_spaces"] > 0.4
        assert 0.1 < residual["rms_spaces"] < residual["max_spaces"]
    else:
        assert residual["rms_spaces"] < 1e-10


@pytest.mark.parametrize("cls", ["notehead.black", "curve", "hairpin.cresc", "beam"])
def test_clipped_and_unowned(cls):
    boxes = [
        [-4, 10, 6, 20],
        [94, 10, 104, 20],
        [95, 10, 105, 20],
        [-4, -5, 6, 5],
        [10, -8, 20, 2],
        [100, 10, 110, 20],
        [10, 10, 20, 20],
        [10, 10, 20, 20],
    ]
    marks = [
        dict(id=str(i), cls=cls, box=b, cell="c", staff="s", position=None)
        for i, b in enumerate(boxes)
    ]
    marks[6].update(cell=None, staff=None)
    marks[7].update(cell="other")
    cut = dict(
        kind="cell", width=100, height=50, staff="s", cells=["c"], to_page=[[1, 0, 0], [0, 1, 0]]
    )
    labels = annotations(marks, cut, 0.6)
    assert [m["id"] for m in labels["targets"]] == ["0", "1"]
    assert [m["id"] for m in labels["ignore"]] == ["2", "3", "4", "6", "7"]
    assert labels["targets"][0]["box"] == [0, 10, 6, 20]
    assert labels["ignore"][0]["box"] == [95, 10, 100, 20]


def test_shear_intersection():
    cut = dict(
        kind="cell", width=10, height=10, staff="s", cells=["c"], to_page=[[1, 0, 0], [1, 1, 0]]
    )
    mark = dict(id="m", cls="curve", box=[8, 0, 20, 6], cell="c", staff="s", position=None)
    assert annotations([mark], cut, 0.6) == {"targets": [], "ignore": []}
    mark["box"] = [5, 0, 12, 8]
    ignore = annotations([mark], cut, 0.6)["ignore"]
    assert ignore[0]["box"] == pytest.approx([5, 0, 8, 3])


def test_margin_coverage_and_precision(trio, tmp_path):
    folder, cuts, records = trio
    side = formats.load(folder / "cut-labels.json")
    assert side["owned_without_target"] == dict.fromkeys(CutParams().kinds, 0)
    assert side["vertically_clipped_by_margin"] == {"8": 0}
    for cut in cuts:
        values = [v for row in cut["to_page"] for v in row]
        values.extend((records[cut["id"]]["line_fit"] or {}).values())
        assert all(v == round(v, 6) for v in values)
    page = shutil.copytree(PAGE, tmp_path / "narrow")
    cut_page(page, CutParams(vertical_margin=2))
    side = formats.load(page / "cut-labels.json")
    assert side["owned_without_target"] == dict.fromkeys(CutParams().kinds, 5)
    assert side["vertically_clipped_by_margin"] == {"2": 10}


def test_only_last_strip_overlap_can_grow():
    layout = formats.load(PAGE / "layout.json")
    params = CutParams(kinds=("strip",), max_width=600, overlap=10)
    pieces = [c for c in iter_cuts(layout, params=params) if c["staff"] == "st1"]
    assert len(pieces) == 4
    first = pieces[0]["to_page"]
    starts = [
        round(geo.apply(geo.invert(first), geo.apply(p["to_page"], (0, 0)))[0]) for p in pieces
    ]
    overlaps = [
        left + w["width"] - right
        for left, w, right in zip(starts[:-1], pieces[:-1], starts[1:], strict=True)
    ]
    assert overlaps[:-1] == [10, 10]
    assert overlaps[-1] > 10
    assert pieces[-1]["width"] == 300
