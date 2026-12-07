"""The layout model and the symbol reader as ONNX files on ONNX Runtime, without torch.

    models = load(folder)                       # folder: manifest.json, layout.onnx, reader.onnx
    boxes, space = models.detect_layout(gray)   # as scorista.pipeline.Models
    detections = models.read(gray, staves)

`load` checks the manifest (format number, the input each model expects, the files' sha256 and
the class names stored in each file) and fails with `ModelsError` on any difference. The pre-
and post-processing are those of the torch path (`scorista.layout.predict`,
`scorista.reader.predict`); only the network runs here, and the decoding of its output
(`decode`). docs/app/models.md has the export, the parity with the torch path and the speed.
"""

from __future__ import annotations

import os
import sys

# ONNX Runtime 1.32 sends usage telemetry (process path, OS, CPU, memory, model file and graph
# names, run counts, a device id kept under ~/.cache/Microsoft) to a Microsoft collector unless
# this is set before it is imported. The app must never contact a network.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
ORT_BEFORE = "onnxruntime" in sys.modules  # imported before this module: telemetry may be on

import ast  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from scorista.layout import predict as lp  # noqa: E402
from scorista.reader import predict as rp  # noqa: E402

from .decode import nms_rows  # noqa: E402

FORMAT = 1
MANIFEST = "manifest.json"
PROVIDERS = {"cpu": "CPUExecutionProvider", "coreml": "CoreMLExecutionProvider"}
PROVIDER_VARIABLE = "SCORISTA_PROVIDER"  # cpu (default) or coreml
# Reader windows per call. Memory grows with the batch and speed does not (docs/app/models.md:
# whole-page peak 1.3 GB at 1 without the memory arena, 4.6 GB at 16 with it, the torch path's
# batch; 4 cores, 7.6 s and 8.0 s a page); the results do not depend on it.
BATCH = 1
MAX_THREADS = 8  # ONNX Runtime threads per call at most


class ModelsError(ValueError):
    """A models folder that does not hold what its manifest promises."""


def input_spec(kind: str) -> dict:
    """What each model expects and returns: written into the manifest at export and compared
    with it at load, so that a folder made for other pre- or post-processing is refused."""
    if kind == "layout":
        return {
            "shape": [1, 3, "height", "width"],
            "channels": "grey page repeated as RGB, values / 255",
            "staff_space": lp.STAFF_SPACE,
            "max_side": lp.MAX_SIDE,
            "pad_to": 32,
            "pad_value": lp.PAD_VALUE,
            "output": "one-to-many head: (1, 4 + classes, anchors) cx cy w h scores",
            "nms_iou": lp.NMS_IOU,
            "max_det": lp.MAX_DET,
        }
    return {
        "shape": ["batch", 3, rp.INPUT_HEIGHT, rp.INPUT_WIDTH],
        "channels": "grey strip window repeated as RGB, values / 255",
        "pad_value": rp.PAD_VALUE,
        "output": "one-to-many head: (batch, 4 + classes, anchors) cx cy w h scores",
        "nms_iou": rp.NMS_IOU,
        "max_det": rp.MAX_DET,
    }


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_manifest(folder: Path) -> dict:
    """The manifest of a models folder, checked against the files and this code."""
    folder = Path(folder)
    where = folder / MANIFEST
    try:
        manifest = json.loads(where.read_text())
    except (OSError, ValueError) as e:
        raise ModelsError(f"{where}: {e}") from e
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise ModelsError(f"{where}: not a manifest of format {FORMAT}")
    for kind in ("layout", "reader"):
        m = manifest.get(kind)
        if not isinstance(m, dict):
            raise ModelsError(f"{where}: {kind} is not an object")
        missing = {"file", "name", "version", "sha256", "input", "classes"} - set(m)
        if missing:
            raise ModelsError(f"{where}: {kind} lacks {sorted(missing)}")
        if not all(isinstance(m[k], str) for k in ("file", "name", "version", "sha256")) or not (
            isinstance(m["classes"], list) and m["classes"]
        ):
            raise ModelsError(f"{where}: {kind} has fields of the wrong type")
        if not all(isinstance(c, str) for c in m["classes"]):
            raise ModelsError(f"{where}: {kind} classes are not all names")
        if m["input"] != input_spec(kind):
            raise ModelsError(
                f"{where}: {kind} input {m['input']} is not what this "
                f"code feeds and decodes ({input_spec(kind)})"
            )
        path = model_file(folder, m["file"])
        if sha256(path) != m["sha256"]:
            raise ModelsError(f"{path}: sha256 differs from the manifest")
    return manifest


