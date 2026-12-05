"""The snapshot rules of scripts/export_models/export.py, without checkpoints: the epoch of a
finished run's stripped checkpoint, and which snapshot is chosen."""

from __future__ import annotations

import hashlib
import importlib.util
import json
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


def test_raw_outputs_are_compared_where_either_side_detects():
    import numpy as np

    ref = np.zeros((1, 4 + 2, 5), np.float32)
    ref[0, :4] = 10
    got = ref.copy()
    got[0, 4, 3] = 0.95  # a detection only ONNX makes, with its own box
    got[0, :4, 3] = 50
    d = export.raw_diff(ref, got, 0.1)
    assert d["anchors"] == 1 and d["score"] == pytest.approx(0.95) and d["box"] == 40
    with pytest.raises(ValueError, match="shapes"):
        export.raw_diff(ref, got[:, :, :4], 0.1)
    got[0, 5, 0] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        export.raw_diff(ref, got, 0.1)


def test_class_names_must_be_the_repository_s_in_order():
    for kind in ("layout", "reader"):
        names = export.expected_classes(kind)
        export.check_classes(kind, names)
        with pytest.raises(ValueError, match="order"):
            export.check_classes(kind, names[1:] + names[:1])
    assert len(export.expected_classes("reader")) == 232


def test_export_reads_each_checkpoint_once(tmp_path, monkeypatch):
    monkeypatch.setenv("SCORISTA_DATA", str(tmp_path))
    originals = {}
    for kind in ("layout", "reader"):
        originals[kind] = tmp_path / f"{kind}.pt"
        originals[kind].write_bytes(f"{kind} as copied".encode())
    seen = []

    def export_onnx(local, kind, work):
        seen.append(local)
        originals[kind].write_bytes(b"replaced by the live run")  # after the copy
        f = work / f"{kind}.onnx"
        f.write_bytes(b"onnx")
        return f, {"classes": ["a"], "epochs": 3, "run": "r", "opset": 18}

    def check_raw(folder, layout_pt, reader_pt):
        seen.extend([layout_pt, reader_pt])
        return {}

    monkeypatch.setattr(export, "export_onnx", export_onnx)
    monkeypatch.setattr(export, "check_raw", check_raw)
    monkeypatch.setattr(export, "setup_ultralytics", lambda: None)
    monkeypatch.setattr(export, "commit", lambda: "abc")
    monkeypatch.setattr(
        export, "versions", lambda: {"ultralytics": "u", "torch": "t", "onnxruntime": "o"}
    )
    out = export.export(originals["layout"], originals["reader"], tmp_path / "models" / "m")
    manifest = json.loads((out / "manifest.json").read_text())
    for kind in ("layout", "reader"):
        copied = hashlib.sha256(f"{kind} as copied".encode()).hexdigest()
        assert manifest[kind]["source"]["checkpoint_sha256"] == copied
    assert len(seen) == 4 and not set(seen) & set(originals.values())
    assert sorted(p.name for p in out.iterdir()) == ["layout.onnx", "manifest.json", "reader.onnx"]


def test_models_commits_carry_no_host_or_person():
    who = export.identity("git@github.com:owner/repo.git")
    assert who["GIT_AUTHOR_EMAIL"] == who["GIT_COMMITTER_EMAIL"] == "owner@users.noreply.github.com"
    assert who["GIT_AUTHOR_NAME"] == "scorista models"
    assert export.identity("https://github.com/owner/repo")["GIT_AUTHOR_EMAIL"].startswith("owner@")
    with pytest.raises(ValueError):
        export.identity("ssh://host.example/repo")
