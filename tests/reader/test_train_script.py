"""Tests of the trainer's helpers. Those needing torch/ultralytics skip in the default env."""

import json
from pathlib import Path

import pytest

from scorista.reader.train import box_entry, choose_samples, label_path, read_labels
from scorista.reader.train_positions import load_meta
from scorista.reader.train_smoke_data import HEIGHT, build


@pytest.fixture(scope="module")
def smoke(tmp_path_factory):
    out = tmp_path_factory.mktemp("smoke") / "strips"
    build(out, n_train=10, n_val=5)
    with pytest.raises(FileExistsError):
        build(out, n_train=2, n_val=1)  # never written over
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


# --- run folder: name, model path, lock, atomic state, resume decision -----------------------

from scorista.reader import train as tr  # noqa: E402

NAMES = {0: "stem", 1: "noteheadBlack_p+00"}
IDENTITY = {"data_yaml_sha256": "a", "vocabulary_sha256": "b"}


def test_check_run_name():
    assert tr.check_run_name("smoke-fixes-1.a_b") == "smoke-fixes-1.a_b"
    for bad in ("", ".", "..", "../x", "/abs", "a/b", "-x", ".hidden", "a b"):
        with pytest.raises(ValueError):
            tr.check_run_name(bad)


def test_resolve_model(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "local.pt").write_bytes(b"x")
    assert tr.resolve_model("local.pt", Path("/w")) == str((tmp_path / "local.pt").resolve())
    assert tr.resolve_model("yolo26s.pt", Path("/w")) == "/w/yolo26s.pt"
    with pytest.raises(FileNotFoundError):
        tr.resolve_model("missing/dir.pt", Path("/w"))


def test_lock_is_exclusive(tmp_path):
    held = tr.acquire_lock(tmp_path)
    with pytest.raises(SystemExit, match="another process"):
        tr.acquire_lock(tmp_path)
    held.close()
    tr.acquire_lock(tmp_path).close()


def test_write_json_atomic_leaves_no_temporary_file(tmp_path):
    f = tmp_path / "state.json"
    tr.write_json_atomic(f, {"a": 1})
    tr.write_json_atomic(f, {"a": 2})
    assert json.loads(f.read_text()) == {"a": 2}
    assert [p.name for p in tmp_path.iterdir()] == ["state.json"]
    (tmp_path / "bad.json").write_text("{")
    with pytest.raises(SystemExit, match="not valid JSON"):
        tr.read_state(tmp_path / "bad.json")


def test_dataset_identity(tmp_path):
    (tmp_path / "data.yaml").write_text("names:\n  0: stem\n")
    a = tr.dataset_identity(tmp_path, {0: "stem"})
    assert a == tr.dataset_identity(tmp_path, {0: "stem"})
    assert a["vocabulary_sha256"] != tr.dataset_identity(tmp_path, {0: "beam"})["vocabulary_sha256"]
    (tmp_path / "data.yaml").write_text("names:\n  0: beam\n")
    assert a["data_yaml_sha256"] != tr.dataset_identity(tmp_path, {0: "stem"})["data_yaml_sha256"]


def _ckpt(resumable=True, step=1200, wandb="w1", identity=IDENTITY, names=NAMES):
    meta = {"step": step, "generation": 3, "wandb_run_id": wandb, **identity}
    return {"resumable": resumable, "meta": meta, "names": names, "epoch": 5}


def test_plan_start_fresh_and_resume():
    assert tr.plan_start({}, None, IDENTITY, NAMES, False)["kind"] == "fresh"
    state = {"wandb_run_id": "w1", "dataset": IDENTITY}
    got = tr.plan_start(state, _ckpt(), IDENTITY, NAMES, False)
    assert got == {
        "kind": "resume",
        "step": 1200,
        "generation": 3,
        "wandb_run_id": "w1",
        "epoch": 5,
    }
    # a lost state file: the checkpoint describes itself
    assert tr.plan_start({}, _ckpt(), IDENTITY, NAMES, False)["kind"] == "resume"


