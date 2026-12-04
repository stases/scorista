"""Class confusions, misses and spurious detections of a detector (pure Python, no torch).

Per image, predictions with score >= `score_min` are matched to reference boxes regardless of
class: greedy by descending score, each prediction takes the unmatched reference with the
highest IoU, if that IoU is at least `iou_min`, so each reference is matched at most once. Then
every reference is either matched (with the right or a wrong class) or missed, and every kept
prediction is either matched or spurious. A second prediction on an already matched reference
is spurious.

Boxes are rows of x1, y1, x2, y2 in one pixel frame; lists and numpy arrays both work.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from scorista.reader.train_positions import Box, iou

IOU_MIN = 0.5
SCORE_MIN = 0.25


@dataclass
class Counts:
    """Counts over a set of images; classes are integer ids."""

    references: Counter = field(default_factory=Counter)  # class -> reference boxes
    predictions: Counter = field(default_factory=Counter)  # class -> kept predictions
    matched: Counter = field(default_factory=Counter)  # (true class, predicted class) -> n
    missed: Counter = field(default_factory=Counter)  # true class -> unmatched references
    spurious: Counter = field(default_factory=Counter)  # predicted class -> unmatched predictions


def match_image(
    ref_boxes: Sequence[Box],
    ref_classes: Sequence[int],
    pred_boxes: Sequence[Box],
    pred_classes: Sequence[int],
    pred_scores: Sequence[float],
    counts: Counts,
    iou_min: float = IOU_MIN,
    score_min: float = SCORE_MIN,
) -> None:
    """Match one image (see the module docstring) and add the result to `counts`."""
    refs = [int(c) for c in ref_classes]
    preds = sorted(
        (
            (float(s), b, int(c))
            for b, c, s in zip(pred_boxes, pred_classes, pred_scores, strict=True)
            if s >= score_min
        ),
        key=lambda p: -p[0],
    )
    counts.references.update(refs)
    counts.predictions.update(c for _, _, c in preds)
    taken = [False] * len(refs)
    for _, box, cls in preds:
        best, best_iou = -1, iou_min
        for i, ref_box in enumerate(ref_boxes):
            if not taken[i]:
                v = iou(ref_box, box)
                if v >= best_iou:
                    best, best_iou = i, v
        if best < 0:
            counts.spurious[cls] += 1
        else:
            taken[best] = True
            counts.matched[refs[best], cls] += 1
    counts.missed.update(c for c, t in zip(refs, taken, strict=True) if not t)


def count(
    images: Iterable[tuple], iou_min: float = IOU_MIN, score_min: float = SCORE_MIN
) -> Counts:
    """Counts over images given as (ref_boxes, ref_classes, pred_boxes, pred_classes, scores)."""
    counts = Counts()
    for image in images:
        match_image(*image, counts, iou_min=iou_min, score_min=score_min)
    return counts


def _share(n: int, total: int) -> float:
    return n / total if total else float("nan")


def top_confusions(counts: Counts, n: int = 20) -> list[dict]:
    """The n most frequent (true, predicted) pairs with a wrong class among matched boxes.

    `share` is the fraction of all references of the true class.
    """
    pairs = [(k, v) for k, v in counts.matched.items() if k[0] != k[1]]
    pairs.sort(key=lambda kv: (-kv[1], kv[0]))
    return [
        {"true": t, "predicted": p, "count": v, "share": _share(v, counts.references[t])}
        for (t, p), v in pairs[:n]
    ]


def most_missed(counts: Counts, n: int = 10) -> list[dict]:
    """The n classes with the most missed references; `share` is of that class's references."""
    rows = sorted(counts.missed.items(), key=lambda kv: (-kv[1], kv[0]))[:n]
    return [{"class": c, "count": v, "share": _share(v, counts.references[c])} for c, v in rows]


def most_spurious(counts: Counts, n: int = 10) -> list[dict]:
    """The n classes with the most spurious predictions; `share` is of that class's predictions."""
    rows = sorted(counts.spurious.items(), key=lambda kv: (-kv[1], kv[0]))[:n]
    return [{"class": c, "count": v, "share": _share(v, counts.predictions[c])} for c, v in rows]


def overall(counts: Counts) -> dict:
    """Precision, recall and F1 over all classes: a true positive is a match of the right class."""
    tp = sum(v for (t, p), v in counts.matched.items() if t == p)
    n_pred, n_ref = counts.predictions.total(), counts.references.total()
    precision, recall = _share(tp, n_pred), _share(tp, n_ref)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall > 0 else 0.0
    return {
        "precision": precision,
        "recall": recall,
        "F1": f1,
        "true_positives": tp,
        "predictions": n_pred,
        "references": n_ref,
    }
