"""The batch renderer's split guard, score selection and variant names, without rendering."""

import json

import pytest

from scorista.generator import batch

TABLE = batch.split_table()


def ids(split):
    return sorted(i for i, (s, _) in TABLE.items() if s == split)


@pytest.mark.parametrize("split", ["real_test_sealed", "excluded"])
def test_never_rendered_whatever_the_list_says(tmp_path, split):
    sid = ids(split)[0]
    for listed in (split, "render_train"):
        with pytest.raises(PermissionError):
            batch.guard([(sid, listed)], tmp_path / "set", True, TABLE)
    assert not (tmp_path / "set").exists()


def test_real_validation_only_with_the_flag_and_alone(tmp_path):
    real, train = ids("real_validation")[0], ids("render_train")[0]
    with pytest.raises(PermissionError):
        batch.guard([(real, "real_validation")], tmp_path / "a", False, TABLE)
    with pytest.raises(PermissionError):
        batch.guard(
            [(real, "real_validation"), (train, "render_train")], tmp_path / "b", True, TABLE
        )
    batch.guard([(train, "render_train")], tmp_path / "c", False, TABLE)
    with pytest.raises(PermissionError):  # a training set never gets real_validation scores
        batch.guard([(real, "real_validation")], tmp_path / "c", True, TABLE)
    batch.guard([(real, "real_validation")], tmp_path / "d", True, TABLE)
    assert json.loads((tmp_path / "d" / "set.json").read_text()) == {"splits": ["real_validation"]}
    with pytest.raises(PermissionError):  # nor the other way round
        batch.guard([(train, "render_train")], tmp_path / "d", True, TABLE)


def test_selection_is_fixed_and_from_the_split():
    a = batch.select(2026, {"render_train": 20, "render_validation": 4}, TABLE)
    assert a == batch.select(2026, {"render_train": 20, "render_validation": 4}, TABLE)
    assert len(a) == len(set(a)) == 24
    assert all(TABLE[sid][0] == split for sid, split in a)
    assert a != batch.select(2027, {"render_train": 20, "render_validation": 4}, TABLE)


def test_variants():
    v = batch.variants("sq1", 7, 2, ["scan_full"])
    assert [n for n, _, _ in v] == [
        f"s{v[0][1]}",
        f"s{v[0][1]}-scan_full",
        f"s{v[2][1]}",
        f"s{v[2][1]}-scan_full",
    ]
    assert v[0][1] != v[2][1] and v == batch.variants("sq1", 7, 2, ["scan_full"])