def test_plan_start_refuses():
    state = {"wandb_run_id": "w1", "dataset": IDENTITY}
    other = {"data_yaml_sha256": "z", "vocabulary_sha256": "b"}
    cases = [
        (state, _ckpt(), other, NAMES, "another dataset"),  # state differs from the data
        ({}, _ckpt(identity=other), IDENTITY, NAMES, "another dataset"),  # checkpoint differs
        (state, _ckpt(names={0: "stem"}), IDENTITY, NAMES, "class names"),
        (state, _ckpt(wandb="w2"), IDENTITY, NAMES, "W&B run w2"),
        (state, None, IDENTITY, NAMES, "--restart"),  # W&B history, no checkpoint
        (state, _ckpt(resumable=False), IDENTITY, NAMES, "--restart"),  # stripped last.pt
        ({}, {**_ckpt(), "meta": {}}, IDENTITY, NAMES, "older version"),
    ]
    for st, ck, ident, names, message in cases:
        with pytest.raises(SystemExit, match=message):
            tr.plan_start(st, ck, ident, names, False)
    assert tr.plan_start(state, None, IDENTITY, NAMES, True)["kind"] == "restart"
    with pytest.raises(SystemExit, match="only for runs without"):
        tr.plan_start(state, _ckpt(), IDENTITY, NAMES, True)


def test_half_best_stop():
    assert not tr.half_best_stop(0.40, 0.80)  # equality continues
    assert tr.half_best_stop(0.39, 0.80)
    assert not tr.half_best_stop(0.0, None)
    assert not tr.half_best_stop(float("nan"), 0.8)


def test_checkpoint_meta():
    assert tr.checkpoint_meta({"metrics/x": 1, "scorista_step": 5}) == {"step": 5}
    assert tr.checkpoint_meta(None) == {}


def test_default_optimizer_options():
    args = tr.parse_args(["--data", "d", "--run-name", "r"])
    assert (args.optimizer, args.lr0, args.momentum, args.warmup_bias_lr) == (
        "MuSGD",
        0.005,
        0.9,
        0.0,
    )
    args = tr.parse_args(["--data", "d", "--run-name", "r", "--lr0", "0.01"])
    assert args.lr0 == 0.01


def test_default_workers_leave_room_for_validation(monkeypatch):
    for cpus, workers in (("6", 2), ("8", 2), ("16", 5), ("2", 1)):
        monkeypatch.setenv("SLURM_CPUS_PER_TASK", cpus)
        w = tr.default_workers()
        assert w == workers and 2 * w <= int(cpus)


def test_recalibrate_bn_restores_flags_and_measures_drift():
    torch = pytest.importorskip("torch")

    class Strips:  # items carry uint8 images as the validation transforms produce them
        def __init__(self, n):
            g = torch.Generator().manual_seed(0)
            self.items = [
                torch.randint(0, 256, (3, 8, 8), generator=g, dtype=torch.uint8) for _ in range(n)
            ]
            self.im_files = [f"s{i:03d}.png" for i in range(n)]

        def __len__(self):
            return len(self.items)

        def __getitem__(self, i):
            return {"img": self.items[i]}

    model = torch.nn.Sequential(torch.nn.Conv2d(3, 4, 3), torch.nn.BatchNorm2d(4), torch.nn.ReLU())
    model.train()
    model[2].eval()
    before = [m.training for m in model.modules()]
    ds = Strips(40)
    tr.recalibrate_bn(model, ds, "cpu", n=40, batch_size=16)
    exact = model[1].running_mean.clone()
    assert tr.recalibrate_bn(model, ds, "cpu", n=40, batch_size=16) < 1e-5  # same strips
    model[1].running_mean += 3 * (model[1].running_var + model[1].eps).sqrt()
    assert tr.recalibrate_bn(model, ds, "cpu", n=40, batch_size=16) == pytest.approx(3, rel=1e-4)
    assert torch.allclose(model[1].running_mean, exact)
    assert [m.training for m in model.modules()] == before
    assert model[1].momentum == 0.1
    # the statistics are the mean over all strips, not an exponential average of the batches
    with torch.no_grad():
        x = torch.stack(ds.items).float() / 255
        feats = model[0](x)
    assert torch.allclose(exact, feats.mean((0, 2, 3)), atol=1e-5)
