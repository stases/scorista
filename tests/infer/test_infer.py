"""The ONNX path without ONNX Runtime: decoding of synthetic model outputs, the manifest checks,
the models' pre- and post-processing with stand-in sessions, and the rule that the app's code
imports neither torch nor Ultralytics."""

from __future__ import annotations

import json
import subprocess
import sys

import numpy as np
import pytest
from PIL import Image

from scorista import infer
from scorista.infer import decode
from scorista.layout import predict as lp
from scorista.reader import predict as rp

# ---------------------------------------------------------------- decoding


def raw(boxes, nc):
    """One image of a one-to-many head's output: boxes (cx, cy, w, h, class, score)."""
    out = np.zeros((4 + nc, len(boxes)), np.float32)
    for a, (cx, cy, w, h, c, s) in enumerate(boxes):
        out[:4, a] = cx, cy, w, h
        out[4 + c, a] = s
        if nc > 1:
            out[4 + (c + 1) % nc, a] = s / 3  # a weaker second class
    return out[None]


def test_nms_keeps_the_best_box_per_class_and_drops_low_scores():
    pred = raw(
        [
            (50, 50, 20, 20, 0, 0.9),
            (51, 50, 20, 20, 0, 0.8),  # IoU 0.9 with the first: dropped
            (51, 50, 20, 20, 1, 0.7),  # same place, other class: kept
            (90, 50, 20, 20, 0, 0.6),  # elsewhere: kept
            (10, 10, 4, 4, 2, 0.1),  # not above the threshold
        ],
        nc=3,
    )
    (rows,) = decode.nms_rows(pred, 0.1, 0.7, 300)
    assert rows.dtype == np.float32
    np.testing.assert_allclose(
        rows,
        [[40, 40, 60, 60, 0.9, 0], [41, 40, 61, 60, 0.7, 1], [80, 40, 100, 60, 0.6, 0]],
        rtol=1e-6,
    )


def test_nms_threshold_is_strict_and_max_det_counts_after_nms():
    # two boxes of IoU exactly 0.5: kept at 0.5, dropped below
    pred = raw([(15, 10, 30, 20, 0, 0.9), (25, 10, 30, 20, 0, 0.8)], nc=1)
    assert len(decode.nms_rows(pred, 0.1, 0.5, 300)[0]) == 2
    assert len(decode.nms_rows(pred, 0.1, 0.49, 300)[0]) == 1
    many = raw([(10 + 30 * i, 10, 20, 20, 0, 0.5 + i / 100) for i in range(10)], nc=1)
    (rows,) = decode.nms_rows(many, 0.1, 0.7, 4)
    assert rows[:, 4].tolist() == pytest.approx([0.59, 0.58, 0.57, 0.56])


def test_nms_equal_scores_keep_their_order_and_empty_images_give_no_rows():
    boxes = np.array([[0, 0, 10, 10], [1, 0, 11, 10], [0, 0, 0, 0]], np.float32)
    assert decode.nms(boxes, np.full(3, 0.5, np.float32), 0.5).tolist() == [0, 2]
    pred = np.concatenate([raw([(5, 5, 2, 2, 0, 0.05)], 2), raw([(5, 5, 2, 2, 1, 0.5)], 2)])
    empty, one = decode.nms_rows(pred, 0.1, 0.7, 300)
    assert empty.shape == (0, 6) and one.shape == (1, 6)


def test_input_is_scaled_like_torch():
    batch = np.arange(2 * 4 * 6 * 3, dtype=np.uint8).reshape(2, 4, 6, 3)
    x = infer.to_input(batch)
    assert x.shape == (2, 3, 4, 6) and x.dtype == np.float32
    assert x[1, 2, 3, 5] == np.float32(batch[1, 3, 5, 2]) / np.float32(255)


# ---------------------------------------------------------------- manifest and models


class StubSession:
    """Stands in for an ONNX Runtime session: returns `fn(input)`, records the inputs."""

    def __init__(self, names, fn):
        self.names, self.fn, self.inputs = names, fn, []

    def get_modelmeta(self):
        meta = type("Meta", (), {})()
        meta.custom_metadata_map = {"names": str(dict(enumerate(self.names)))}
        return meta

    def run(self, outputs, feeds):
        assert outputs is None and list(feeds) == ["images"]
        self.inputs.append(feeds["images"])
        return [self.fn(feeds["images"])]


LAYOUT_NAMES = ["system", "staff", "barline"]
READER_NAMES = ["notehead.black_p+00", "notehead.black_p+02", "rest.quarter"]


