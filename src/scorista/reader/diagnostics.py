"""Grouped validation diagnostics: what the detector misses, by symbol group (pure Python).

Every class of both label sets (`classes`, `positions`) belongs to exactly one group of
`GROUPS`; every class of the second reader (glyph-1, `strips_v2`) to one of `GROUPS_V2`.
Group precision, recall and F1 pool the true positives, false positives and false negatives of
the group's classes (`class_counts`), so a frequent class weighs more than a rare one. Notehead position accuracy is also split into three staff-position bands
(`position_bands`).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence

from scorista.reader.train_positions import NoteheadResult

# Group name -> pattern a class name must match in full. Each class matches exactly one pattern.
GROUPS = {
    "noteheads": r"notehead.*",
    "stems_beams_flags": r"stem|beam|flag.*|tremolo\d",
    "rests": r"rest.*",
    "accidentals": r"accidental.*",
    "clefs": r"clef.*",
    "key_time_signatures": r"key(Flat|Natural|Sharp)|timeSig.*",
    "slurs_ties": r"slur|tie",
    "articulations_ornaments_dynamics": (
        r"artic.*|fermata.*|caesura|ornament.*|strings.*|arpeggiato|dynamic.*"
    ),
    "other": (
        r"ledgerLine|augmentationDot|repeatDot|segno|coda|tuplet.*|fingering\d|keyboardPedal.*"
        r"|ottavaBracket"
    ),
}

# The second reader's classes (glyph-1 names, `strips_v2.CLASSES`).
GROUPS_V2 = {
    "noteheads": r"notehead\..*",
    "stems": r"stem",
    "beams": r"beam(\.tremolo)?",
    "flags": r"flag\..*",
    "accidentals": r"accidental\..*",
    "clefs": r"clef\..*",
    "rests": r"rest\..*",
    "dots": r"dot",
    "curves": r"curve",  # ties and slurs: one class
    "ledgers": r"ledger",
    "time_signatures": r"timesig\..*",
    "hairpins": r"hairpin\..*",
    "articulations_ornaments": r"artic\..*|fermata\..*|breath\..*|caesura|ornament\..*|wiggle\..*",
    "other": (
        r"tuplet\..*|tremolo\..*|slash|paren\..*|bracket\..*|octave\..*|extender\..*|ending\..*"
        r"|gliss\..*|repeat\..*|barline\..*"
    ),
}

# Notehead position bands over reference noteheads of the positions label set: |position| 0..4
# is on or between the staff lines, 5..8 near the staff (up to two ledger lines), 9 and beyond
# (including the classes of noteheads beyond the clamped range) far from it.
BANDS = ("staff_0-4", "ledger_5-8", "ledger_9+")


def group_of(name: str, table: dict[str, str] = GROUPS) -> str:
    """The group of a class name in `table`; ValueError unless exactly one group matches."""
    hits = [g for g, pattern in table.items() if re.fullmatch(pattern, name)]
    if len(hits) != 1:
        raise ValueError(f"class {name!r} matches groups {hits}, expected exactly one")
    return hits[0]


def class_groups(names: dict[int, str], table: dict[str, str] = GROUPS) -> dict[int, str]:
    """{class id: group}; ValueError listing every class that maps to no group or to several."""
    out, bad = {}, []
    for c, name in names.items():
        try:
            out[c] = group_of(name, table)
        except ValueError as e:
            bad.append(str(e))
    if bad:
        raise ValueError("class names without a unique group:\n" + "\n".join(bad))
    return out


def class_counts(
    correct: Sequence[bool],
    conf: Sequence[float],
    pred_cls: Sequence[int],
    target_cls: Sequence[int],
    conf_min: float,
    num_classes: int,
) -> tuple[list[int], list[int], list[int]]:
    """Per-class true positives, false positives and false negatives.

    `correct`, `conf` and `pred_cls` describe every detection of the validation set (`correct`:
    matched to a reference of the same class, as Ultralytics matches at IoU 0.5); `target_cls`
    holds the class of every reference box. Detections below `conf_min` are dropped.
    """
    tp, fp = [0] * num_classes, [0] * num_classes
    for ok, s, c in zip(correct, conf, pred_cls, strict=True):
        if s >= conf_min:
            if ok:
                tp[int(c)] += 1
            else:
                fp[int(c)] += 1
    n = [0] * num_classes
    for c in target_cls:
        n[int(c)] += 1
    return tp, fp, [n[c] - tp[c] for c in range(num_classes)]


def scores(tp: int, fp: int, fn: int) -> dict:
    """precision, recall, F1 (NaN where undefined) and the number of reference boxes."""
    p = tp / (tp + fp) if tp + fp else math.nan
    r = tp / (tp + fn) if tp + fn else math.nan
    f1 = 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else math.nan
    return {"precision": p, "recall": r, "F1": f1, "instances": tp + fn}


def group_scores(
    tp: Sequence[int], fp: Sequence[int], fn: Sequence[int], groups: dict[int, str]
) -> dict[str, dict]:
    """{group: scores of the pooled counts of its classes}, in the order of GROUPS (then of
    GROUPS_V2)."""
    pooled = {g: [0, 0, 0] for g in (*GROUPS, *GROUPS_V2)}
    for c, g in groups.items():
        pooled[g][0] += tp[c]
        pooled[g][1] += fp[c]
        pooled[g][2] += fn[c]
    return {g: scores(*v) for g, v in pooled.items() if g in groups.values()}


PER_CLASS_COLUMNS = ["class", "group", "instances", "precision", "recall", "F1", "AP50", "AP50-95"]


def per_class_rows(
    names: dict[int, str],
    groups: dict[int, str],
    tp: Sequence[int],
    fp: Sequence[int],
    fn: Sequence[int],
    ap50: dict[int, float],
    ap50_95: dict[int, float],
) -> list[list]:
    """Rows of PER_CLASS_COLUMNS, lowest recall first; classes without references come last.

    `ap50` and `ap50_95` map class id to AP at IoU 0.5 and averaged over IoU 0.5:0.05:0.95
    (classes missing from them, those without validation references, get NaN).
    """
    rows = []
    for c, name in names.items():
        s = scores(tp[c], fp[c], fn[c])
        row = [name, groups[c], s["instances"], s["precision"], s["recall"], s["F1"]]
        rows.append(row + [ap50.get(c, math.nan), ap50_95.get(c, math.nan)])
    return sorted(rows, key=lambda r: (math.isnan(r[4]), r[4] if not math.isnan(r[4]) else 0))


def band_of(result: NoteheadResult) -> str:
    if result.position is None or abs(result.position) >= 9:
        return BANDS[2]
    return BANDS[0] if abs(result.position) <= 4 else BANDS[1]


def position_bands(results: Iterable[NoteheadResult]) -> dict[str, tuple[int, int]]:
    """{band: (correct, references)} over reference noteheads, in the order of BANDS.

    Takes the output of `train_positions.match_strip`: noteheads of kind `notehead` and those
    beyond the clamped range (`notehead_below`, `notehead_above`, position None).
    """
    out = {b: [0, 0] for b in BANDS}
    for r in results:
        row = out[band_of(r)]
        row[0] += r.correct
        row[1] += 1
    return {b: tuple(v) for b, v in out.items()}
