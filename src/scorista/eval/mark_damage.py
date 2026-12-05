"""Deliberate damage to the marks of a page, for robustness measurements.

    damaged, log = damage_marks(symbols, layout, delete=0.05, shift=0.05, relabel=0.05, seed=1)

Every mark draws one uniform number u: u < delete deletes it; else u < delete + shift moves
it; else u < delete + shift + relabel gives it another class; else it is kept. So each rate is
the share of marks that get that damage (the three are exclusive), and the same seed gives
the same damage.

- delete: the mark is removed.
- shift: the mark (box and geometry) moves by half a staff space of its staff up, down, left
  or right, chosen at random among the moves that keep it on the page when `size` is given
  (none left: the mark stays); its `position` stays as it was, as when a reader's box is off
  but its class is not, so a notehead moved up or down disagrees with the position measured
  from the staff lines by one step; its `cell` follows the anchor rule (it may move into the
  next cell). A mark without a staff drawn for a shift stays as it is (no other damage).
- relabel: the class becomes another class of the same family in vocabulary `glyph-1`
  (`scorista.generator.vocabulary`), drawn at random, keeping the `small` variant: a black
  notehead may become a half notehead, an eighth rest a quarter rest. Families with one class
  (stems, beams, ledger lines, curves, dots) are not relabelled.

The result is a valid symbols.json of kind `"prediction"`, with every changed mark `by`
`"rule"` and the rule named in `edited_by`. The log lists every damaged mark: `op`, `mark`
(id), `cls`, `cell`, and `new_cls` or `new_cell`; `damaged_cells(log)` gives the cells a
check should flag.
"""

from __future__ import annotations

import copy
import random

from scorista.formats import LayoutIndex, sort_marks
from scorista.formats.geometry import anchor, derived_box
from scorista.formats.schema import family
from scorista.generator.vocabulary import GLYPHS

NAME = "scorista.eval.mark_damage"
CLASSES = sorted(set(GLYPHS.values()))


def damage_marks(
    symbols: dict, layout: dict, *, delete=0.0, shift=0.0, relabel=0.0, seed=0, size=None
):
    """Damage the marks of one page; returns (damaged symbols, log). `size` is the page's
    (width, height): a shift that would leave the page is not drawn. See the module
    docstring."""
    if min(delete, shift, relabel) < 0 or delete + shift + relabel > 1:
        raise ValueError(f"rates must be at least 0 and sum to at most 1: {delete, shift, relabel}")
    rng = random.Random(seed)
    index = LayoutIndex(layout)
    marks, log = [], []
    for m in symbols["marks"]:
        u = rng.random()
        entry = {"mark": m["id"], "cls": m["cls"], "cell": m["cell"]}
        if u < delete:
            log.append({"op": "delete", **entry})
            continue
        m = copy.deepcopy(m)
        if u < delete + shift:
            if m["staff"] is None:  # nothing to measure half a staff space by: left as it is
                marks.append(m)
                continue
            step = index.staves[m["staff"]]["staff_space"] / 2
            moves = [
                (dx, dy)
                for dx, dy in ((step, 0), (-step, 0), (0, step), (0, -step))
                if size is None or _inside(m["box"], dx, dy, size)
            ]
            if not moves:
                marks.append(m)
                continue
            dx, dy = rng.choice(moves)
            _move(m, dx, dy)
            m["cell"] = index.cell_at(m["staff"], anchor(m)[0])
            m["by"], m["score"] = "rule", None
            log.append({"op": "shift", **entry, "new_cell": m["cell"]})
        elif u < delete + shift + relabel and (others := _others(m["cls"])):
            m["cls"] = rng.choice(others)
            m["by"], m["score"] = "rule", None
            log.append({"op": "relabel", **entry, "new_cls": m["cls"]})
        marks.append(m)
    editors = symbols["edited_by"]
    if log and {"kind": "rule", "name": NAME} not in editors:
        editors = [*editors, {"kind": "rule", "name": NAME}]
    out = {**symbols, "kind": "prediction", "edited_by": editors, "marks": marks}
    return sort_marks(out), log


def _inside(box, dx, dy, size) -> bool:
    x0, y0, x1, y1 = box
    return x0 + dx >= 0 and y0 + dy >= 0 and x1 + dx <= size[0] and y1 + dy <= size[1]


def damaged_cells(log: list) -> set:
    """The cells a damaged mark belonged to before or after the damage."""
    return {c for e in log for c in (e["cell"], e.get("new_cell")) if c is not None}


def _others(cls: str) -> list:
    small = cls.endswith(".small")
    base = cls.removesuffix(".small")
    same = [c for c in CLASSES if family(c) == family(base) and c != base]
    return [c + ".small" if small else c for c in same]


def _move(m: dict, dx: float, dy: float) -> None:
    g = m["geometry"]
    if g is None:
        x0, y0, x1, y1 = m["box"]
        m["box"] = [round(x0 + dx, 2), round(y0 + dy, 2), round(x1 + dx, 2), round(y1 + dy, 2)]
        return
    if g["kind"] == "segments":
        g["segments"] = [[_pt(p, dx, dy), _pt(q, dx, dy)] for p, q in g["segments"]]
    else:
        g["points"] = [_pt(p, dx, dy) for p in g["points"]]
    m["box"] = [round(v, 2) for v in derived_box(g)]


def _pt(p, dx, dy):
    return [round(p[0] + dx, 2), round(p[1] + dy, 2)]
