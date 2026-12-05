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

import ast
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

from scorista.layout import predict as lp
from scorista.reader import predict as rp

from .decode import end2end_rows, nms_rows

FORMAT = 1
MANIFEST = "manifest.json"
PROVIDERS = {"cpu": ["CPUExecutionProvider"], "coreml": ["CoreMLExecutionProvider"]}
LAYOUT_STRIDES = (8, 16, 32)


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
            "output": "one-to-one head: (1, max_det, 6) x0 y0 x1 y1 score class",
            "max_det": lp.MAX_DET,
        }
    return {
        "shape": ["batch", 3, rp.INPUT_HEIGHT, rp.INPUT_WIDTH],
        "channels": "grey strip window repeated as RGB, values / 255",
        "pad_value": rp.PAD_VALUE,
        "output": "one-to-many head: (batch, 4 + classes, anchors) cx cy w h scores",
        "nms_iou": rp.NMS_IOU,
        "max_det": rp.MAX_DET,
        "batch": rp.BATCH,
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
    try:
        manifest = json.loads((folder / MANIFEST).read_text())
    except (OSError, ValueError) as e:
        raise ModelsError(f"{folder / MANIFEST}: {e}") from e
    if manifest.get("format") != FORMAT:
        raise ModelsError(f"{folder / MANIFEST}: format {manifest.get('format')!r}, not {FORMAT}")
    for kind in ("layout", "reader"):
        m = manifest.get(kind)
        missing = {"file", "name", "version", "sha256", "input", "classes"} - set(m or {})
        if missing:
            raise ModelsError(f"{folder / MANIFEST}: {kind} lacks {sorted(missing)}")
        if m["input"] != input_spec(kind):
            raise ModelsError(
                f"{folder / MANIFEST}: {kind} input {m['input']} is not what this "
                f"code feeds and decodes ({input_spec(kind)})"
            )
        path = folder / m["file"]
        if not path.is_file():
            raise ModelsError(f"{path}: missing")
        if sha256(path) != m["sha256"]:
            raise ModelsError(f"{path}: sha256 differs from the manifest")
    return manifest


def session(path: Path, threads: int | None, provider: str):
    import onnxruntime as ort

    if provider not in PROVIDERS:
        raise ModelsError(f"provider {provider!r}: one of {sorted(PROVIDERS)}")
    wanted = PROVIDERS[provider][0]
    if wanted not in ort.get_available_providers():
        raise ModelsError(f"{wanted} is not available in this onnxruntime")
    opts = ort.SessionOptions()
    if threads:
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
    return ort.InferenceSession(
        str(path), opts, providers=list(dict.fromkeys([wanted, "CPUExecutionProvider"]))
    )


def class_names(sess) -> list[str]:
    """The class names Ultralytics stored in an exported file, in index order."""
    names = ast.literal_eval(sess.get_modelmeta().custom_metadata_map.get("names", "{}"))
    return [names[i] for i in range(len(names))]


def load(folder: str | Path, threads: int | None = None, provider: str = "cpu") -> Models:
    """The two models of a models folder. `threads`: ONNX Runtime's threads per model call
    (default: its own choice, the physical cores); `provider`: "cpu", or "coreml" on macOS
    (not yet shown to give the same results; docs/app/models.md)."""
    folder = Path(folder)
    manifest = read_manifest(folder)
    sessions = {}
    for kind in ("layout", "reader"):
        sess = session(folder / manifest[kind]["file"], threads, provider)
        if class_names(sess) != manifest[kind]["classes"]:
            raise ModelsError(
                f"{folder / manifest[kind]['file']}: class names differ from the manifest"
            )
        sessions[kind] = sess
    return Models(manifest, sessions["layout"], sessions["reader"])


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
        batch = pad_for_topk(batch, lp.MAX_DET)
        (pred,) = self.layout.run(None, {"images": to_input(batch)})
        rows = end2end_rows(pred, lp.SCORE_MIN, lp.MAX_DET)[0]
        return lp.to_page(rows, self.layout_classes, gray.size, size), space

    def read(self, gray: Image.Image, staves: list) -> list[dict]:
        """Reader detections on the strips of `staves`, as
        `scorista.reader.predict.Reader.read_page`."""
        return rp.read_page(gray, staves, self.detect_windows, self.reader_classes)

    def detect_windows(self, windows: list[np.ndarray], score_min: float) -> list[np.ndarray]:
        out = []
        for start in range(0, len(windows), rp.BATCH):
            batch, pads = rp.window_batch(windows[start : start + rp.BATCH])
            (pred,) = self.reader.run(None, {"images": to_input(batch)})
            out += rp.unpad(nms_rows(pred, score_min, rp.NMS_IOU, rp.MAX_DET), pads)
        return out


def to_input(batch: np.ndarray) -> np.ndarray:
    """uint8 (n, h, w, 3) to the networks' float32 (n, 3, h, w) in [0, 1], as torch does it."""
    return np.ascontiguousarray(batch.transpose(0, 3, 1, 2)).astype(np.float32) / np.float32(255)


def pad_for_topk(batch: np.ndarray, k: int) -> np.ndarray:
    """The exported one-to-one head takes the top `k` anchors; an image too small to have that
    many is padded further at the bottom (only images of a few hundred pixels)."""
    _, h, w, _ = batch.shape
    extra = 0
    while sum(((h + extra) // s) * (w // s) for s in LAYOUT_STRIDES) < k:
        extra += LAYOUT_STRIDES[-1]
    if not extra:
        return batch
    return np.pad(batch, ((0, 0), (0, extra), (0, 0), (0, 0)), constant_values=lp.PAD_VALUE)
