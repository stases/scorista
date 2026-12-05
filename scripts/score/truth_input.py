"""The stitcher's input built from a rendered score's ground truth, for development and the
round trip: what a perfect assembler would hand over.

Evaluator-side: it reads truth.json, which no pipeline stage may read. From each page it
takes layout.json, text.json and symbols.json as they are, and events.json with
- every event and note pointing at the marks truth.json links to it (`marks`, the field the
  stitcher reads; docs/formats.md section 10),
- the written pitch and the tie flag removed from every note that has a notehead mark, so
  that the stitcher must find them from staff positions, clefs, keys, accidentals and curves,
- the events the score hides dropped (no assembler can see them), unless `hidden` is set.

With `blind_layout` the layout also loses what only the score knows: the staves' parts and
the cells' bar numbers and indices (counts become 1), as in a predicted layout.
"""

from __future__ import annotations

import copy
from pathlib import Path

from scorista import formats

LINKED_FAMILIES = ("notehead", "accidental", "rest", "stem", "flag", "dot", "artic", "beam")


def page_input(folder: Path, **kw) -> tuple:
    folder = Path(folder)
    files = [formats.load(folder / f"{k}.json") for k in FILES]
    return prepare(*files, **kw)


FILES = ("layout", "events", "text", "symbols", "truth")


def prepare(layout, events, text, symbols, truth, hidden=False, blind_layout=False) -> tuple:
    """(layout, events, text, symbols) for the stitcher from a page's ground-truth files."""
    family = {m["id"]: m["cls"].split(".")[0] for m in symbols["marks"]}
    links: dict = {}
    for mid, row in truth["marks"].items():
        if family[mid] in LINKED_FAMILIES:
            for target in row["events"]:
                links.setdefault(target, []).append(mid)
    events = copy.deepcopy(events)
    for c in events["cells"]:
        kept = []
        for e in c["events"]:
            if not e["visible"] and not hidden:
                continue
            e["marks"] = [m for m in links.get(e["id"], []) if family[m] != "notehead"]
            for n in e["notes"]:
                n["marks"] = links.get(n["id"], [])
                if any(family[m] == "notehead" for m in n["marks"]):
                    for k in ("step", "alter", "octave"):
                        del n[k]
                    n["tie"] = False
            kept.append(e)
        c["events"] = kept
    if blind_layout:
        layout = copy.deepcopy(layout)
        for s in layout["systems"]:
            for st in s["staves"]:
                st["part"] = None
        for c in layout["cells"]:
            c["bar"] = {"number": None, "index": None, "count": 1}
    return layout, events, text, symbols


def score_input(score_dir: Path, **kw) -> list:
    """The pages of one rendered score folder (<set>/<score>/<variant>), in order."""
    return [page_input(p, **kw) for p in sorted(Path(score_dir).glob("pages/*")) if p.is_dir()]