DELETE = object()


def models_folder(tmp_path, **change):
    folder = tmp_path / "models"
    folder.mkdir(parents=True)
    manifest = {"format": infer.FORMAT, "built": "2026-12-05"}
    for kind, names in (("layout", LAYOUT_NAMES), ("reader", READER_NAMES)):
        (folder / f"{kind}.onnx").write_bytes(kind.encode())
        manifest[kind] = {
            "file": f"{kind}.onnx",
            "name": f"{kind}-test",
            "version": "test",
            "sha256": infer.sha256(folder / f"{kind}.onnx"),
            "input": infer.input_spec(kind),
            "classes": names,
        }
    for path, value in change.items():
        *keys, last = path.split("__")
        target = manifest
        for k in keys:
            target = target[k]
        if value is DELETE:
            del target[last]
        else:
            target[last] = value
    (folder / "manifest.json").write_text(json.dumps(manifest))
    return folder


@pytest.fixture
def stub_sessions(monkeypatch):
    made = {}

    def session(path, threads, provider):
        kind = path.stem
        names = LAYOUT_NAMES if kind == "layout" else READER_NAMES
        made[kind] = StubSession(names, made.get(f"{kind}_fn", lambda x: None))
        return made[kind]

    monkeypatch.setattr(infer, "session", session)
    return made


def test_manifest_problems_are_refused(tmp_path, stub_sessions):
    assert infer.load(models_folder(tmp_path)).names == {
        "layout": "layout-test",
        "reader": "reader-test",
    }
    cases = {
        "format": ({"format": 2}, "format 2"),
        "input": ({"reader__input": {**infer.input_spec("reader"), "nms_iou": 0.5}}, "input"),
        "missing": ({"layout__file": "other.onnx"}, "missing"),
        "lacks": ({"reader__classes": DELETE}, "lacks"),
    }
    for name, (change, words) in cases.items():
        folder = models_folder(tmp_path / name, **change)
        with pytest.raises(infer.ModelsError, match=words):
            infer.load(folder)
    folder = models_folder(tmp_path / "hash")
    (folder / "reader.onnx").write_bytes(b"changed")
    with pytest.raises(infer.ModelsError, match="sha256"):
        infer.load(folder)
    folder = models_folder(tmp_path / "names", reader__classes=READER_NAMES[::-1])
    with pytest.raises(infer.ModelsError, match="class names"):
        infer.load(folder)


def page_with_staff(width=1600, height=900, space=10):
    """A white page with one five-line staff from x 100 to 1500, top line at y 300."""
    page = np.full((height, width), 255, np.uint8)
    for k in range(5):
        page[300 + k * space, 100:1500] = 0
    return Image.fromarray(page)


