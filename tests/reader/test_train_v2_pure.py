"""Pieces of the second reader's trainer that need no torch: validation in ignore regions and
the start of a resumed run."""

from pathlib import Path

import numpy as np
import pytest

from scorista.reader.train import initial_model
from scorista.reader.train_v2 import forgiven


def test_forgiven_detections_are_class_aware_and_one_to_one():
    target = np.array([[10.0, 10, 20, 20]])
    ignore = np.array([[0.0, 0, 30, 30]])  # covers the target
    det = np.array(
        [
            [10.0, 10, 20, 20],  # the match: class 1, best score
            [10.5, 10, 20, 20],  # a duplicate on the target
            [10.0, 10, 20, 20],  # the right place, the wrong class
            [1.0, 1, 5, 5],  # matches nothing
        ]
    )
    drop = forgiven(det, [1, 1, 2, 0], [0.9, 0.8, 0.7, 0.6], target, [1], ignore)
    assert drop.tolist() == [False, True, True, True]
    outside = forgiven(det + 100, [1, 1, 2, 0], [0.9, 0.8, 0.7, 0.6], target, [1], ignore)
    assert not outside.any()  # outside ignore regions everything counts
    assert not forgiven(det, [1, 1, 2, 0], [0.9] * 4, target, [1], np.zeros((0, 4))).any()


def test_resume_does_not_need_the_initial_weights(tmp_path):
    missing = str(tmp_path / "gone" / "first-reader.pt")
    assert initial_model(missing, tmp_path, resume=True) is None
    with pytest.raises(FileNotFoundError):
        initial_model(missing, tmp_path, resume=False)
    assert initial_model("yolo26s.pt", tmp_path, resume=False) == str(Path(tmp_path) / "yolo26s.pt")


def test_real_check_submission(tmp_path, monkeypatch):
    import subprocess
    from types import SimpleNamespace

    from scorista.reader import train_v2

    weights = tmp_path / "run" / "weights" / "last.pt"
    weights.parent.mkdir(parents=True)
    weights.write_bytes(b"checkpoint")
    monkeypatch.setenv("SCORISTA_DATA", str(tmp_path / "data"))
    calls = []
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: (
            calls.append(cmd) or SimpleNamespace(stdout="Submitted batch job 1", stderr="")
        ),
    )
    monkeypatch.setattr(train_v2, "REAL_CHECK_JOB", tmp_path / "missing.sbatch")
    train_v2.submit_real_check(weights, weights.parents[1], "abc", 10)
    assert not calls  # no job script yet: nothing happens
    job = tmp_path / "real_check.sbatch"
    job.write_text("#!/bin/bash\n")
    monkeypatch.setattr(train_v2, "REAL_CHECK_JOB", job)
    train_v2.submit_real_check(weights, weights.parents[1], "abc", 10)
    copy = tmp_path / "data/weights/reader-v2/run/epoch_010.pt"
    assert copy.read_bytes() == b"checkpoint"
    assert calls[0][-3:] == [str(copy), "abc", "10"] and calls[0][0] == "sbatch"

    def broken(cmd, **kw):
        raise OSError("no sbatch here")

    monkeypatch.setattr(subprocess, "run", broken)
    train_v2.submit_real_check(weights, weights.parents[1], "abc", 20)  # printed, not raised


def test_real_results_are_logged_once(tmp_path, monkeypatch, capsys):
    import json
    import sys
    import types

    from scorista.reader import train_v2

    monkeypatch.setenv("SCORISTA_DATA", str(tmp_path))
    folder = tmp_path / "derived/real_check/to_log/run1"
    folder.mkdir(parents=True)
    for e in (10, 20):
        metrics = {"real/epoch": e, "real/notehead_right": 0.5 + e / 100}
        (folder / f"epoch_{e:03d}.json").write_text(json.dumps({"epoch": e, "metrics": metrics}))
    # the contract of scorista.reader.real_results (branch m1/real-check)
    fake = types.ModuleType("scorista.reader.real_results")
    fake.pending = lambda data, run_id: [
        (f, json.loads(f.read_text())["metrics"])
        for f in sorted((data / "derived/real_check/to_log" / run_id).glob("epoch_*.json"))
    ]
    fake.mark_logged = lambda path: path.rename(path.with_name(path.name + ".logged"))
    monkeypatch.setitem(sys.modules, "scorista.reader.real_results", fake)
    logged = []
    assert train_v2.log_real_results(logged.append, "run1") == 2
    assert [m["real/epoch"] for m in logged] == [10, 20]
    assert train_v2.log_real_results(logged.append, "run1") == 0  # each result once
    assert train_v2.log_real_results(logged.append, "other") == 0
    monkeypatch.setitem(sys.modules, "scorista.reader.real_results", None)  # not merged yet
    assert train_v2.log_real_results(logged.append, "run1") == 0
    assert "real_results is missing" in capsys.readouterr().out
