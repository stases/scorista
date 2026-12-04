"""Notehead position metrics for the `positions` label set (pure Python, no torch).

Every reference box of kind `notehead` (a notehead owned by the strip's staff, with type and
staff position) is scored against the detections of the same strip:

- recalled: some notehead-kind detection with score >= `score_min` has IoU >= `iou_min` with it;
- correct: its matched detection has the reference's type and position. Matching is one-to-one
  and greedy by descending detection score: each detection takes the unmatched notehead-kind
  reference with the highest IoU, if that IoU is at least `iou_min`.

Notehead-kind means any class whose kind starts with `notehead` (`notehead`, `notehead_below`,
`notehead_above`, `notehead_other_staff`). References of kind `notehead_other_staff` take part in
the matching, so that a detection on them cannot be credited to a neighbour, but are not scored.
References beyond the clamped range (`notehead_below`, `notehead_above`) are scored too (correct:
matched detection of the same kind and type) for the position bands of `diagnostics`; `summarize`
uses only those of kind `notehead`.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

Box = Sequence[float]  # x1, y1, x2, y2

LEDGER_MIN = 6  # |position| >= 6 lies on or beyond the first ledger line; <= 5 is in the staff


@dataclass(frozen=True)
class ClassInfo:
    name: str
    kind: str
    type: str | None
    position: int | None


def load_meta(path: str | Path) -> dict[int, ClassInfo]:
    """Read `positions/meta.json` into {class id: ClassInfo}."""
    rows = json.loads(Path(path).read_text())["classes"]
    return {
        int(r["id"]): ClassInfo(r["name"], r["kind"], r.get("type"), r.get("position"))
        for r in rows
    }


def is_notehead_kind(info: ClassInfo) -> bool:
    return info.kind.startswith("notehead")


def iou(a: Box, b: Box) -> float:
    iw = min(a[2], b[2]) - max(a[0], b[0])
    ih = min(a[3], b[3]) - max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    inter = iw * ih
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


@dataclass(frozen=True)
class NoteheadResult:
    """One reference notehead and how the detections treated it (position None beyond range)."""

    type: str
    position: int | None
    recalled: bool
    correct: bool
    kind: str = "notehead"


def match_strip(
    ref_boxes: Sequence[Box],
    ref_classes: Sequence[int],
    det_boxes: Sequence[Box],
    det_classes: Sequence[int],
    det_scores: Sequence[float],
    meta: dict[int, ClassInfo],
    iou_min: float = 0.5,
    score_min: float = 0.25,
) -> list[NoteheadResult]:
    """Score every owned reference notehead in one strip (see the module docstring)."""
    refs = [(b, meta[c]) for b, c in zip(ref_boxes, ref_classes, strict=True)]
    ref_idx = [i for i, (_, info) in enumerate(refs) if is_notehead_kind(info)]
    dets = [
        (s, b, meta[c])
        for b, c, s in zip(det_boxes, det_classes, det_scores, strict=True)
        if s >= score_min and is_notehead_kind(meta[c])
    ]
    dets.sort(key=lambda d: -d[0])

    overlaps = [[iou(refs[i][0], d[1]) for i in ref_idx] for d in dets]
    recalled = [any(row[k] >= iou_min for row in overlaps) for k in range(len(ref_idx))]

    matched: dict[int, ClassInfo] = {}  # position in ref_idx -> matched detection's class
    for row, (_, _, det_info) in zip(overlaps, dets, strict=True):
        best_k, best_iou = -1, iou_min
        for k, v in enumerate(row):
            if k not in matched and v >= best_iou:
                best_k, best_iou = k, v
        if best_k >= 0:
            matched[best_k] = det_info

    out = []
    for k, i in enumerate(ref_idx):
        info = refs[i][1]
        if info.kind == "notehead_other_staff":
            continue
        det = matched.get(k)
        correct = (
            det is not None
            and det.kind == info.kind
            and det.type == info.type
            and det.position == info.position
        )
        out.append(NoteheadResult(info.type, info.position, recalled[k], correct, info.kind))
    return out


def _share(hits: int, n: int) -> float:
    return hits / n if n else float("nan")


def summarize(results: Iterable[NoteheadResult]) -> dict:
    """Aggregate per-reference results of kind `notehead` over strips.

    Returns `recall`, `position_accuracy`, `ledger_position_accuracy` (|position| >= 6),
    `in_staff_position_accuracy` (|position| <= 5), the counts behind them, and per-position and
    per-type tables as {key: (correct, total)}.
    """
    results = [r for r in results if r.kind == "notehead"]
    ledger = [r for r in results if abs(r.position) >= LEDGER_MIN]
    staff = [r for r in results if abs(r.position) < LEDGER_MIN]
    by_position: dict[int, list[int]] = {}
    by_type: dict[str, list[int]] = {}
    for r in results:
        for table, key in ((by_position, r.position), (by_type, r.type)):
            row = table.setdefault(key, [0, 0])
            row[0] += r.correct
            row[1] += 1
    return {
        "n": len(results),
        "n_ledger": len(ledger),
        "n_in_staff": len(staff),
        "recall": _share(sum(r.recalled for r in results), len(results)),
        "position_accuracy": _share(sum(r.correct for r in results), len(results)),
        "ledger_position_accuracy": _share(sum(r.correct for r in ledger), len(ledger)),
        "in_staff_position_accuracy": _share(sum(r.correct for r in staff), len(staff)),
        "by_position": {k: tuple(v) for k, v in sorted(by_position.items())},
        "by_type": {k: tuple(v) for k, v in sorted(by_type.items())},
    }
