"""The stitcher's input built from a rendered score's ground truth, for development and the
round trip: what a perfect assembler would hand over, in the events.json fields the assembly
task writes (docs/formats.md section 10, the fields marked M2).

Evaluator-side: it reads truth.json, which no pipeline stage may read. From each page it
takes layout.json, text.json and symbols.json as they are, and events.json with
- every event pointing at the marks truth.json links to it or to its notes (`marks`), every
  note at its notehead (`head`) with the notehead's staff position (`position`) and its
  printed accidental (`accidental`), the written pitch and the tie flag removed;
- per cell the clefs, keys and time signatures printed in it (`signs`), and the curves that
  start in it as ties or slurs with their notes on this page (`spans`), for a stitcher that
  gets no symbols;
- the events the score hides dropped (no assembler can see them), unless `hidden` is set.

With `blind_layout` the layout also loses what only the score knows: the staves' parts and
the cells' bar numbers and indices (counts become 1), as in a predicted layout.
"""

from __future__ import annotations

import copy
from fractions import Fraction
from pathlib import Path

from scorista import formats
from scorista.stitch import marks as mk
from scorista.stitch.pitch import ALTERS, MUSICXML_ACCIDENTAL

FILES = ("layout", "events", "text", "symbols", "truth")
LINKED_FAMILIES = ("notehead", "accidental", "rest", "stem", "flag", "dot", "artic", "beam")


def page_input(folder: Path, **kw) -> tuple:
    folder = Path(folder)
    return prepare(*(formats.load(folder / f"{k}.json") for k in FILES), **kw)


def prepare(
    layout, events, text, symbols, truth, ties=None, hidden=False, blind_layout=False
) -> tuple:
    """(layout, events, text, symbols) for the stitcher from a page's ground-truth files.
    `ties`: curve source id -> whether it is a tie, over all pages of the score
    (`tie_sources`); by default from this page alone."""
    ties = tie_sources([(events, symbols, truth)]) if ties is None else ties
    by_id = {m["id"]: m for m in symbols["marks"]}
    links: dict = {}
    for mid, row in truth["marks"].items():
        if by_id[mid]["cls"].split(".")[0] in LINKED_FAMILIES:
            for target in row["events"]:
                links.setdefault(target, []).append(mid)
    events = copy.deepcopy(events)
    for c in events["cells"]:
        kept = []
        for e in c["events"]:
            if not e["visible"] and not hidden:
                continue
            e["marks"] = list(links.get(e["id"], []))
            for n in e["notes"]:
                own = [by_id[m] for m in links.get(n["id"], [])]
                e["marks"] += [m["id"] for m in own]
                head = next((m for m in own if m["cls"].startswith("notehead")), None)
                acc = next((m for m in own if m["cls"].startswith("accidental")), None)
                if head is not None:
                    n.update(step=None, alter=None, octave=None, tie=False)
                n["position"] = head["position"] if head else None
                n["accidental"] = (
                    MUSICXML_ACCIDENTAL[ALTERS[acc["cls"].split(".")[1]]] if acc else None
                )
                n["head"] = head["id"] if head else None
            kept.append(e)
        c["events"] = kept
    _signs_and_spans(layout, events, symbols, truth, ties, by_id)
    if blind_layout:
        layout = copy.deepcopy(layout)
        for s in layout["systems"]:
            for st in s["staves"]:
                st["part"] = None
        for c in layout["cells"]:
            c["bar"] = {"number": None, "index": None, "count": 1}
    return layout, events, text, symbols


def tie_sources(pages: list) -> dict:
    """curve source id -> whether it is a tie (ground truth: its first note starts a tie),
    from (events, symbols, truth) of every page."""
    out = {}
    for events, symbols, truth in pages:
        tie = {n["id"]: n["tie"] for c in events["cells"] for e in c["events"] for n in e["notes"]}
        for m in symbols["marks"]:
            if m["cls"] != "curve" or "left" in m["open"]:
                continue
            row = truth["marks"][m["id"]]
            if row["events"]:
                out[row["source"]] = tie.get(row["events"][0], False)
    return out


def _signs_and_spans(layout, events, symbols, truth, ties, by_id) -> None:
    idx = formats.LayoutIndex(layout)
    linked = {m for c in events["cells"] for e in c["events"] for m in e["marks"]}
    by_cell = {c["cell"]: c for c in events["cells"]}
    for sid, sm in mk.by_staff(layout, symbols).items():
        cells = idx.staff_cells.get(sid, [])
        for k, cid in enumerate(cells):
            x0 = idx.cell_x_range(cid)[0]
            before = idx.cell_x_range(cells[k - 1])[1] if k else -float("inf")
            marks = [
                m
                for m in sm.marks
                if m["cell"] == cid or (m["cell"] is None and before <= mk.centre(m)[0] < x0)
            ]
            evs = by_cell[cid]["events"]
            placed = []
            for e in evs:
                xs = [
                    by_id[m]["box"][0]
                    for m in e["marks"]
                    if by_id[m]["cls"].startswith(("notehead", "rest"))
                ]
                if xs:
                    placed.append((min(xs), Fraction(e["onset"])))
            end = max(
                (
                    Fraction(e["onset"]) + (0 if e["grace"] else Fraction(e["duration"]))
                    for e in evs
                ),
                default=Fraction(0),
            )
            by_cell[cid]["signs"] = [
                {
                    "kind": kind,
                    "onset": str(min((o for x, o in placed if x > sx), default=end)),
                    "value": value,
                    "marks": ids,
                }
                for sx, kind, value, ids in mk.signs(sm, marks, linked)
                if value is not None
            ]
            spans = []
            for m in marks:
                if m["cls"] != "curve" or m["cell"] != cid:
                    continue
                row = truth["marks"][m["id"]]
                ends = row["events"]  # its start and end, those on this page
                start = ends[0] if ends and "left" not in m["open"] else None
                stop = ends[-1] if ends and "right" not in m["open"] else None
                kind = "tie" if ties.get(row["source"]) else "slur"
                spans.append(
                    {"mark": m["id"], "kind": kind, "start": start, "end": stop, "open": m["open"]}
                )
            by_cell[cid]["spans"] = spans


def score_input(score_dir: Path, symbols: bool = True, **kw) -> list:
    """The pages of one rendered score folder (<set>/<score>/<variant>), in order; without
    their symbols when `symbols` is false."""
    folders = [p for p in sorted(Path(score_dir).glob("pages/*")) if p.is_dir()]
    loaded = [[formats.load(p / f"{k}.json") for k in FILES] for p in folders]
    ties = tie_sources([(f[1], f[3], f[4]) for f in loaded])
    pages = [prepare(*f, ties=ties, **kw) for f in loaded]
    return pages if symbols else [p[:3] for p in pages]
