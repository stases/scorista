"""The snapshot rules of scripts/export_models/export.py, without checkpoints: the epoch of a
finished run's stripped checkpoint, and which snapshot is chosen."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[2] / "scripts" / "export_models" / "export.py"
spec = importlib.util.spec_from_file_location("export_models_script", PATH)
export = importlib.util.module_from_spec(spec)
spec.loader.exec_module(export)

M, M50 = "metrics/mAP50-95(B)", "metrics/mAP50(B)"


def test_epochs_of_running_and_finished_checkpoints():
    assert export.finished_epochs({"epoch": 19}) == 20
    results = {"epoch": [1, 2, 3], M: [0.5, 0.7, 0.6], "val/box_loss": [0.3, 0.2, 0.2]}
    best = {
        "epoch": -1,
        "train_results": results,
        "train_metrics": {M: 0.7000001, "val/box_loss": 0.2, "fitness": 0.7, "scorista_step": 9},
    }
    assert export.finished_epochs(best) == 2
    with pytest.raises(ValueError, match="match 0"):
        export.finished_epochs({**best, "train_metrics": {M: 0.9}})
    with pytest.raises(ValueError, match="neither"):
        export.finished_epochs({"epoch": -1})


def test_the_newer_snapshot_unless_it_is_worse():
    best = {"epochs": 30, M: 0.93, M50: 0.97}
    last = {"epochs": 40, M: 0.92, M50: 0.98}
    assert export.choose(best, last)[0] is best
    assert "worse on metrics/mAP50-95(B)" in export.choose(best, last)[1]
    last = {"epochs": 40, M: 0.93, M50: 0.97}
    assert export.choose(best, last)[0] is last
    same = {"epochs": 30, M: 0.93, M50: 0.97}
    assert export.choose(best, same) == (same, "both are the same epoch")
