"""Count scores of a page layout: systems per page, staves per system, bars per staff row.

`page_counts` reads the structure of a page from boxes (predicted or true): systems top to
bottom, the staff rows of each system top to bottom, the bars in each row. Duplicate boxes
of one object (a staff found twice, two overlapping bar boxes) count once. `count_scores`
compares predicted with true structures: a system is compared only on a page whose number
of systems is right, and a staff row only in a system whose number of staves is right;
everything that cannot be compared counts as wrong.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from scorista.layout.labels import CLASS_ID

SAME = 0.5  # overlap share (of the smaller extent) above which two boxes are one object


def _overlap(a0, a1, b0, b1) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0)) / max(min(a1 - a0, b1 - b0), 1e-9)


def _inside(box, outer) -> bool:
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return outer[0] <= cx <= outer[2] and outer[1] <= cy <= outer[3]


def _distinct(boxes, same) -> list:
    """Boxes in the given order (highest score first), without those that are `same` as a
    box already kept."""
    kept = []
    for b in boxes:
        if not any(same(b, k) for k in kept):
            kept.append(b)
    return kept


def _same_box(a, b) -> bool:
    return _overlap(a[0], a[2], b[0], b[2]) > SAME and _overlap(a[1], a[3], b[1], b[3]) > SAME


def page_counts(boxes) -> list[list[int]]:
    """Bars per staff row per system, from [(class id, (x0, y0, x1, y1))] in score order."""
    of = {c: [b for k, b in boxes if k == CLASS_ID[c]] for c in ("system", "staff", "bar")}
    systems = sorted(_distinct(of["system"], _same_box), key=lambda b: b[1])
    out = []
    for sb in systems:
        staves = [b for b in of["staff"] if _inside(b, sb)]
        rows = _distinct(staves, lambda a, b: _overlap(a[1], a[3], b[1], b[3]) > SAME)
        rows.sort(key=lambda b: b[1])
        bars = [[] for _ in rows]
        for b in of["bar"]:
            if not _inside(b, sb) or not rows:
                continue
            k = max(range(len(rows)), key=lambda i: _overlap(b[1], b[3], rows[i][1], rows[i][3]))
            if _overlap(b[1], b[3], rows[k][1], rows[k][3]) > SAME:
                if not any(_overlap(b[0], b[2], o[0], o[2]) > SAME for o in bars[k]):
                    bars[k].append(b)
        out.append([len(r) for r in bars])
    return out


def count_scores(pred_pages, true_pages) -> dict:
    """systems_exact (share of pages), staves_exact (share of true systems), bars_exact (share
    of true staff rows) of predicted against true `page_counts` structures."""
    pages = systems = rows = 0
    ok_pages = ok_systems = ok_rows = 0
    for pred, true in zip(pred_pages, true_pages, strict=True):
        pages += 1
        systems += len(true)
        rows += sum(len(s) for s in true)
        if len(pred) != len(true):
            continue
        ok_pages += 1
        for p, t in zip(pred, true, strict=True):
            if len(p) != len(t):
                continue
            ok_systems += 1
            ok_rows += sum(a == b for a, b in zip(p, t, strict=True))
    nan = float("nan")
    return {
        "systems_exact": ok_pages / pages if pages else nan,
        "staves_exact": ok_systems / systems if systems else nan,
        "bars_exact": ok_rows / rows if rows else nan,
    }


def musicxml_counts(path: str | Path) -> list[list[int]]:
    """The true structure of a scanned page from its MusicXML (one page per file): systems
    start at the first measure and at every `new-system` or `new-page` print; every part
    contributes its `staves`; a multi-bar rest is one drawn bar."""
    root = ET.parse(path).getroot()
    parts = root.findall("part")
    staves = sum(max([1] + [int(s.text) for s in p.iter("staves")]) for p in parts)
    bars, skip = [], 0
    for i, m in enumerate(parts[0].findall("measure")):
        prints = m.findall("print")
        if i == 0 or any("yes" in (p.get("new-system"), p.get("new-page")) for p in prints):
            bars.append(0)
        if skip:
            skip -= 1
            continue
        bars[-1] += 1
        rest = m.find("attributes/measure-style/multiple-rest")
        if rest is not None and rest.text and int(rest.text) > 1:
            skip = int(rest.text) - 1
    return [[b] * staves for b in bars]