def model_file(folder: Path, name: str) -> Path:
    """A model file named in a manifest: a plain file name in the folder itself, also after
    links are followed."""
    if Path(name).name != name or name in ("", ".", ".."):
        raise ModelsError(f"{folder / MANIFEST}: file {name!r} is not a file name in the folder")
    path = folder / name
    if not path.is_file():
        raise ModelsError(f"{path}: missing")
    if path.resolve().parent != folder.resolve():
        raise ModelsError(f"{path}: leads out of the folder")
    return path


def check_graph(sess, kind: str, classes: list[str]) -> None:
    """The file's graph is what the decoding expects: one input `images` (batch, 3, h, w), one
    output (batch, 4 + classes, anchors) of the one-to-many head, stride 32, not end-to-end."""
    inputs, outputs = sess.get_inputs(), sess.get_outputs()
    meta = sess.get_modelmeta().custom_metadata_map
    problems = []
    if len(inputs) != 1 or inputs[0].name != "images" or len(inputs[0].shape) != 4:
        problems.append(f"inputs {[(i.name, i.shape) for i in inputs]}")
    elif inputs[0].shape[1] != 3:
        problems.append(f"input channels {inputs[0].shape[1]}")
    if len(outputs) != 1 or len(outputs[0].shape) != 3 or outputs[0].shape[1] != 4 + len(classes):
        problems.append(f"outputs {[(o.name, o.shape) for o in outputs]}, {len(classes)} classes")
    if meta.get("end2end") != "False" or meta.get("stride") != "32":
        problems.append(f"end2end {meta.get('end2end')!r}, stride {meta.get('stride')!r}")
    if problems:
        raise ModelsError(f"{kind}: the graph is not what scorista.infer decodes: {problems}")


def thread_count(threads: int | None) -> int:
    """Threads per call: as asked or the cores this process may use, at most MAX_THREADS."""
    return max(1, min(threads or cores(), MAX_THREADS))


def session(path: Path, threads: int | None, provider: str, profile: str | None = None):
    """An ONNX Runtime session on `provider`. CoreML: only on macOS and only when this
    onnxruntime has it; nodes it cannot run go to the CPU inside the session, as ONNX Runtime
    always does, but the session never falls back to the CPU provider alone, neither when it
    is made nor when a run fails. `profile`: a file prefix for ONNX Runtime's profile of the
    runs (which provider ran which node; `scorista.infer.compare`)."""
    if provider not in PROVIDERS:
        raise ModelsError(f"provider {provider!r}: one of {sorted(PROVIDERS)}")
    wanted = PROVIDERS[provider]
    if provider == "coreml" and sys.platform != "darwin":
        raise ModelsError("the CoreML provider runs only on macOS")
    if ORT_BEFORE:
        raise ModelsError("onnxruntime was imported before scorista.infer: its telemetry is on")
    import onnxruntime as ort

    if wanted not in ort.get_available_providers():
        raise ModelsError(f"{wanted} is not available in this onnxruntime")
    opts = ort.SessionOptions()
    opts.enable_cpu_mem_arena = False  # memory back after each call (a third less peak, 3% slower)
    opts.intra_op_num_threads = thread_count(threads)
    opts.inter_op_num_threads = 1
    if profile:
        opts.enable_profiling = True
        opts.profile_file_prefix = profile
    sess = ort.InferenceSession(
        str(path), opts, providers=list(dict.fromkeys([wanted, "CPUExecutionProvider"]))
    )
    if sess.get_providers()[0] != wanted:
        raise ModelsError(f"{path.name}: {wanted} was not taken ({sess.get_providers()})")
    sess.disable_fallback()  # a failed run raises instead of running again on the CPU alone
    return sess


