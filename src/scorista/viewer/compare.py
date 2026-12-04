"""Match the reader's predicted symbols to the true symbols of a page.

The rule, applied by the bundle writer (docs/bundle-format.md, version 1):

- Each layer's class names are first mapped to comparison classes (`deepscores_class`,
  `generator_class`). A symbol whose class has no comparison class is `not-comparable` and
  takes no part in the matching.
- Predictions are visited by descending score (ties by id). Each takes, among the true
  symbols not taken yet whose box overlaps its own with IoU >= 0.5, the best one: first a
  true symbol of the same comparison class and the same position (positions are equal when
  both are the same integer or both null), then one of the same class with another position,
  then one of another class; between equals, the higher IoU, then the earlier true symbol.
- The pair is `correct`, `wrong-position` (same class, another staff position; noteheads
  only, since only noteheads have positions) or `wrong-class`. A prediction left without a
  true symbol is `extra`; a true symbol left without a prediction is `missed`.

Because predictions are visited from the highest score down, and each one's choice depends
only on predictions with higher scores, the matching of the predictions with score >= t is
exactly the part of this matching that involves them. The app uses this to filter by score
without matching again: a true symbol whose prediction has a score below t is `missed`.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable

import numpy as np

IOU_MIN = 0.5
BY_RANK = ("correct", "wrong-position", "wrong-class")  # status of a pair by its rank
STATUSES = ("correct", "missed", "extra", "wrong-class", "wrong-position", "not-comparable")


def iou_matrix(a, b) -> np.ndarray:
    """IoU of every box of `a` (rows) with every box of `b` (columns)."""
    a = np.asarray(a, dtype=float).reshape(-1, 4)
    b = np.asarray(b, dtype=float).reshape(-1, 4)
    w = np.minimum(a[:, None, 2], b[None, :, 2]) - np.maximum(a[:, None, 0], b[None, :, 0])
    h = np.minimum(a[:, None, 3], b[None, :, 3]) - np.maximum(a[:, None, 1], b[None, :, 1])
    inter = np.clip(w, 0, None) * np.clip(h, 0, None)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    union = area_a[:, None] + area_b[None, :] - inter
    return np.divide(inter, union, out=np.zeros_like(inter), where=union > 0)


def match(
    truth: list[dict],
    prediction: list[dict],
    truth_class: Callable[[str], str | None],
    prediction_class: Callable[[str], str | None],
) -> None:
    """Set `match` (the other symbol's id or None) and `status` on every symbol of both
    layers, by the rule in the module's docstring. Symbols need `id`, `cls`, `box` and
    `position`; predictions also `score`."""
    tc = [truth_class(t["cls"]) for t in truth]
    taken = [c is None for c in tc]
    for t, c in zip(truth, tc, strict=True):
        t["match"] = None
        t["status"] = "missed" if c is not None else "not-comparable"
    order = sorted(
        range(len(prediction)), key=lambda k: (-prediction[k]["score"], prediction[k]["id"])
    )
    overlaps = iou_matrix([p["box"] for p in prediction], [t["box"] for t in truth])
    for k in order:
        p = prediction[k]
        p["match"] = None
        pc = prediction_class(p["cls"])
        if pc is None:
            p["status"] = "not-comparable"
            continue
        best, best_key = None, None
        for i in np.flatnonzero(overlaps[k] >= IOU_MIN).tolist():
            if taken[i]:
                continue
            same = tc[i] == pc
            rank = 0 if same and truth[i]["position"] == p["position"] else 1 if same else 2
            key = (rank, -float(overlaps[k, i]), i)
            if best_key is None or key < best_key:
                best, best_key = i, key
        if best is None:
            p["status"] = "extra"
            continue
        taken[best] = True
        t = truth[best]
        p["match"], t["match"] = t["id"], p["id"]
        p["status"] = t["status"] = BY_RANK[best_key[0]]


def counts(truth: list[dict], prediction: list[dict]) -> Counter:
    """Symbols per status, a pair counted once; `not-comparable` counts both layers."""
    out = Counter({s: 0 for s in STATUSES})
    for p in prediction:
        out[p["status"]] += 1
    for t in truth:
        if t["status"] in ("missed", "not-comparable"):
            out[t["status"]] += 1
    return out


# ---------------------------------------------------------------- vocabularies

NOTEHEAD = re.compile(r"notehead([A-Z].*)?")


def is_notehead(cls: str) -> bool:
    """`notehead` (generator) or a DeepScoresV2 notehead type such as `noteheadBlack`."""
    return NOTEHEAD.fullmatch(cls) is not None


def deepscores_class(cls: str) -> str:
    """Comparison class of a DeepScoresV2 class when both layers use DeepScoresV2 names:
    the name itself (noteheads by type, e.g. `noteheadBlack`, with the position apart)."""
    return cls


# Generator class -> comparison class. Classes not listed have no counterpart whose box
# means the same thing in DeepScoresV2: barlines (no class there), time and key signatures
# (one box for the whole sign here, one per digit or accidental there), dynamics (one box per
# word here, one per letter there), text, bar numbers, brackets and system start lines.
GENERATOR_CLASSES = {
    "notehead": "notehead",
    "rest": "rest",
    "accidental": "accidental",
    "keyAccidental": "keyAccidental",
    "clef": "clef",
    "stem": "stem",
    "beam": "beam",
    "flag": "flag",
    "dot": "dot",
    "tie": "tie",
    "slur": "slur",
    "ledgerLine": "ledgerLine",
    "tremolo": "tremolo",
    "other:artic": "articulation",
    "other:fermata": "fermata",
    "other:hairpin": "hairpin",
    "other:tupletNum": "tupletNumber",
    "other:trill": "trill",
    "other:turn": "turn",
    "other:mordent": "mordent",
}

# DeepScoresV2 class (by pattern) -> comparison class, for comparison with generator labels.
DEEPSCORES_PATTERNS = [
    (r"notehead[A-Z].*", "notehead"),
    (r"rest(DoubleWhole|Whole|Half|Quarter|8th|16th|32nd|64th|128th|HBar)", "rest"),
    (r"accidental[A-Z].*", "accidental"),
    (r"key(Flat|Natural|Sharp)", "keyAccidental"),
    (r"clef(G|F|CAlto|CTenor)", "clef"),
    (r"stem", "stem"),
    (r"beam", "beam"),
    (r"flag\d+(st|nd|rd|th)(Up|Down)", "flag"),
    (r"augmentationDot", "dot"),
    (r"tie", "tie"),
    (r"slur", "slur"),
    (r"ledgerLine", "ledgerLine"),
    (r"tremolo\d", "tremolo"),
    (r"artic[A-Z].*|strings(Down|Up)Bow", "articulation"),
    (r"fermata(Above|Below)", "fermata"),
    (r"dynamic(Crescendo|Diminuendo)Hairpin", "hairpin"),
    (r"tuplet\d", "tupletNumber"),
    (r"ornamentTrill", "trill"),
    (r"ornamentTurn(Inverted)?", "turn"),
    (r"ornamentMordent", "mordent"),
]
_DEEPSCORES = [(re.compile(p), c) for p, c in DEEPSCORES_PATTERNS]


def generator_class(cls: str) -> str | None:
    return GENERATOR_CLASSES.get(cls)


def deepscores_to_generator(cls: str) -> str | None:
    for pattern, c in _DEEPSCORES:
        if pattern.fullmatch(cls):
            return c
    return None
