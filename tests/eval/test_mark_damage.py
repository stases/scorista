"""The damage tool: rates, determinism, a valid output file and an honest log."""

import shutil
from collections import Counter
from pathlib import Path

import pytest

from scorista import formats
from scorista.eval.mark_damage import damage_marks, damaged_cells
from scorista.formats.geometry import measured_position

PAGE = Path(__file__).parents[1] / "data" / "fixtures" / "trio" / "pages" / "0001"


@pytest.fixture
def page():
    return formats.load(PAGE / "symbols.json"), formats.load(PAGE / "layout.json")


def test_no_damage_changes_nothing_but_the_kind(page):
    symbols, layout = page
    out, log = damage_marks(symbols, layout, seed=1)
    assert log == [] and out["marks"] == symbols["marks"] and out["edited_by"] == []


def test_same_seed_same_damage(page):
    a = damage_marks(*page, delete=0.2, shift=0.2, relabel=0.2, seed=7)
    b = damage_marks(*page, delete=0.2, shift=0.2, relabel=0.2, seed=7)
    c = damage_marks(*page, delete=0.2, shift=0.2, relabel=0.2, seed=8)
    assert a == b and a != c


def test_output_is_a_valid_prediction(page, tmp_path):
    symbols, layout = page
    out, log = damage_marks(symbols, layout, delete=0.1, shift=0.3, relabel=0.3, seed=3)
    assert {e["op"] for e in log} == {"delete", "shift", "relabel"}
    for name in ("page.json", "page.png", "layout.json", "text.json"):
        shutil.copy(PAGE / name, tmp_path / name)
    formats.dump(out, tmp_path / "symbols.json")
    assert formats.validate_page_set(tmp_path) == []
    assert out["kind"] == "prediction"
    assert out["edited_by"] == [{"kind": "rule", "name": "scorista.eval.mark_damage"}]


def test_log_matches_the_marks(page):
    symbols, layout = page
    out, log = damage_marks(symbols, layout, delete=0.2, shift=0.3, relabel=0.3, seed=5)
    ops = Counter(e["op"] for e in log)
    assert len(out["marks"]) == len(symbols["marks"]) - ops["delete"]
    by_id = {m["id"]: m for m in out["marks"]}
    staves = formats.LayoutIndex(layout).staves
    for e in log:
        if e["op"] == "delete":
            assert e["mark"] not in by_id
        elif e["op"] == "relabel":
            m = by_id[e["mark"]]
            assert m["cls"] == e["new_cls"] != e["cls"]
            assert m["cls"].split(".")[0] == e["cls"].split(".")[0]
        else:
            m = by_id[e["mark"]]
            assert m["cell"] == e["new_cell"] and m["by"] == "rule"
            if m["cls"].startswith("notehead") and m["box"][1] != _box(symbols, e["mark"])[1]:
                # moved up or down by half a staff space: one step off the stated position
                assert abs(measured_position(staves[m["staff"]], m["box"]) - m["position"]) == 1
    assert damaged_cells(log) >= {e["cell"] for e in log if e["cell"]}


def _box(symbols, mark_id):
    return next(m["box"] for m in symbols["marks"] if m["id"] == mark_id)


def test_rates_are_shares_of_marks(page):
    symbols, layout = page
    n, ops = 0, Counter()
    for seed in range(40):
        out, log = damage_marks(symbols, layout, delete=0.1, shift=0.1, seed=seed)
        n += len(symbols["marks"])
        ops.update(e["op"] for e in log)
    assert abs(ops["delete"] / n - 0.1) < 0.02 and abs(ops["shift"] / n - 0.1) < 0.02


def test_bad_rates_raise(page):
    with pytest.raises(ValueError):
        damage_marks(*page, delete=0.6, shift=0.6)
    with pytest.raises(ValueError):
        damage_marks(*page, relabel=-0.1)
