"""Ground-truth stitcher input for the fixture, and edits of it that the stitcher and
writer tests share: a mark or text block added, a multi-bar rest, a hidden staff."""

import sys
from pathlib import Path

from scorista import formats
from scorista.formats import geometry as geo
from scorista.stitch import build_score

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "score"))
import truth_input  # noqa: E402

FIXTURE = ROOT / "tests" / "data" / "fixtures" / "trio"
PAGE = FIXTURE / "pages" / "0001"


def files() -> dict:
    return {k: formats.load(PAGE / f"{k}.json") for k in truth_input.FILES}


def build(f: dict, **kw) -> dict:
    return build_score([truth_input.prepare(*(f[k] for k in truth_input.FILES), **kw)], "trio")


def notes(score: dict, part: str, bar: int) -> list:
    """(onset, step, alter, octave, tie) of every note of a part in a bar."""
    m = next(m for m in score["measures"] if (m["part"], m["bar"]) == (part, bar))
    return [
        (e["onset"], n["step"], n["alter"], n["octave"], n["tie"])
        for e in m["events"]
        for n in e["notes"]
    ]


def note_by_id(score: dict, nid: str) -> tuple:
    for m in score["measures"]:
        for e in m["events"]:
            for n in e["notes"]:
                if n["id"] == nid:
                    return m["part"], m["bar"], e["onset"], n["step"], n["octave"]
    raise KeyError(nid)


def strip(m: dict) -> list:
    return [
        (e["onset"], e["duration"], e["voice"], e["kind"], e["grace"],
         [(n["step"], n["alter"], n["octave"], n["tie"]) for n in e["notes"]])
        for e in m["events"]
    ]  # fmt: skip


def mark(f: dict, cls: str, staff: str | None = None) -> dict:
    return next(m for m in f["symbols"]["marks"] if m["cls"] == cls and staff in (None, m["staff"]))


def add_mark(f: dict, cls: str, staff: str, box: list, position=None) -> dict:
    idx = formats.LayoutIndex(f["layout"])
    m = {
        "id": f"m{len(f['symbols']['marks'])}x",
        "cls": cls,
        "box": box,
        "geometry": None,
        "open": [],
        "staff": staff,
        "cell": idx.cell_at(staff, (box[0] + box[2]) / 2),
        "position": position,
        "by": "generator",
        "score": None,
    }
    f["symbols"]["marks"].append(m)
    return m


def add_text(f: dict, role: str, string: str, box: list, owner) -> None:
    tid = f"t{len(f['layout']['text_blocks']) + 100}"
    f["layout"]["text_blocks"].append(
        {"id": tid, "box": box, "role": role, "owner": owner, "by": "generator", "score": None}
    )
    f["text"]["blocks"].append(
        {"block": tid, "string": string, "role": role, "by": "generator", "score": None}
    )


def staff_of(f: dict, system: int, row: int) -> dict:
    return f["layout"]["systems"][system]["staves"][row]


def multirest(f: dict) -> None:
    """The cello's bars 1 and 2 as one two-bar rest: one cell, one rest event, the rest glyph
    and the number 2 above the staff."""
    layout = f["layout"]
    idx = formats.LayoutIndex(layout)
    cello = staff_of(f, 0, 2)
    first, second = idx.staff_cells[cello["id"]][:2]
    a, b = idx.cells[first], idx.cells[second]
    barline = idx.barlines[a["right"]]
    barline["crossings"] = [c for c in barline["crossings"] if c["staff"] != cello["id"]]
    a["right"], a["bar"]["count"] = b["right"], 2
    layout["cells"].remove(b)
    x0, x1 = idx.cell_x_range(first)[0], idx.crossing_x(a["right"], cello["id"])
    keep = ("clef", "accidental", "timesig")
    gone = [
        m
        for m in f["symbols"]["marks"]
        if m["cell"] in (first, second) and m["cls"].split(".")[0] not in keep
    ]
    gone += [m for m in f["symbols"]["marks"] if m["cls"] == "clef.c.change"]
    for m in gone:
        f["symbols"]["marks"].remove(m)
        del f["truth"]["marks"][m["id"]]
    for t in layout["text_blocks"]:
        if t["owner"] == second:
            t["owner"] = first
    rest = {"id": "e900", "kind": "rest", "onset": "0", "duration": "3/2", "voice": 1,
            "grace": False, "visible": True, "notes": [], "articulations": []}  # fmt: skip
    cells = f["events"]["cells"]
    cells[:] = [c for c in cells if c["cell"] != second]
    next(c for c in cells if c["cell"] == first)["events"] = [rest]
    mid, top = (x0 + x1) / 2 + 100, cello["lines"][0][0][1]
    glyph = add_mark(f, "rest.doublewhole", cello["id"], [mid, top + 21, mid + 15, top + 42])
    f["truth"]["marks"][glyph["id"]] = {"source": "r1", "events": ["e900"], "fragment": None,
                                        "level": None, "position_from_pitch": None}  # fmt: skip
    add_mark(f, "timesig.2", cello["id"], [mid - 2, top - 60, mid + 20, top - 20])


def drop_staff(f: dict, staff_id: str) -> None:
    """Remove a staff from its system as a score that hides it would."""
    layout, symbols = f["layout"], f["symbols"]
    idx = formats.LayoutIndex(layout)
    system = idx.systems[idx.staff_system[staff_id]]
    system["staves"] = [st for st in system["staves"] if st["id"] != staff_id]
    bottom = system["staves"][-1]
    for b in system["barlines"]:
        b["crossings"] = [c for c in b["crossings"] if c["staff"] != staff_id]
        end = geo.line_y(bottom["lines"][4], b["crossings"][-1]["x"])
        b["ink"] = [[y0, min(y1, round(end, 2))] for y0, y1 in b["ink"] if y0 < end]
    for g in system["groups"]:
        g["staves"] = [s for s in g["staves"] if s != staff_id]
    dropped = {c["id"] for c in layout["cells"] if c["staff"] == staff_id}
    layout["cells"] = [c for c in layout["cells"] if c["staff"] != staff_id]
    blocks = {t["id"] for t in layout["text_blocks"] if t["owner"] in dropped | {staff_id}}
    layout["text_blocks"] = [t for t in layout["text_blocks"] if t["id"] not in blocks]
    f["text"]["blocks"] = [b for b in f["text"]["blocks"] if b["block"] not in blocks]
    for m in [m for m in symbols["marks"] if m["staff"] == staff_id]:
        symbols["marks"].remove(m)
        del f["truth"]["marks"][m["id"]]
    f["events"]["cells"] = [c for c in f["events"]["cells"] if c["cell"] not in dropped]