def cores() -> int:
    """Cores this process may use: on Linux the CPUs of the process's affinity (a Slurm job's
    CPUs), elsewhere all (on Apple silicon every core is a physical one). Runs no program, so
    it needs no PATH."""
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0))
    return os.cpu_count() or 1


def class_names(sess) -> list[str]:
    """The class names Ultralytics stored in an exported file, in index order."""
    try:
        names = ast.literal_eval(sess.get_modelmeta().custom_metadata_map.get("names", "{}"))
        return [names[i] for i in range(len(names))]
    except (ValueError, SyntaxError, KeyError, TypeError) as e:
        raise ModelsError(f"class names stored in the file are unreadable: {e}") from e


def load(folder: str | Path, threads: int | None = None, provider: str | None = None) -> Models:
    """The two models of a models folder. `threads`: ONNX Runtime's threads per model call
    (default: the cores this process may use), at most MAX_THREADS, for OpenCV as well.
    `provider`: "cpu" or "coreml" (macOS; not yet shown to give the same results,
    docs/app/models.md), by default from the environment variable SCORISTA_PROVIDER, else
    "cpu"."""
    import cv2

    folder = Path(folder)
    provider = provider or os.environ.get(PROVIDER_VARIABLE) or "cpu"
    manifest = read_manifest(folder)
    cv2.setNumThreads(thread_count(threads))  # the strips of scans (cv2.remap)
    sessions = {}
    for kind in ("layout", "reader"):
        sess = session(folder / manifest[kind]["file"], threads, provider)
        if class_names(sess) != manifest[kind]["classes"]:
            raise ModelsError(
                f"{folder / manifest[kind]['file']}: class names differ from the manifest"
            )
        check_graph(sess, kind, manifest[kind]["classes"])
        sessions[kind] = sess
    models = Models(manifest, sessions["layout"], sessions["reader"])
    if (folder / "latin-v5").is_dir():
        from .part_names import LabelReader

        try:
            models.label_reader = LabelReader(folder / "latin-v5")
        except ModelsError as e:  # the parts keep their generic names
            print(f"instrument names are not read: {e}", file=sys.stderr)
    return models


class Models:
    """The two models with the calls of `scorista.pipeline.Models`."""

    def __init__(self, manifest: dict, layout, reader):
        self.manifest = manifest
        self.layout, self.reader = layout, reader
        self.names = {"layout": manifest["layout"]["name"], "reader": manifest["reader"]["name"]}
        self.layout_classes = dict(enumerate(manifest["layout"]["classes"]))
        self.reader_classes = dict(enumerate(manifest["reader"]["classes"]))

    def detect_layout(self, gray: Image.Image, space: float | None = None):
        """([{cls, box, score}] in page pixels, staff space used), as
        `scorista.layout.predict.LayoutModel.detect`."""
        gray = gray.convert("L")
        batch, size, space = lp.prepare(gray, space, 32)
        (pred,) = self.layout.run(None, {"images": to_input(batch)})
        rows = nms_rows(pred, lp.SCORE_MIN, lp.NMS_IOU, lp.MAX_DET)[0]
        return lp.to_page(rows, self.layout_classes, gray.size, size), space

    def read(self, gray: Image.Image, staves: list) -> list[dict]:
        """Reader detections on the strips of `staves`, as
        `scorista.reader.predict.Reader.read_page`."""
        return rp.read_page(gray, staves, self.detect_windows, self.reader_classes)

    def detect_windows(self, windows: list[np.ndarray], score_min: float) -> list[np.ndarray]:
        out = []
        for start in range(0, len(windows), BATCH):
            batch, pads = rp.window_batch(windows[start : start + BATCH])
            (pred,) = self.reader.run(None, {"images": to_input(batch)})
            out += rp.unpad(nms_rows(pred, score_min, rp.NMS_IOU, rp.MAX_DET), pads)
        return out


def to_input(batch: np.ndarray) -> np.ndarray:
    """uint8 (n, h, w, 3) to the networks' float32 (n, 3, h, w) in [0, 1], as torch does it."""
    return np.ascontiguousarray(batch.transpose(0, 3, 1, 2)).astype(np.float32) / np.float32(255)
