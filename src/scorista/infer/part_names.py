"""Read one instrument label with the optional Latin PP-OCRv5 recognizer."""

from __future__ import annotations

import math

import cv2
import numpy as np
from PIL import Image

from scorista.stitch.instruments import LABEL_MODEL, instrument

WEIGHTS = "614ffc2d6d3902d360fad7f1b0dd455ee45e877069d14c4e51a99dc4ef144409"
DICTIONARY = "3c0a8a79b612653c25f765271714f71281e4e955962c153e272b7b8c1d2b13ff"


def name_crop(image, box):
    x, y, r, b = box
    pad = (b - y) * 0.18
    return image.crop(
        (
            max(0, int(x - pad)),
            max(0, int(y - pad)),
            min(image.width, int(r + pad + 1)),
            min(image.height, int(b + pad + 1)),
        )
    )


class LabelReader:
    def __init__(self, folder):
        from . import ModelsError, model_file, session, sha256

        for file, digest in (("rec.onnx", WEIGHTS), ("dict.txt", DICTIONARY)):
            if sha256(model_file(folder, file)) != digest:
                raise ModelsError(f"instrument label recognizer: wrong checksum for {file}")
        self.alphabet = ["", *(folder / "dict.txt").read_text(encoding="utf-8").splitlines(), " "]
        self.net = session(folder / "rec.onnx", 1, "cpu")

    def read(self, crop):
        """Decode the CTC path and take the weakest non-space character probability."""
        if not crop.height or not crop.width:
            return "", 0.0
        width = math.ceil(48 * crop.width / crop.height)
        if not 3 <= width <= 640:
            return "", 0.0
        gray = np.asarray(crop.resize((width, 48), Image.Resampling.BILINEAR), dtype=np.float32)
        # PP-OCR pads to at least 320 with zero *after* normalizing to [-1, 1].
        x = np.zeros((1, 3, 48, max(320, width)), dtype=np.float32)
        x[:, :, :, :width] = gray / 127.5 - 1
        probs = self.net.run(None, {"x": x})[0][0]
        ids = probs.argmax(axis=1)
        keep = (ids != 0) & np.r_[True, ids[1:] != ids[:-1]]
        letters = ids[keep]
        if not len(letters):
            return "", 0.0
        return "".join(self.alphabet[i] for i in letters), float(
            probs[keep, letters][letters != len(self.alphabet) - 1].min(initial=1.0)
        )


def near_owner(box, label, staff, system):
    """Inside the owner's left margin, beside its lines or centred on its piano/harp brace."""
    x0, y0, x1, y1 = box
    x, y = (x0 + x1) / 2, (y0 + y1) / 2
    space = staff["staff_space"]
    left, centre = staff["lines"][2][0]
    if x > left + space or x1 < left - 24 * space:
        return False
    if abs(y - centre) <= 2.5 * space:
        return True
    if label.family in ("piano", "harp"):
        for group in system["groups"]:
            if (
                group["kind"] == "brace"
                and len(group["staves"]) == 2
                and staff["id"] in group["staves"]
            ):
                mid = (
                    sum(s["lines"][2][0][1] for s in system["staves"] if s["id"] in group["staves"])
                    / 2
                )
                if abs(y - mid) <= 2 * space:
                    return True
    return False


def single_pitch_letter(crop, words, index):
    """Check that the natural key token has just one glyph; CTC can omit a music accidental."""
    _, ink = cv2.threshold(np.asarray(crop), 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink)
    boxes = sorted(
        (x, x + w, h) for x, _, w, h, area in stats[1:] if area >= max(2, crop.height**2 * 0.0008)
    )
    if not boxes:
        return False
    # Word spaces should be the widest gaps between occupied columns. A detached
    # flat inside the pitch token then contributes a second connected component.
    end = boxes[0][1]
    gaps = []
    for i, (left, right, _) in enumerate(boxes[1:], 1):
        gaps.append((left - end, i))
        end = max(end, right)
    boundaries = sorted(gaps, reverse=True)[: len(words) - 1]
    if len(boundaries) != len(words) - 1 or any(gap < crop.height * 0.10 for gap, _ in boundaries):
        return False
    edges = [0, *sorted(i for _, i in boundaries), len(boxes)]
    token = boxes[edges[index] : edges[index + 1]]
    if len(token) != 1:
        return False
    left, right, height = token[0]
    return bool((right - left) / height <= 1.25)


def accept(string, confidence, box, staff, system, crop):
    label = instrument(string)
    if not label or confidence < (0.99 if label.key else 0.90):
        return False
    if not near_owner(box, label, staff, system):
        return False
    words = [word.rstrip(".") for word in string.casefold().split()]
    if label.key == "b" and not ("klarinette" in words and "in" in words):
        return False
    if label.key and len(label.key) == 1 and "la" not in words:
        return label.key in words and single_pitch_letter(crop, words, words.index(label.key))
    return True


def transcribe(image, layout, reader):
    owners = {st["id"]: (st, sy) for sy in layout["systems"] for st in sy["staves"]}
    result = []
    for t in layout["text_blocks"]:
        if t["role"] != "instrument_name" or t["owner"] not in owners:
            continue
        crop = name_crop(image, t["box"])
        string, confidence = reader.read(crop)
        string = " ".join(string.split())
        if accept(string, confidence, t["box"], *owners[t["owner"]], crop):
            result.append(
                {
                    "block": t["id"],
                    "string": string,
                    "role": "instrument_name",
                    "by": "model",
                    "score": round(confidence, 4),
                }
            )
    return {
        "format": "scorista-text",
        "version": 1,
        "page": layout["page"],
        "kind": "prediction",
        "producer": {"kind": "model", "name": LABEL_MODEL, "version": WEIGHTS[:12]},
        "edited_by": [],
        "blocks": result,
    }
