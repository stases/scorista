"""Reader predictions against the MusicXML, on the fixed staff rows and bars.

Noteheads are matched bar by bar: the expected positions (`expected.page_expect`, chords by
onset, each from its lowest note) against the predicted noteheads ordered by x (heads within
half a staff space of the previous one form one column, ordered from the lowest), by edit
distance with unit costs. A match is a right position, a substitution a wrong position, a
deletion a missed note, an insertion an extra notehead. Only bars whose sequence is reliable
count. Other groups are compared by counts over the staff rows that were read.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter

from classes import position_token

THRESHOLD = 0.25  # the score from which a prediction counts
SWEEP = [round(0.05 * k, 2) for k in range(2, 19)]  # 0.10 .. 0.90
DUPLICATE_IOU = 0.3
COUNTED = (
    "notehead",
    "rest",
    "accidental",
    "clef",
    "flag",
    "beam",
    "dot",
    "curve",
    "ledger",
    "staccato",
)


def iou(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def edit_ops(a: list, b: list) -> list[tuple[str, int | None, int | None]]:
    """Alignment of expected `a` with predicted `b` by edit distance with unit costs:
    ("M" match | "S" substitution, i, j), ("D", i, None) deletion, ("I", None, j) insertion.
    Of equally cheap alignments, the trace back prefers the diagonal, then a deletion."""
    n, m = len(a), len(b)
    d = [[i + j if i == 0 or j == 0 else 0 for j in range(m + 1)] for i in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(
                d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1])
            )
    i, j, ops = n, m, []
    while i or j:
        if i and j and d[i][j] == d[i - 1][j - 1] + (a[i - 1] != b[j - 1]):
            ops.append(("M" if a[i - 1] == b[j - 1] else "S", i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i and d[i][j] == d[i - 1][j] + 1:
            ops.append(("D", i - 1, None))
            i -= 1
        else:
            ops.append(("I", None, j - 1))
            j -= 1
    return ops[::-1]


def x_centre(s) -> float:
    return (s["box"][0] + s["box"][2]) / 2


def pred_sequence(heads: list[dict], space: float) -> list[dict]:
    """Noteheads in reading order: by x, a head within half a staff space of the previous one
    joins its column, and each column is ordered from the lowest position."""
    columns, last = [], None
    for s in sorted(heads, key=x_centre):
        if last is None or x_centre(s) - last > 0.5 * space:
            columns.append([])
        columns[-1].append(s)
        last = x_centre(s)
    order = {"below": -99, "above": 99}
    return [s for c in columns for s in sorted(c, key=lambda s: order.get(s["token"], s["token"]))]


def frame_page(layout: dict, expect: dict, symbols: list[dict]) -> tuple[list, list]:
    """(rows, bars) of one page: every staff row that was read, with its symbols and expected
    counts, and every bar of a segmented row, with its symbols, expected sequence and whether
    that sequence is reliable. Symbols carry "group" and "token" (`classes.group_of`)."""
    exp = {(b["system"], b["part"], b["bar"]): b for b in expect["bars"]}
    by_staff: dict = {}
    for s in symbols:
        by_staff.setdefault(s["staff"], []).append(s)
    rows, bars = [], []
    for row in layout["rows"]:
        if not row["read_staves"]:
            continue
        syms = [s for r in row["read_staves"] for s in by_staff.get(r, [])]
        exp_bars = [exp[(row["system"], row["part"], b)] for b in range(row["bars_expected"])]
        counts = Counter()
        for b in exp_bars:
            counts.update(b["counts"])
        rows.append({"symbols": syms, "expected": counts})
        if row["edges"] is None:
            continue
        per_bar = [[] for _ in exp_bars]
        inner = row["edges"][1:-1]
        for s in syms:
            x = x_centre(s)
            if row["edges"][0] <= x <= row["edges"][-1]:
                per_bar[bisect_left(inner, x)].append(s)
        for b, eb in enumerate(exp_bars):
            bars.append(
                {
                    "key": (layout["page"], row["system"], row["part"], b),
                    "reliable": not eb["unreliable"],
                    "seq": eb["seq"],
                    "symbols": per_bar[b],
                    "space": row["space"],
                }
            )
    return rows, bars


def noteheads(bars: list[dict], threshold: float) -> dict:
    """Notehead rates on the reliable bars, with predictions from `threshold`; shares are of
    the expected notes."""
    n = Counter()
    deltas = Counter()
    for bar in bars:
        if not bar["reliable"]:
            continue
        heads = [s for s in bar["symbols"] if s["group"] == "notehead" and s["score"] >= threshold]
        seq = pred_sequence(heads, bar["space"])
        expected = [position_token(p) for p in bar["seq"]]
        ops = edit_ops(expected, [s["token"] for s in seq])
        k = Counter(o for o, _, _ in ops)
        n.update(bars=1, notes=len(expected), right=k["M"], wrong=k["S"], missed=k["D"])
        n.update(extra=k["I"], bars_all_right=k["S"] + k["D"] + k["I"] == 0)
        for o, i, j in ops:
            t, e = (
                seq[j]["token"] if j is not None else None,
                expected[i] if i is not None else None,
            )
            if o == "S" and isinstance(t, int) and isinstance(e, int):
                deltas[t - e] += 1
            if o == "I" and any(
                h is not seq[j] and iou(h["box"], seq[j]["box"]) > DUPLICATE_IOU for h in heads
            ):
                n["extra_on_other_head"] += 1
        ranked = sorted(heads, key=lambda s: -s["score"])
        n["duplicates"] += sum(
            any(iou(h["box"], g["box"]) > DUPLICATE_IOU for g in ranked[:i])
            for i, h in enumerate(ranked)
        )
    notes = max(n["notes"], 1)
    return {
        "threshold": threshold,
        "bars": n["bars"],
        "notes": n["notes"],
        "right_position": n["right"] / notes,
        "wrong_position": n["wrong"] / notes,
        "missed": n["missed"] / notes,
        "extra": n["extra"] / notes,
        "wrong_position_plus2_share": deltas[2] / max(n["wrong"], 1),
        "duplicates": n["duplicates"] / notes,
        "extra_on_other_head_share": n["extra_on_other_head"] / max(n["extra"], 1),
        "bars_all_right": n["bars_all_right"] / max(n["bars"], 1),
    }


def summarize(rows: list[dict], bars: list[dict]) -> dict:
    sweep = [noteheads(bars, t) for t in SWEEP]
    predicted, expected = Counter(), Counter()
    scores = []
    for row in rows:
        expected.update(row["expected"])
        predicted.update(s["group"] for s in row["symbols"] if s["score"] >= THRESHOLD)
        scores += [s["score"] for s in row["symbols"]]
    return {
        "set": {
            "staff_rows": len(rows),
            "bars": sum(b["reliable"] for b in bars),
            "notes": sum(len(b["seq"]) for b in bars if b["reliable"]),
        },
        "noteheads": noteheads(bars, THRESHOLD),
        "noteheads_best_threshold": max(sweep, key=lambda r: r["right_position"]),
        "count_ratio": {g: predicted[g] / expected[g] if expected[g] else None for g in COUNTED},
        "counts": {g: {"predicted": predicted[g], "expected": expected[g]} for g in COUNTED},
        "predictions_under_threshold": sum(s < THRESHOLD for s in scores) / max(len(scores), 1),
        "predictions": len(scores),
    }
