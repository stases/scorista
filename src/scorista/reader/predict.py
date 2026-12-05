"""Run the symbol reader on whole pages and return its detections in page pixels.

The reader was trained on staff strips (`scorista.reader.deepscores_strips`): the page scaled
so that one staff space is 20 px, the staff with 8 staff spaces above and below (400 px high,
staff lines on rows 160 to 240), cut into windows of at most 1280 px that start every 1120 px.
This module cuts every staff of a page in the same way, runs the checkpoint on the windows,
and maps the detections back to the page:

- A staff is given by its five staff lines (`Staff`). A staff whose lines are straight and
  level is cut exactly as the converter cut the training strips (`StaffMap`, `render_strip`).
  Any other staff (skewed or bent, as on scans) is first scaled to 20 px per staff space and
  then resampled along its own lines, so that its top and bottom lines land on rows 160 and
  240 in every column.
- Each window is padded to the shape the validator used (416 x 1280, grey 114, image in the
  middle) and run through the one-to-many head with class-aware NMS (IoU 0.7), as in the
  training validation, but with one class per box.
- Neighbouring windows share 160 px; a detection belongs to the window whose half of the
  shared part holds its centre, and same-class boxes from two windows that still overlap with
  IoU >= 0.5 are merged (the higher score stays).
- Every strip also sees the ink of the staves above and below it. A detection is kept only by
  the strip whose staff is nearest to its centre, and `otherStaff` noteheads are dropped.

    python -m scorista.reader.predict --weights W.pt --image PAGE.png --staves STAVES.json \
        --out OUT.json
    python -m scorista.reader.predict --weights W.pt --pages PAGES.json --out OUT.json

STAVES.json is a list of staves, each `{"box": [x0, y0, x1, y1]}` (straight, level lines from
the top line at y0 to the bottom line at y1) or `{"x0", "x1", "xs", "lines"}` (the five lines
as polylines: `lines[k][i]` is the y of line k at x `xs[i]`). PAGES.json is a list of
`{"image": path, "staves": [...]}`. The output lists, per page, the predicted symbols: class,
box, score, staff (index into the page's staves) and, for noteheads, the staff position
decoded from the class (0 on the middle line, +1 per step upwards; null for the overflow
classes beyond +-12).
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from scorista.reader.deepscores_strips import (
    MARGIN_SPACES,
    MAX_WIDTH,
    OVERLAP,
    STAFF_BOTTOM_ROW,
    STAFF_SPACE,
    STAFF_TOP_ROW,
    STRIP_HEIGHT,
    StaffMap,
    kind_of,
    render_strip,
    windows,
)

INPUT_HEIGHT, INPUT_WIDTH = 416, 1280  # the validator's batch shape for 400 x 1280 strips
PAD_VALUE = 114  # Ultralytics' letterbox grey
SCORE_MIN = 0.1  # lowest score returned; the app filters higher
NMS_IOU = 0.7  # as in the training validation
MERGE_IOU = 0.5  # same-class boxes from neighbouring windows at least this close are one symbol
MAX_DET = 300  # per window, as in training
BATCH = 16


# ---------------------------------------------------------------- staff geometry


@dataclass(frozen=True)
class Staff:
    """One five-line staff: from x0 to x1, its lines as polylines sampled at `xs`."""

    x0: float
    x1: float
    xs: tuple[float, ...]
    lines: tuple[tuple[float, ...], ...]  # 5 rows, one y per x in xs

    def __post_init__(self):
        if not self.x1 > self.x0:
            raise ValueError(f"staff from x {self.x0} to {self.x1} has no width")
        if len(self.lines) != 5 or any(len(row) != len(self.xs) for row in self.lines):
            raise ValueError("a staff needs five lines with one y per x")
        if not self.xs or any(b <= a for a, b in zip(self.xs, self.xs[1:], strict=False)):
            raise ValueError("staff xs must be strictly increasing")
        for i in range(len(self.xs)):
            column = [row[i] for row in self.lines]
            if any(b <= a for a, b in zip(column, column[1:], strict=False)):
                raise ValueError("staff lines must run from top to bottom at every x")

    @classmethod
    def from_box(cls, box) -> Staff:
        x0, y0, x1, y1 = (float(v) for v in box)
        ys = [y0 + k * (y1 - y0) / 4 for k in range(5)]
        return cls(x0, x1, (x0, x1), tuple((y, y) for y in ys))

    @classmethod
    def from_dict(cls, d: dict) -> Staff:
        if "box" in d:
            return cls.from_box(d["box"])
        return cls(
            float(d["x0"]),
            float(d["x1"]),
            tuple(float(x) for x in d["xs"]),
            tuple(tuple(float(y) for y in row) for row in d["lines"]),
        )

    def to_dict(self) -> dict:
        return {
            "x0": round(self.x0, 2),
            "x1": round(self.x1, 2),
            "xs": [round(x, 2) for x in self.xs],
            "lines": [[round(y, 2) for y in row] for row in self.lines],
        }

    def scaled(self, k: float) -> Staff:
        """The same staff in an image scaled by `k`."""
        return Staff(
            self.x0 * k,
            self.x1 * k,
            tuple(x * k for x in self.xs),
            tuple(tuple(y * k for y in row) for row in self.lines),
        )

    def line_y(self, k: int, x):
        """y of line k (0 = top) at x; constant beyond the sampled range."""
        return np.interp(x, self.xs, self.lines[k])

    def top(self, x):
        return self.line_y(0, x)

    def bottom(self, x):
        return self.line_y(4, x)

    def level(self) -> bool:
        """Whether every line is straight and horizontal."""
        return all(min(row) == max(row) for row in self.lines)

    def space(self) -> float:
        """Median staff space: a quarter of the distance from top to bottom line."""
        return statistics.median(
            (b - t) / 4 for t, b in zip(self.lines[0], self.lines[4], strict=True)
        )

    def distance(self, x: float, y: float) -> float:
        """Vertical distance from (x, y) to the staff's lines (0 between them)."""
        t, b = float(self.top(x)), float(self.bottom(x))
        return max(t - y, y - b, 0.0)


