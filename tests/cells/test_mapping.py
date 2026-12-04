from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from scorista import formats
from scorista.cells import CutParams, cut_sample, iter_cuts, map_stage_data
from scorista.damage import Bend, Perspective, Recipe, Rotate, apply_recipe
from scorista.formats import geometry as geo

PAGE = Path(__file__).parents[1] / "data/fixtures/trio/pages/0001"


def test_cut_damaged_view():
    layout = formats.load(PAGE / "layout.json")
    symbols = formats.load(PAGE / "symbols.json")
    with Image.open(PAGE / "page.png") as clean:
        recipe = Recipe(clean.size, 21.26, (Rotate(1.5), Bend(10), Perspective(0.003, 0.003)))
        damaged = apply_recipe(clean, recipe, 17)
    move = recipe.geometry.map_points
    view, marks = map_stage_data(layout, symbols, move)
    assert layout == formats.load(PAGE / "layout.json")
    assert symbols == formats.load(PAGE / "symbols.json")
    row = view["systems"][0]["staves"][0]
    gaps = np.diff(np.asarray(row["lines"][2])[:, 0]) / row["staff_space"]
    assert gaps.min() >= 1 and gaps.max() <= 2

    # Inspect the top-staff interval: the rotation moves the outer endpoint
    # beyond the crossing x. Its full mapped stroke must fit in the ignore box.
    bar = layout["systems"][0]["barlines"][1]
    y0, y1 = bar["ink"][0]
    x = bar["crossings"][0]["x"]
    edge = bar["width"] / 2
    stroke = move(np.array([[x + dx, y] for dx in (-edge, edge) for y in (y0, y1)]))
    params = CutParams(kinds=("cell_margin",))
    for cut in iter_cuts(view, marks, params):
        image, labels = cut_sample(damaged, view, marks, cut)
        ink = np.asarray(image) < 180
        # Columns clear of glyphs still carry all five lines in the expected rows.
        for u in np.array_split(np.arange(50, image.width - 50), 3):
            for expected in range(160, 241, 20):
                dy = np.arange(-3, 4)
                density = np.mean(ink[expected + dy][:, u], axis=1)
                assert density.sum() > 0.4
                assert abs(np.average(dy + 0.5, weights=density)) < 1.3
        assert labels["targets"]
        for target in labels["targets"]:
            x0, y0_, x1, y1_ = target["box"]
            region = ink[int(y0_) : int(np.ceil(y1_)), int(x0) : int(np.ceil(x1))]
            assert region.any(), (cut["id"], target["id"])
        if cut["cells"] == ["c1"]:
            uv = np.array([geo.apply(geo.invert(cut["to_page"]), pt) for pt in stroke])
            # Use the interval at this staff; its siblings share the barline id.
            ignored = [o["box"] for o in labels["ignore"] if o["id"] == bar["id"]]
            assert any(
                np.all(uv >= np.array(b[:2]) - 1e-8) and np.all(uv <= np.array(b[2:]) + 1e-8)
                for b in ignored
            )


def test_outline_under_bend():
    layout = formats.load(PAGE / "layout.json")
    symbols = formats.load(PAGE / "symbols.json")
    # Bend has its minimum at the centre, midway along this box's top edge.
    recipe = Recipe((1000, 1000), 20, (Bend(60),))
    symbols["marks"][0].update(box=[300, 100, 700, 200], geometry=None)
    _, moved = map_stage_data(layout, symbols, recipe.geometry.map_points)
    assert moved["marks"][0]["box"] == pytest.approx([300, 100, 700, 209.6])


def test_staff_grid_resamples_dense_layout():
    layout = formats.load(PAGE / "layout.json")
    staff = layout["systems"][0]["staves"][0]
    left, right = geo.staff_x_range(staff)
    xs = np.linspace(left, right, 1000)
    staff["lines"] = [
        np.column_stack((xs, np.interp(xs, *np.array(line).T))).tolist() for line in staff["lines"]
    ]
    view, _ = map_stage_data(layout, {"marks": []}, lambda points: points)
    moved = view["systems"][0]["staves"][0]
    for line in moved["lines"]:
        gaps = np.diff(np.asarray(line)[:, 0]) / moved["staff_space"]
        assert gaps.min() >= 1 and gaps.max() <= 2
        assert [line[0][0], line[-1][0]] == [left, right]
