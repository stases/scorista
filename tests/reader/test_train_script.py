"""Tests of the trainer's helpers. Those needing torch/ultralytics skip in the default env."""

import json
from pathlib import Path

import pytest

from scorista.reader.train import box_entry, choose_samples, label_path, read_labels
from scorista.reader.train_positions import load_meta
from scorista.reader.train_smoke_data import HEIGHT, build


@pytest.fixture(scope="module")
def smoke(tmp_path_factory):
    out = tmp_path_factory.mktemp("smoke")
    build(out, n_train=10, n_val=5)
    return out


def test_smoke_layout(smoke):
    for ls in ("classes", "positions"):
        assert (smoke / ls / "data.yaml").exists()
        for split, n in (("train", 10), ("val", 5)):
            assert len(list((smoke / ls / "images" / split).glob("*.png"))) == n
            assert len(list((smoke / ls / "labels" / split).glob("*.txt"))) == n
    a = smoke / "classes/images/train/smoke_train_0000.png"
    b = smoke / "positions/images/train/smoke_train_0000.png"
    assert a.stat().st_ino == b.stat().st_ino  # hard link
    report = json.loads((smoke / "REPORT.json").read_text())
    assert report["splits"]["val"]["strips"] == 5


def test_smoke_positions_labels_match_geometry(smoke):
    meta = load_meta(smoke / "positions/meta.json")
    img = smoke / "positions/images/val/smoke_val_0004.png"
    assert img.exists()
    labels = read_labels(label_path(img), 800, HEIGHT)  # every fifth strip is 800 px wide
    assert labels
    for c, (x1, y1, x2, y2) in labels:
        info = meta[c]
        if info.kind == "notehead":
            cy = (y1 + y2) / 2
            assert cy == pytest.approx(200 - 10 * info.position, abs=0.01)
            assert x2 - x1 == pytest.approx(24, abs=0.01)


def test_label_path():
    assert label_path(Path("/d/images/train/a.png")) == Path("/d/labels/train/a.txt")


def test_choose_samples_fixed_and_dense(smoke):
    d = smoke / "classes/images/train"
    a = choose_samples(d, n=3)
    assert a == choose_samples(d, n=3)
    assert len(a) == 3 and len(set(a)) == 3


def test_box_entry():
    e = box_entry([1, 2, 3, 4], 5, "x 0.50", 0.5)
    assert e["position"] == {"minX": 1.0, "minY": 2.0, "maxX": 3.0, "maxY": 4.0}
    assert e["domain"] == "pixel" and e["class_id"] == 5 and e["scores"] == {"score": 0.5}


def test_eval_inference_restores_training_flags():
    torch = pytest.importorskip("torch")
    pytest.importorskip("ultralytics")
    import numpy as np
    from ultralytics.nn.tasks import DetectionModel

    from scorista.reader.train import eval_inference, training_flags

    model = DetectionModel("yolo26n.yaml", nc=3, verbose=False)
    model.train()
    model.model[2].eval()  # a mixed state must come back exactly
    before = training_flags(model)
    images = [np.full((400, 1280, 3), 255, np.uint8), np.full((400, 800, 3), 255, np.uint8)]
    out = eval_inference(model, images, end2end=model.end2end, max_det=300)
    assert training_flags(model) == before
    assert len(out) == 2 and all(o.ndim == 2 and o.shape[1] == 6 for o in out)
    assert torch.is_grad_enabled()