# ---------------------------------------------------------------- strips


@dataclass(frozen=True)
class Strip:
    """The full-width strip of one staff (400 px high) and its map back to the page.

    Strip column u is page x = x0 + u / scale. Strip row v at page x lies at
    top(x) + (v - 160) / 80 * (bottom(x) - top(x)): rows 160 and 240 are the top and bottom
    lines in every column.
    """

    staff: Staff
    scale: float
    width: int

    def to_page(self, box) -> tuple[float, float, float, float]:
        u0, v0, u1, v1 = box
        s = self.scale
        xa, xb = self.staff.x0 + u0 / s, self.staff.x0 + u1 / s
        rows = STAFF_BOTTOM_ROW - STAFF_TOP_ROW
        ys = []
        for x in (xa, xb):
            t, b = float(self.staff.top(x)), float(self.staff.bottom(x))
            ys += [t + (v - STAFF_TOP_ROW) / rows * (b - t) for v in (v0, v1)]
        return (xa, min(ys), xb, max(ys))


def strip_of(staff: Staff) -> Strip:
    if staff.level():
        m = StaffMap.from_staff_box((staff.x0, staff.lines[0][0], staff.x1, staff.lines[4][0]))
        return Strip(staff, m.scale, m.width)
    s = STAFF_SPACE / staff.space()
    return Strip(staff, s, max(1, round((staff.x1 - staff.x0) * s)))


def cut_strip(page: Image.Image, strip: Strip) -> Image.Image:
    """The strip's 8-bit grey image, white beyond the page."""
    staff = strip.staff
    if staff.level():
        box = (staff.x0, staff.lines[0][0], staff.x1, staff.lines[4][0])
        return render_strip(page, StaffMap.from_staff_box(box))
    import cv2

    s = strip.scale
    margin = (MARGIN_SPACES + 2) * staff.space()
    gx0, gx1 = math.floor(staff.x0) - 2, math.ceil(staff.x1) + 2
    gy0 = math.floor(min(staff.lines[0]) - margin) - 2
    gy1 = math.ceil(max(staff.lines[4]) + margin) + 2
    region = Image.new("L", (gx1 - gx0, gy1 - gy0), 255)
    px0, py0 = max(gx0, 0), max(gy0, 0)
    px1, py1 = min(gx1, page.width), min(gy1, page.height)
    if px1 > px0 and py1 > py0:
        region.paste(page.crop((px0, py0, px1, py1)), (px0 - gx0, py0 - gy0))
    # Scale first (Pillow filters when it shrinks), then follow the lines at about 1:1.
    size = (max(1, round(region.width * s)), max(1, round(region.height * s)))
    scaled = np.asarray(region.resize(size, Image.Resampling.BICUBIC))
    sx, sy = size[0] / region.width, size[1] / region.height
    x = staff.x0 + (np.arange(strip.width) + 0.5) / s
    v = np.arange(STRIP_HEIGHT) + 0.5
    t, b = staff.top(x), staff.bottom(x)
    rows = STAFF_BOTTOM_ROW - STAFF_TOP_ROW
    y = t[None, :] + (v[:, None] - STAFF_TOP_ROW) / rows * (b - t)[None, :]
    map_x = np.broadcast_to((x - gx0) * sx - 0.5, y.shape).astype(np.float32)
    map_y = ((y - gy0) * sy - 0.5).astype(np.float32)
    out = cv2.remap(
        scaled, map_x, map_y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=255
    )
    return Image.fromarray(out)


