"""The models' outputs to detection rows, in numpy, as `ultralytics.utils.nms` does it.

Rows are x0 y0 x1 y1 score class (float32), in the pixels of the model's input.
"""

from __future__ import annotations

import numpy as np

MAX_NMS = 30000  # Ultralytics: at most this many boxes, best first, go into NMS
MAX_WH = 7680  # Ultralytics: per-class coordinate offset that keeps classes apart in NMS


def end2end_rows(pred: np.ndarray, score_min: float, max_det: int) -> list[np.ndarray]:
    """Output of a one-to-one head, (batch, k, 6) rows already ranked: the rows whose score
    exceeds `score_min`, at most `max_det`."""
    return [p[p[:, 4] > score_min][:max_det].astype(np.float32) for p in pred]


def nms_rows(pred: np.ndarray, score_min: float, iou: float, max_det: int) -> list[np.ndarray]:
    """Output of a one-to-many head, (batch, 4 + classes, anchors) with boxes as centre, width
    and height: per image the best class of every anchor whose best score exceeds `score_min`,
    class-aware NMS at IoU `iou`, at most `max_det` rows, best first."""
    out = []
    for p in pred:
        p = p[:, p[4:].max(axis=0) > score_min].T.astype(np.float32, copy=False)
        if not len(p):
            out.append(np.zeros((0, 6), np.float32))
            continue
        cls = p[:, 4:].argmax(axis=1)
        score = p[np.arange(len(p)), 4 + cls]
        xy, half = p[:, :2], p[:, 2:4] / np.float32(2)
        boxes = np.concatenate([xy - half, xy + half], axis=1)
        if len(p) > MAX_NMS:
            best = np.argsort(-score, kind="stable")[:MAX_NMS]
            boxes, score, cls = boxes[best], score[best], cls[best]
        c = cls.astype(np.float32)
        keep = nms(boxes + (c * np.float32(MAX_WH))[:, None], score, iou)[:max_det]
        out.append(np.column_stack([boxes[keep], score[keep], c[keep]]))
    return out


def nms(boxes: np.ndarray, scores: np.ndarray, iou: float) -> np.ndarray:
    """Indices kept by greedy NMS, best first, with torchvision's arithmetic in float32: a box
    is dropped when its IoU with a kept better box exceeds `iou`; equal scores keep their
    order."""
    order = np.argsort(-scores, kind="stable")
    x0, y0, x1, y1 = (boxes[order, k] for k in range(4))
    area = (x1 - x0) * (y1 - y0)
    zero = np.float32(0)
    dropped = np.zeros(len(order), bool)
    keep = []
    for a in range(len(order)):
        if dropped[a]:
            continue
        keep.append(order[a])
        r = slice(a + 1, None)
        w = np.maximum(zero, np.minimum(x1[a], x1[r]) - np.maximum(x0[a], x0[r]))
        h = np.maximum(zero, np.minimum(y1[a], y1[r]) - np.maximum(y0[a], y0[r]))
        inter = w * h
        with np.errstate(divide="ignore", invalid="ignore"):  # 0/0 is no overlap, as in torch
            dropped[r] |= inter / (area[a] + area[r] - inter) > iou
    return np.array(keep, dtype=np.int64)
