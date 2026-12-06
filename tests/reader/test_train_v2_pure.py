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
    copy = Path(calls[0][-3])
    assert copy.read_bytes() == b"checkpoint"
    assert calls[0][-3:] == [str(copy), "abc", "10"] and calls[0][0] == "sbatch"

    weights.write_bytes(b"resumed checkpoint")
    train_v2.submit_real_check(weights, weights.parents[1], "abc", 10)
    assert copy.read_bytes() == b"checkpoint"
    assert Path(calls[1][-3]).read_bytes() == b"resumed checkpoint"

    def broken(cmd, **kw):
        raise OSError("no sbatch here")

    monkeypatch.setattr(subprocess, "run", broken)
    train_v2.submit_real_check(weights, weights.parents[1], "abc", 20)  # printed, not raised


@pytest.mark.parametrize(
    "interruption,visible",
    [("after_send", True), ("after_send", False), ("before_send", True), ("legacy", True)],
)
def test_real_results_resume_after_interruption(tmp_path, monkeypatch, interruption, visible):
    import json
    import sys
    from types import SimpleNamespace

    from scorista.reader import real_results, train_v2

    monkeypatch.setenv("SCORISTA_DATA", str(tmp_path))
    run = SimpleNamespace(id="r1", path="entity/project/r1", resumed=False, step=42)
    for e in (10, 20):
        f = real_results.pending_file(tmp_path, run.id, e)
        f.parent.mkdir(parents=True, exist_ok=True)
        metrics = {"real/epoch": e, "real/noteheads/right_position": 0.6}
        f.write_text(json.dumps({"epoch": e, "metrics": metrics}))
    rows = {}

    def record(metrics, *, step, commit):
        assert step == run.step and commit
        rows[step] = metrics
        run.step += 1

    def interrupted(*args, **kwargs):
        if interruption == "after_send":
            record(*args, **kwargs)
        raise KeyboardInterrupt

    if interruption == "legacy":
        # A previous trainer sent this file before it supported step reservations.
        record(real_results.pending(tmp_path, run.id)[0][1], step=run.step, commit=True)
    else:
        run.log = interrupted
        with pytest.raises(KeyboardInterrupt):
            train_v2.log_real_results(run, 100)
    if interruption == "before_send":
        record({"trainer/global_step": 101}, step=run.step, commit=True)

    def history(path):
        assert path == "entity/project/r1"
        return SimpleNamespace(scan_history=scan)

    def scan(*, use_cache, keys=(), min_step=0, max_step=1000):
        assert not use_cache
        return [
            row
            for step, row in rows.items()
            if visible and min_step <= step < max_step and all(k in row for k in keys)
        ]

    run.resumed = True
    run.log = record
    monkeypatch.setitem(
        sys.modules, "wandb", SimpleNamespace(Api=lambda: SimpleNamespace(run=history))
    )
    assert train_v2.log_real_results(run, 101) == (2 if interruption == "before_send" else 1)
    assert [m["real/epoch"] for m in rows.values() if "real/epoch" in m] == [10, 20]
    visible = True
    assert train_v2.log_real_results(run, 102) == 0
    assert real_results.pending(tmp_path, run.id) == []