def owned_span(offset: int, width: int, strip_width: int) -> tuple[float, float]:
    """The part of a window that owns the detections centred in it: the window minus the half
    of each shared part that is nearer the neighbouring window's middle."""
    lo = -math.inf if offset == 0 else offset + OVERLAP / 2
    hi = math.inf if offset + width >= strip_width else offset + width - OVERLAP / 2
    return lo, hi


def pad_window(window: np.ndarray) -> tuple[np.ndarray, int, int]:
    """A window placed in the middle of the validator's input shape, as Ultralytics'
    LetterBox(center=True) places it; returns the canvas and the left and top padding."""
    h, w = window.shape
    if h > INPUT_HEIGHT or w > INPUT_WIDTH:
        raise ValueError(f"window {w}x{h} is larger than {INPUT_WIDTH}x{INPUT_HEIGHT}")
    top = round((INPUT_HEIGHT - h) / 2 - 0.1)
    left = round((INPUT_WIDTH - w) / 2 - 0.1)
    canvas = np.full((INPUT_HEIGHT, INPUT_WIDTH), PAD_VALUE, dtype=np.uint8)
    canvas[top : top + h, left : left + w] = window
    return canvas, left, top


# ---------------------------------------------------------------- after detection


def iou(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def merge_windows(dets: list[dict]) -> list[dict]:
    """Same-class detections of different windows with IoU >= MERGE_IOU: the best stays."""
    kept: list[dict] = []
    for d in sorted(dets, key=lambda d: -d["score"]):
        if not any(
            k["cls"] == d["cls"]
            and k["window"] != d["window"]
            and iou(k["box"], d["box"]) >= MERGE_IOU
            for k in kept
        ):
            kept.append(d)
    return kept


def nearest_staff(staves: list[Staff], x: float, y: float) -> int:
    """Index of the staff nearest to (x, y), preferring staves whose span holds x."""
    return min(
        range(len(staves)),
        key=lambda i: (not staves[i].x0 <= x <= staves[i].x1, staves[i].distance(x, y)),
    )


def decode(name: str) -> tuple[str, int | None]:
    """(kind, position) of a class of the positions label set; kind is `notehead`,
    `notehead_below`, `notehead_above`, `notehead_other_staff` or `other`."""
    kind, _, position = kind_of(name)
    return kind, position


def finish_page(staves: list[Staff], per_staff: list[list[dict]], page_size) -> list[dict]:
    """Page symbols from the detections of every staff's strip (boxes already in page
    pixels): drop otherStaff noteheads and what a neighbouring staff owns, clip to the page."""
    width, height = page_size
    out = []
    for si, dets in enumerate(per_staff):
        for d in merge_windows(dets):
            kind, position = decode(d["cls"])
            if kind == "notehead_other_staff":
                continue
            x0, y0, x1, y1 = d["box"]
            if nearest_staff(staves, (x0 + x1) / 2, (y0 + y1) / 2) != si:
                continue
            box = (max(0.0, x0), max(0.0, y0), min(float(width), x1), min(float(height), y1))
            if box[2] <= box[0] or box[3] <= box[1]:
                continue
            out.append(
                {
                    "cls": d["cls"],
                    "box": [round(v, 2) for v in box],
                    "score": round(d["score"], 4),
                    "staff": si,
                    "position": position,
                }
            )
    out.sort(key=lambda s: (s["staff"], s["box"][0], s["box"][1]))
    return out


# ---------------------------------------------------------------- the model


class Reader:
    """A positions-set checkpoint on one device."""

    def __init__(self, weights: str | Path, device: str | None = None):
        import torch
        from ultralytics.utils.patches import torch_load

        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        ckpt = torch_load(weights, map_location="cpu")
        model = (ckpt.get("ema") or ckpt["model"]).float()
        model.end2end = False  # the one-to-many head with NMS, as in the training validation
        self.model = model.to(self.device).eval()
        self.names = {int(k): v for k, v in dict(model.names).items()}
        self.weights = str(weights)
        self.epoch = ckpt.get("epoch")
        self.date = ckpt.get("date")

    def detect(self, windows_: list[np.ndarray], score_min: float = SCORE_MIN) -> list[np.ndarray]:
        """Detections per window, rows x0 y0 x1 y1 score class in the window's pixels."""
        import torch
        from ultralytics.utils.nms import non_max_suppression

        out = []
        for start in range(0, len(windows_), BATCH):
            batch, pads = window_batch(windows_[start : start + BATCH])
            x = torch.from_numpy(batch).to(self.device).permute(0, 3, 1, 2).float() / 255
            with (
                torch.no_grad(),
                torch.autocast(self.device.type, enabled=self.device.type == "cuda"),
            ):
                preds = self.model(x)
            rows = non_max_suppression(
                preds, score_min, NMS_IOU, multi_label=False, max_det=MAX_DET, end2end=False
            )
            out += unpad([r[:, :6].float().cpu().numpy() for r in rows], pads)
        return out

    def read_page(
        self, page: Image.Image, staves: list[Staff], score_min: float = SCORE_MIN
    ) -> list[dict]:
        return read_page(page, staves, self.detect, self.names, score_min)


def window_batch(windows_: list[np.ndarray]) -> tuple[np.ndarray, list[tuple[int, int]]]:
    """Windows padded to the validator's shape (`pad_window`) as one uint8 batch
    (n, INPUT_HEIGHT, INPUT_WIDTH, 3), and the left and top padding of each."""
    padded = [pad_window(w) for w in windows_]
    batch = np.stack([np.repeat(c[:, :, None], 3, axis=2) for c, _, _ in padded])
    return batch, [(left, top) for _, left, top in padded]


def unpad(rows: list[np.ndarray], pads: list[tuple[int, int]]) -> list[np.ndarray]:
    """Rows x0 y0 x1 y1 score class of padded windows moved back into each window's pixels."""
    out = []
    for r, (left, top) in zip(rows, pads, strict=True):
        r = r.copy()
        r[:, [0, 2]] -= left
        r[:, [1, 3]] -= top
        out.append(r)
    return out


def read_page(
    page: Image.Image,
    staves: list[Staff],
    detect,
    names: dict[int, str],
    score_min: float = SCORE_MIN,
) -> list[dict]:
    """Page symbols of `staves`: every staff cut into its strip and windows, `detect(windows,
    score_min)` run on them (rows x0 y0 x1 y1 score class per window), each window keeping the
    detections centred in its own part (`owned_span`), then `finish_page`."""
    page = page.convert("L")
    jobs, crops = [], []
    for si, staff in enumerate(staves):
        strip = strip_of(staff)
        full = np.asarray(cut_strip(page, strip))
        for wi, (off, ww) in enumerate(windows(strip.width)):
            jobs.append((si, wi, strip, off, ww))
            crops.append(full[:, off : off + ww])
    per_staff: list[list[dict]] = [[] for _ in staves]
    for (si, wi, strip, off, ww), rows in zip(jobs, detect(crops, score_min), strict=True):
        lo, hi = owned_span(off, ww, strip.width)
        for x0, y0, x1, y1, score, c in rows.tolist():
            x0, x1 = max(0.0, x0), min(float(ww), x1)
            y0, y1 = max(0.0, y0), min(float(STRIP_HEIGHT), y1)
            if x1 <= x0 or y1 <= y0 or not lo <= off + (x0 + x1) / 2 < hi:
                continue
            per_staff[si].append(
                {
                    "cls": names[int(c)],
                    "box": strip.to_page((x0 + off, y0, x1 + off, y1)),
                    "score": float(score),
                    "window": wi,
                }
            )
    return finish_page(staves, per_staff, page.size)


def read_pages(reader: Reader, pages: list[dict], score_min: float = SCORE_MIN) -> dict:
    """Predictions for pages given as {"image": path, "staves": [...]}."""
    out = []
    for p in pages:
        staves = [Staff.from_dict(s) for s in p["staves"]]
        with Image.open(p["image"]) as im:
            symbols = reader.read_page(im, staves, score_min)
            size = im.size
        out.append(
            {
                "image": str(p["image"]),
                "width": size[0],
                "height": size[1],
                "staves": [s.to_dict() for s in staves],
                "symbols": symbols,
            }
        )
        print(f"{p['image']}: {len(staves)} staves, {len(symbols)} symbols", flush=True)
    return {
        "weights": reader.weights,
        "checkpoint": {"epoch": reader.epoch, "date": reader.date},
        "score_min": score_min,
        "nms_iou": NMS_IOU,
        "window": {"height": STRIP_HEIGHT, "max_width": MAX_WIDTH, "overlap": OVERLAP},
        "pages": out,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--weights", required=True, type=Path)
    ap.add_argument("--image", type=Path, help="one page image")
    ap.add_argument("--staves", type=Path, help="its staves (JSON list)")
    ap.add_argument("--pages", type=Path, help="JSON list of {image, staves}")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--score-min", type=float, default=SCORE_MIN)
    ap.add_argument("--device", default=None)
    args = ap.parse_args(argv)
    if args.pages is not None:
        pages = json.loads(args.pages.read_text())
    elif args.image is not None and args.staves is not None:
        pages = [{"image": str(args.image), "staves": json.loads(args.staves.read_text())}]
    else:
        ap.error("give --pages, or --image with --staves")
    result = read_pages(Reader(args.weights, args.device), pages, args.score_min)
    args.out.write_text(json.dumps(result) + "\n")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
