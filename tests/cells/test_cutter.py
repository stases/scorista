import shutil
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from scorista import formats
from scorista.cells import CutParams, cut_page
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
    for cut in cuts:
        measure_rows(folder / cut["image"], range(160, 241, 20))
        assert records[cut["id"]]["line_fit"]["max_spaces"] < 0.001


def test_mark_ownership_and_maps(trio):
    folder, cuts, records = trio
    idx = formats.LayoutIndex(formats.load(folder / "layout.json"))
    marks = {m["id"]: m for m in formats.load(folder / "symbols.json")["marks"]}
    counts = {kind: Counter() for kind in ("cell", "cell_margin", "window", "strip")}
    for cut in cuts:
        labels = records[cut["id"]]
        to_page = cut["to_page"]
        to_cut = geo.invert(to_page)
        for t in labels["targets"]:
            m = marks[t["id"]]
            assert m["staff"] == cut["staff"] and m["cell"] in cut["cells"]
            assert t["cls"] == m["cls"] and t["position"] == m["position"]
            p = geo.anchor(m)
            assert geo.apply(to_page, geo.apply(to_cut, p)) == pytest.approx(p, abs=1e-10, rel=0)
            counts[cut["kind"]][t["id"]] += 1
        assert all(m["cls"] == IGNORE for m in labels["ignore"])
    expected = Counter(m["id"] for m in marks.values() if m["cell"] is not None)
    for kind in ("cell", "cell_margin", "strip"):
        assert counts[kind] == expected
    for mid in expected:
        m = marks[mid]
        row = idx.staff_cells[m["staff"]]
        expected[mid] = 1 if m["cell"] in (row[0], row[-1]) else 2
    assert counts["window"] == expected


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
    assert [p["width"] for p in pieces] == [maximum, 161]
    left, right = pieces
    inv = geo.invert(parent["to_page"])
    starts = [geo.apply(inv, geo.apply(p["to_page"], (0, 0)))[0] for p in pieces]
    assert starts == pytest.approx([0, maximum - 160])
    assert starts[1] + right["width"] == pytest.approx(parent["width"])
    with Image.open(page / left["image"]) as a, Image.open(page / right["image"]) as b:
        np.testing.assert_array_equal(np.asarray(a)[:, -160:], np.asarray(b)[:, :160])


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
    cut = dict(width=100, height=50, staff="s", cells=["c"], to_page=[[1, 0, 0], [0, 1, 0]])
    labels = annotations(marks, cut, 0.6)
    assert [m["id"] for m in labels["targets"]] == ["0", "1", "4"]
    assert [m["id"] for m in labels["ignore"]] == ["2", "3", "6", "7"]
    assert labels["targets"][0]["box"] == [0, 10, 6, 20]
    assert labels["ignore"][0]["box"] == [95, 10, 100, 20]


def test_shear_intersection():
    cut = dict(width=10, height=10, staff="s", cells=["c"], to_page=[[1, 0, 0], [1, 1, 0]])
    mark = dict(id="m", cls="curve", box=[8, 0, 20, 6], cell="c", staff="s", position=None)
    assert annotations([mark], cut, 0.6) == {"targets": [], "ignore": []}
    mark["box"] = [5, 0, 12, 8]
    ignore = annotations([mark], cut, 0.6)["ignore"]
    assert ignore[0]["box"] == pytest.approx([5, 0, 8, 3])
