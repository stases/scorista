"""Small hand-built documents for the stitcher's rules: pages as (layout, events, text) with
events in the assembly task's fields (staff positions, signs, spans), no symbols. Geometry is
schematic: staves 100 px apart, bars 200 px wide unless `page` is told otherwise."""

from fractions import Fraction

TREBLE = {"kind": "clef", "onset": "0", "value": {"sign": "G", "line": 2, "octave": 0}}


def time(beats, beat_type, onset="0"):
    return {"kind": "time", "onset": onset, "value": {"beats": beats, "beat_type": beat_type}}


def key(fifths, onset="0"):
    return {"kind": "key", "onset": onset, "value": {"fifths": fifths}}


def note(nid, onset, duration, *positions, voice=1, acc=None, grace=False):
    """A note event; `positions` are staff positions (0 is B4 in the treble clef), `acc` the
    printed accidentals per position (MusicXML names) as a dict."""
    acc = acc or {}
    return {
        "id": nid,
        "kind": "note",
        "onset": str(Fraction(onset)),
        "duration": str(Fraction(duration)),
        "voice": voice,
        "grace": grace,
        "visible": True,
        "notes": [
            {"id": f"{nid}n{k}", "step": None, "alter": None, "octave": None, "tie": False,
             "position": p, "accidental": acc.get(p), "head": None}
            for k, p in enumerate(positions)
        ],
        "articulations": [],
        "marks": [],
    }  # fmt: skip


def rest(rid, onset, duration, voice=1, whole_bars=None):
    return {
        "id": rid,
        "kind": "rest",
        "onset": str(Fraction(onset)),
        "duration": str(Fraction(duration)),
        "voice": voice,
        "grace": False,
        "visible": True,
        "notes": [],
        "articulations": [],
        "marks": [],
        "whole_bars": whole_bars,
    }


def span(mark, kind, start=None, end=None, open_=()):
    return {"mark": mark, "kind": kind, "start": start, "end": end, "open": list(open_)}


def page(systems, k=0, bar_numbers=None, spans=True, groups=None, widths=None, gaps=None):
    """systems: a list of systems, each a list of staves {part, name, cells}; a cell is
    {events, signs, spans, count (bars it stands for)}. Bar indices are left unknown, as in a
    prediction. `bar_numbers`: {system index: (printed number, column)}; `spans` false
    leaves the cells without spans (events that only flag tie starts); `groups`: {system
    index: [(kind, [staff rows])]}, braces and brackets; `widths`: {system index: bar width}
    (the barlines of systems of other music stand elsewhere); `gaps`: {system index: px} of
    extra space above a system."""
    layout = {"systems": [], "cells": [], "text_blocks": []}
    cells, blocks = [], []
    y = 0
    for si, system in enumerate(systems):
        y += (gaps or {}).get(si, 0)
        n = len(system[0]["cells"])
        w = (widths or {}).get(si, 200)
        sys_out = {"id": f"p{k}sy{si}", "staves": [], "barlines": [], "groups": []}
        for ri, staff in enumerate(system):
            sid = f"p{k}st{si}.{ri}"
            lines = [[[0, y + 10 * i], [w * n, y + 10 * i]] for i in range(5)]
            sys_out["staves"].append(
                {"id": sid, "part": staff.get("part"), "lines": lines, "staff_space": 10.0}
            )
            for ci, cell in enumerate(staff["cells"]):
                cid = f"p{k}c{si}.{ri}.{ci}"
                layout["cells"].append(
                    {
                        "id": cid,
                        "staff": sid,
                        "left": f"p{k}b{si}.{ci}",
                        "right": f"p{k}b{si}.{ci + 1}",
                        "bar": {"number": None, "index": None, "count": cell.get("count", 1)},
                    }
                )
                cells.append(
                    {"cell": cid, "events": cell["events"], "signs": cell.get("signs", [])}
                    | ({"spans": cell.get("spans", [])} if spans else {})
                )
            if staff.get("name"):
                tid = f"p{k}t{si}.{ri}"
                layout["text_blocks"].append(
                    {"id": tid, "box": [-60, y, -10, y + 40], "role": "instrument_name",
                     "owner": sid}
                )  # fmt: skip
                blocks.append({"block": tid, "string": staff["name"], "role": "instrument_name"})
            y += 100
        staff_ids = [st["id"] for st in sys_out["staves"]]
        for b in range(n + 1):
            sys_out["barlines"].append(
                {
                    "id": f"p{k}b{si}.{b}",
                    "kind": "start" if b == 0 else "single",
                    "crossings": [{"staff": s, "x": w * b} for s in staff_ids],
                }
            )
        for gk, (kind, rows) in enumerate((groups or {}).get(si, [])):
            box_top = sys_out["staves"][rows[0]]["lines"][0][0][1]
            box_bottom = sys_out["staves"][rows[-1]]["lines"][4][0][1]
            sys_out["groups"].append(
                {"id": f"p{k}g{si}.{gk}", "kind": kind, "box": [-20, box_top, -5, box_bottom],
                 "staves": [sys_out["staves"][r]["id"] for r in rows]}
            )  # fmt: skip
        if bar_numbers and si in bar_numbers:
            number, column = bar_numbers[si]
            tid = f"p{k}n{si}"
            top = sys_out["staves"][0]["lines"][0][0][1]
            layout["text_blocks"].append(
                {"id": tid, "box": [w * column + 5, top - 30, w * column + 25, top - 15],
                 "role": "bar_number", "owner": sys_out["id"]}
            )  # fmt: skip
            blocks.append({"block": tid, "string": number, "role": "bar_number"})
        layout["systems"].append(sys_out)
    text = {"blocks": blocks} if blocks else None
    return layout, {"cells": cells}, text
