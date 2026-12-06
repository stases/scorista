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
    """Stands in for an ONNX Runtime session of an exported file: one input `images`, one
    output (batch, 4 + classes, anchors); returns `fn(input)` and records the inputs."""

    def __init__(self, names, fn, out_shape=None, meta=None):
        self.names, self.fn, self.inputs = names, fn, []
        self.out_shape = out_shape or ["batch", 4 + len(names), "anchors"]
        self.meta = {"names": str(dict(enumerate(names))), "end2end": "False", "stride": "32"}
        self.meta.update(meta or {})

    def get_modelmeta(self):
        meta = type("Meta", (), {})()
        meta.custom_metadata_map = self.meta
        return meta

    def get_inputs(self):
        return [type("Arg", (), {"name": "images", "shape": ["batch", 3, "height", "width"]})()]

    def get_outputs(self):
        return [type("Arg", (), {"name": "output0", "shape": self.out_shape})()]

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
        made[kind] = StubSession(
            names, made.get(f"{kind}_fn", lambda x: None), **made.get(f"{kind}_graph", {})
        )
        return made[kind]

    monkeypatch.setattr(infer, "session", session)
    return made


def test_manifest_problems_are_refused(tmp_path, stub_sessions):
    assert infer.load(models_folder(tmp_path)).names == {
        "layout": "layout-test",
        "reader": "reader-test",
    }
    cases = {
        "format": ({"format": 2}, "format 1"),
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


def test_malformed_manifests_and_files_outside_the_folder_are_refused(tmp_path, stub_sessions):
    outside = tmp_path / "outside.onnx"
    outside.write_bytes(b"layout")
    cases = {
        "parent": ({"layout__file": "../outside.onnx"}, "not a file name"),
        "absolute": ({"layout__file": str(outside)}, "not a file name"),
        "type": ({"reader": "reader.onnx"}, "not an object"),
        "classes": ({"reader__classes": 3}, "wrong type"),
        "names": ({"reader__classes": [1, 2, 3]}, "not all names"),
        "sha": ({"layout__sha256": None}, "wrong type"),
    }
    for name, (change, words) in cases.items():
        with pytest.raises(infer.ModelsError, match=words):
            infer.load(models_folder(tmp_path / name, **change))
    folder = models_folder(tmp_path / "link")
    (folder / "layout.onnx").unlink()
    (folder / "layout.onnx").symlink_to(outside)
    with pytest.raises(infer.ModelsError, match="out of the folder"):
        infer.load(folder)
    (tmp_path / "list").mkdir()
    (tmp_path / "list" / "manifest.json").write_text("[1]")
    with pytest.raises(infer.ModelsError, match="not a manifest"):
        infer.load(tmp_path / "list")


def test_a_graph_other_than_the_one_to_many_head_is_refused(tmp_path, stub_sessions):
    folder = models_folder(tmp_path)
    for graph, words in (
        ({"out_shape": [1, 300, 6]}, "outputs"),  # an end-to-end table
        ({"meta": {"end2end": "True"}}, "end2end"),
        ({"meta": {"stride": "16"}}, "stride"),
    ):
        stub_sessions["reader_graph"] = graph
        with pytest.raises(infer.ModelsError, match=words):
            infer.load(folder)
    stub_sessions["reader_graph"] = {"meta": {"names": "{0: 'a',"}}
    with pytest.raises(infer.ModelsError, match="unreadable"):
        infer.load(folder)


def page_with_staff(width=1600, height=900, space=10):
    """A white page with one five-line staff from x 100 to 1500, top line at y 300."""
    page = np.full((height, width), 255, np.uint8)
    for k in range(5):
        page[300 + k * space, 100:1500] = 0
    return Image.fromarray(page)


def test_layout_boxes_come_back_in_page_pixels(tmp_path, stub_sessions):
    def layout_fn(x):  # a staff, a box below 0.1, a barline at 0.15
        boxes = [(60, 40, 100, 40, 1, 0.9), (2.5, 2.5, 5, 5, 0, 0.05), (300, 300, 20, 20, 2, 0.15)]
        return raw(boxes, len(LAYOUT_NAMES))

    stub_sessions["layout_fn"] = layout_fn
    models = infer.load(models_folder(tmp_path))
    page = page_with_staff()
    boxes, space = models.detect_layout(page, space=10.0)
    x = stub_sessions["layout"].inputs[0]
    k = lp.scale_for(page.width, page.height, 10.0)
    assert x.dtype == np.float32 and x.shape[2] % 32 == 0 and x.shape[3] % 32 == 0
    assert x.shape[3] == -(-round(page.width * k) // 32) * 32
    assert space == 10.0 and [b["cls"] for b in boxes] == ["staff", "barline"]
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
    # the padding is undone exactly: strip column 200, row 160 (the top line, y 300)
    assert ((x0 + x1) / 2 - 100) * strip.scale == pytest.approx(200, abs=0.01)
    assert (y0 + y1) / 2 == pytest.approx(300, abs=0.01)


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


def test_a_broken_label_recognizer_leaves_generic_part_names(tmp_path, stub_sessions):
    folder = models_folder(tmp_path)
    (folder / "latin-v5").mkdir()
    assert not hasattr(infer.load(folder), "label_reader")  # files missing
    (folder / "latin-v5" / "rec.onnx").write_bytes(b"other weights")
    (folder / "latin-v5" / "dict.txt").write_text("a\n")
    assert not hasattr(infer.load(folder), "label_reader")  # wrong checksums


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


def test_cores_on_macos_run_no_program(monkeypatch):
    """The engine may start with no PATH: counting cores must not call a program."""
    import subprocess

    def no_program(*a, **k):
        raise AssertionError("a program was run")

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delattr(infer.os, "sched_getaffinity", raising=False)
    monkeypatch.setattr(infer.os, "cpu_count", lambda: 10)
    monkeypatch.setattr(subprocess, "run", no_program)
    assert infer.cores() == 10


def test_padding_offsets_are_undone_exactly():
    window = np.zeros((rp.STRIP_HEIGHT, 1000), np.uint8)
    _, left, top = rp.pad_window(window)
    assert (left, top) == (140, 8)
    rows = np.array([[left + 200, top + 150, left + 220, top + 170, 0.9, 1]], np.float32)
    (back,) = rp.unpad([rows], [(left, top)])
    assert back[0, :4].tolist() == [200, 150, 220, 170]


def test_the_score_threshold_is_strict_at_0_1():
    at = np.float32(lp.SCORE_MIN)
    above = np.nextafter(at, np.float32(1))
    pred = raw([(10, 10, 4, 4, 0, at), (50, 10, 4, 4, 0, above)], 1)
    (rows,) = decode.nms_rows(pred, lp.SCORE_MIN, 0.7, 300)
    assert rows[:, 4].tolist() == [above]


def test_sessions_are_capped_at_eight_threads_and_never_fall_back(monkeypatch, tmp_path):
    import types

    made = {}

    class Options:
        pass

    class Session:
        def __init__(self, path, opts, providers):
            made.update(opts=opts, providers=providers, fallback=True)

        def get_providers(self):
            return made["providers"]

        def disable_fallback(self):
            made["fallback"] = False

    fake = types.SimpleNamespace(
        SessionOptions=Options,
        InferenceSession=Session,
        get_available_providers=lambda: ["CPUExecutionProvider"],
    )
    monkeypatch.setitem(sys.modules, "onnxruntime", fake)
    infer.session(tmp_path / "x.onnx", 96, "cpu")
    assert made["opts"].intra_op_num_threads == 8 and made["fallback"] is False
    assert made["opts"].enable_cpu_mem_arena is False
    assert infer.thread_count(None) == min(infer.cores(), 8) and infer.thread_count(3) == 3


def test_opencv_gets_the_same_thread_cap(tmp_path, stub_sessions, monkeypatch):
    import cv2

    seen = []
    monkeypatch.setattr(cv2, "setNumThreads", seen.append)
    infer.load(models_folder(tmp_path), threads=96)
    assert seen == [8]


def test_the_provider_check_needs_kernels_on_the_provider():
    from scorista.infer.compare import node_share, provider_ran

    cpu, coreml = "CPUExecutionProvider", "CoreMLExecutionProvider"
    events = [
        {"cat": "Node", "name": "a_kernel_time", "dur": 5, "args": {"provider": cpu}},
        {"cat": "Node", "name": "a_fence_before", "dur": 1, "args": {"provider": coreml}},
        {"cat": "Session", "name": "model_run", "dur": 9},
        {"cat": "Node", "name": "CoreML_0_kernel_time", "dur": 7, "args": {"provider": coreml}},
    ]
    share = node_share(events)
    assert share == {cpu: {"kernels": 1, "us": 5}, coreml: {"kernels": 1, "us": 7}}
    assert provider_ran(share, coreml)
    assert not provider_ran(node_share(events[:3]), coreml)