def test_layout_boxes_come_back_in_page_pixels(tmp_path, stub_sessions):
    def layout_fn(x):
        out = raw([(60, 40, 100, 40, 1, 0.9), (2.5, 2.5, 5, 5, 0, 0.05)], len(LAYOUT_NAMES))
        return out  # a staff, and a box below the score threshold

    stub_sessions["layout_fn"] = layout_fn
    models = infer.load(models_folder(tmp_path))
    page = page_with_staff()
    boxes, space = models.detect_layout(page, space=10.0)
    x = stub_sessions["layout"].inputs[0]
    k = lp.scale_for(page.width, page.height, 10.0)
    assert x.dtype == np.float32 and x.shape[2] % 32 == 0 and x.shape[3] % 32 == 0
    assert x.shape[3] == -(-round(page.width * k) // 32) * 32
    assert space == 10.0 and len(boxes) == 1 and boxes[0]["cls"] == "staff"
    sx = page.width / round(page.width * k)
    sy = page.height / round(page.height * k)
    assert boxes[0]["box"] == pytest.approx([10 * sx, 20 * sy, 110 * sx, 60 * sy])
    assert boxes[0]["score"] == 0.9


def test_reader_windows_are_batched_decoded_and_mapped_to_the_page(tmp_path, stub_sessions):
    # every window: one black notehead at strip column 200, on the top line (strip rows
    # 150..170 around row 160), as raw output of a one-to-many head; a duplicate of it that NMS
    # removes; padding offsets as the validator's letterbox puts the window in the middle
    def reader_fn(x):
        n = x.shape[0]
        out = np.zeros((n, 4 + len(READER_NAMES), 50), np.float32)
        for i in range(n):
            left = (rp.INPUT_WIDTH - widths[len(seen) + i]) // 2
            top = (rp.INPUT_HEIGHT - rp.STRIP_HEIGHT) // 2
            out[i, :4, 0] = [left + 200, top + 160, 20, 20]
            out[i, 4 + 1, 0] = 0.8
            out[i, :4, 1] = [left + 201, top + 160, 20, 20]
            out[i, 4 + 1, 1] = 0.7
        seen.extend(range(n))
        return out

    seen, widths = [], []
    stub_sessions["reader_fn"] = reader_fn
    models = infer.load(models_folder(tmp_path))
    staff = rp.Staff.from_box((100, 300, 1500, 340))
    strip = rp.strip_of(staff)
    from scorista.reader.deepscores_strips import windows

    widths += [w for _, w in windows(strip.width)]
    dets = models.read(page_with_staff(), [staff])
    assert len(stub_sessions["reader"].inputs) == -(-len(widths) // infer.BATCH)
    assert [d["cls"] for d in dets] == ["notehead.black_p+02"] * len(widths)
    first = dets[0]
    assert first["score"] == 0.8 and first["staff"] == 0
    x0, y0, x1, y1 = first["box"]
    assert ((x0 + x1) / 2 - 100) * strip.scale == pytest.approx(200, abs=0.6)
    assert (y0 + y1) / 2 == pytest.approx(300, abs=0.6)  # on the top line


# ---------------------------------------------------------------- imports


def test_the_app_code_imports_neither_torch_nor_ultralytics():
    code = """
import sys
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ("torch", "ultralytics", "torchvision"):
            raise ImportError(f"blocked: {name}")
sys.meta_path.insert(0, Block())
import scorista.pipeline, scorista.service, scorista.service.app, scorista.service.__main__
import scorista.assemble, scorista.stitch, scorista.export, scorista.infer
import scorista.infer.compare, scorista.pipeline.edit, scorista.checks
from scorista.pipeline import load_models
assert not {"torch", "ultralytics"} & set(sys.modules), sorted(sys.modules)
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_load_models_picks_onnx_by_manifest_and_names_what_is_missing(tmp_path, stub_sessions):
    from scorista.pipeline import load_models

    assert isinstance(load_models(models_folder(tmp_path)), infer.Models)
    with pytest.raises(FileNotFoundError, match="manifest.json"):
        load_models(tmp_path / "empty")


def test_provider_comes_from_the_environment_and_coreml_needs_macos(tmp_path, monkeypatch):
    folder = models_folder(tmp_path)
    monkeypatch.setattr(sys, "platform", "linux")
    for value, words in (("coreml", "only on macOS"), ("gpu", "one of")):
        monkeypatch.setenv("SCORISTA_PROVIDER", value)
        with pytest.raises(infer.ModelsError, match=words):
            infer.load(folder)


def run_python(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)


def test_telemetry_is_off_before_onnxruntime_is_imported():
    code = """
import os, sys
from pathlib import Path
seen = []
class Hook:
    def find_spec(self, name, path=None, target=None):
        if name == "onnxruntime":
            seen.append(os.environ.get("ORT_DISABLE_TELEMETRY"))
            raise ImportError("stand-in")
sys.meta_path.insert(0, Hook())
from scorista import infer
try:
    infer.session(Path("x.onnx"), None, "cpu")
except ImportError:
    pass
assert seen == ["1"], seen
"""
    result = run_python(code)
    assert result.returncode == 0, result.stderr
    code = """
import sys, types
from pathlib import Path
sys.modules["onnxruntime"] = types.ModuleType("onnxruntime")
from scorista import infer
try:
    infer.session(Path("x.onnx"), None, "cpu")
except infer.ModelsError as e:
    assert "telemetry" in str(e)
else:
    raise AssertionError("no error")
"""
    result = run_python(code)
    assert result.returncode == 0, result.stderr


def test_threads_default_to_the_cores_at_most_eight(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(infer.os, "sched_getaffinity", lambda pid: set(range(12)), raising=False)
    assert infer.cores() == 12 and min(infer.cores(), infer.MAX_THREADS) == 8


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_cores_never_fails_with_a_bare_path(monkeypatch, platform):
    """The engine of the app runs with a bare PATH (Finder, the smoke test): no lookup by name."""
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(infer.sys, "platform", platform)
    assert infer.cores() >= 1

    def missing(*args, **kwargs):
        raise FileNotFoundError(args[0][0])

    monkeypatch.setattr(infer.subprocess, "run", missing)
    assert infer.cores() >= 1
