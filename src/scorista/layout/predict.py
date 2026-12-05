"""Run the layout detector on a whole page and return its boxes in page pixels.

The detector was trained on pages with a staff space of 7 to 12 px and a long side of at most
1920 px (`scorista.layout.dataset`). A page is scaled so that its staff space, measured from
the image (`estimate_staff_space`, no labels), becomes `STAFF_SPACE`, and further down if its
long side would exceed `MAX_SIDE`; it is padded at the bottom and right to the stride and run
as `scorista.layout.train` runs the real validation scans: the model's own head (one-to-one,
no NMS, when the checkpoint's head says end-to-end; the layout checkpoints of 2026-12-05 do
not, and get class-aware NMS at IoU `NMS_IOU`), at most `MAX_DET` boxes. Boxes are scaled back
to the page.

    python -m scorista.layout.predict --weights W.pt --image PAGE.png --out OUT.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

STAFF_SPACE = 9.0  # px; as the real scans in training (scorista.layout.real)
MAX_SIDE = 1920
MAX_DET = 800
SCORE_MIN = 0.1
NMS_IOU = 0.7  # when the checkpoint's head is not end-to-end (both checkpoints of 2026-12-05)
PAD_VALUE = 114


class NoStaffLines(ValueError):
    """A page without staff lines (a title page, a preface, a blank page)."""


def estimate_staff_space(gray: np.ndarray, columns: int = 400) -> float:
    """Staff space of a page in pixels from vertical runs of ink: the most frequent length of
    an ink run plus the paper run after it, over `columns` evenly spaced columns (the staff
    lines, one line and one gap, dominate)."""
    ink = np.asarray(gray) < 128
    h, w = ink.shape
    counts: Counter = Counter()
    for x in np.linspace(0, w - 1, min(columns, w)).astype(int):
        col = ink[:, x].astype(np.int8)
        edges = np.flatnonzero(np.diff(np.concatenate(([0], col, [0]))))
        starts = edges[0::2]  # where ink runs start
        if len(starts) < 2:
            continue
        pitch = starts[1:] - starts[:-1]  # ink run plus the paper after it
        counts.update(p for p in pitch.tolist() if 3 <= p <= h // 20)
    if not counts:
        raise NoStaffLines("no staff lines found")
    best = max(counts, key=lambda p: (counts[p - 1] + counts[p] + counts[p + 1], counts[p]))
    near = {p: counts[p] for p in (best - 1, best, best + 1)}
    return sum(p * n for p, n in near.items()) / sum(near.values())


def scale_for(width: int, height: int, space: float) -> float:
    """The factor that brings the staff space to STAFF_SPACE, capped by MAX_SIDE."""
    return min(STAFF_SPACE / space, MAX_SIDE / max(width, height))


class LayoutModel:
    def __init__(self, weights: str | Path, device: str | None = None):
        import torch
        from ultralytics.utils.patches import torch_load

        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        ckpt = torch_load(weights, map_location="cpu")
        model = (ckpt.get("ema") or ckpt["model"]).float().to(self.device).eval()
        if hasattr(model, "set_head_attr"):
            model.set_head_attr(max_det=MAX_DET)
        self.model = model
        self.end2end = getattr(model, "end2end", False)
        self.names = {int(k): v for k, v in dict(model.names).items()}
        self.weights = str(weights)

    def detect(
        self, page: Image.Image, score_min: float = SCORE_MIN, space: float | None = None
    ) -> tuple[list[dict], float]:
        """([{cls, box, score}] in page pixels, the staff space used). The staff space is
        measured on the page unless `space` gives it (a second pass with a better value)."""
        import torch
        from ultralytics.utils.nms import non_max_suppression

        gray = page.convert("L")
        batch, size, space = prepare(gray, space, max(int(self.model.stride.max()), 32))
        x = torch.from_numpy(batch).to(self.device).permute(0, 3, 1, 2).float() / 255
        with torch.no_grad(), torch.autocast(self.device.type, enabled=self.device.type == "cuda"):
            preds = self.model(x)
        rows = non_max_suppression(preds, score_min, NMS_IOU, max_det=MAX_DET, end2end=self.end2end)
        return to_page(rows[0][:, :6].float().cpu().numpy(), self.names, gray.size, size), space


def prepare(gray: Image.Image, space: float | None, stride: int = 32):
    """(the model's input as one uint8 image (1, h, w, 3), the scaled page size, the staff space
    used): the page scaled to STAFF_SPACE px per staff space (`scale_for`), padded with
    PAD_VALUE at the bottom and right to a multiple of `stride`."""
    space = space or estimate_staff_space(np.asarray(gray))
    k = scale_for(gray.width, gray.height, space)
    size = (max(1, round(gray.width * k)), max(1, round(gray.height * k)))
    small = np.asarray(gray.resize(size, Image.Resampling.LANCZOS))
    h, w = (math.ceil(v / stride) * stride for v in small.shape)
    batch = np.full((1, h, w, 3), PAD_VALUE, dtype=np.uint8)
    batch[0, : small.shape[0], : small.shape[1]] = small[:, :, None]
    return batch, size, space


def to_page(rows: np.ndarray, names: dict[int, str], page_size, size) -> list[dict]:
    """Rows x0 y0 x1 y1 score class in the scaled page (`prepare`) to boxes in page pixels,
    clipped to the page, best first."""
    sx, sy = page_size[0] / size[0], page_size[1] / size[1]
    out = []
    for x0, y0, x1, y1, score, c in rows.tolist():
        box = [
            max(0.0, x0 * sx),
            max(0.0, y0 * sy),
            min(float(page_size[0]), x1 * sx),
            min(float(page_size[1]), y1 * sy),
        ]
        if box[2] > box[0] and box[3] > box[1]:
            out.append({"cls": names[int(c)], "box": box, "score": round(score, 4)})
    out.sort(key=lambda d: -d["score"])
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--weights", required=True, type=Path)
    ap.add_argument("--image", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--score-min", type=float, default=SCORE_MIN)
    args = ap.parse_args(argv)
    model = LayoutModel(args.weights)
    with Image.open(args.image) as im:
        boxes, space = model.detect(im, args.score_min)
        size = im.size
    result = {"weights": model.weights, "width": size[0], "height": size[1], "staff_space": space}
    args.out.write_text(json.dumps({**result, "boxes": boxes}) + "\n")
    print(f"{args.image}: staff space {space:.1f} px, {len(boxes)} boxes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
