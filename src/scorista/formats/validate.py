"""Load, write and validate stage files (docs/formats.md).

`validate_file(path)` checks one file on its own; `validate_page_set(folder)` checks the
files of one page folder, each on its own and against each other; `validate_score_set(folder)`
checks a score folder (score.json and every page folder under pages/). All three return a
list of problems, empty when everything is valid, and never raise on bad input.
`load_stage_inputs(folder, stage)` gives a pipeline stage the files it may read and no others.
"""

from __future__ import annotations

import itertools
import json
import random
import re
import struct
import zlib
from collections import Counter
from pathlib import Path

from . import geometry as geo
from ._check import parse_fraction, show
from .schema import (
    CELLS,
    CURVE_FAMILIES,
    EVENTS,
    FILE_NAMES,
    GROUND_TRUTH_PRODUCERS,
    IMAGE_NAME,
    LAYOUT,
    MEASURED_FAMILIES,
    OPTIONAL_POSITION_FAMILIES,
    PAGE,
    POSITION_FAMILIES,
    SCHEMAS,
    SCORE,
    STEPS,
    STROKE_FAMILIES,
    SYMBOLS,
    TEXT,
    TRUTH,
    family,
    versions,
)

TOL = 0.011  # px; stored numbers are rounded to 0.01 px by writers
PAGE_STAGE_FILES = (LAYOUT, CELLS, SYMBOLS, TEXT, EVENTS, TRUTH)
# which other files of the page folder each file needs to be checked against
NEEDS = {
    LAYOUT: (),
    CELLS: (LAYOUT,),
    SYMBOLS: (LAYOUT,),
    TEXT: (LAYOUT,),
    EVENTS: (LAYOUT,),
    TRUTH: (LAYOUT, SYMBOLS, EVENTS),
}
CELL_ROLES = ("tempo", "dynamic", "direction", "lyric")
# the files each pipeline stage may read (docs/formats.md, section 3); truth.json only the
# evaluator and the evaluator-side data tools
STAGE_INPUTS = {
    "layout": (PAGE,),
    "cutter": (PAGE, LAYOUT, SYMBOLS),
    "reader": (PAGE, LAYOUT, CELLS, SYMBOLS),
    "text": (PAGE, LAYOUT),
    "assembler": (PAGE, LAYOUT, SYMBOLS),
    "stitcher": (PAGE, LAYOUT, SYMBOLS, TEXT, EVENTS),
    "checks": (PAGE, LAYOUT, SYMBOLS, TEXT, EVENTS),
    "exporter": (PAGE, TEXT),  # and score.json from the score folder
    "viewer": (PAGE, LAYOUT, CELLS, SYMBOLS, TEXT, EVENTS),
    "viewer_ground_truth": (PAGE, LAYOUT, CELLS, SYMBOLS, TEXT, EVENTS, TRUTH),
    "evaluator": (PAGE, LAYOUT, CELLS, SYMBOLS, TEXT, EVENTS, TRUTH),
}
PAGE_FOLDER_RE = re.compile(r"[0-9]{4}")


# ---- reading and writing ------------------------------------------------------------------
def _no_duplicates(pairs):
    keys = [k for k, _ in pairs]
    twice = sorted(k for k, n in Counter(keys).items() if n > 1)
    if twice:
        raise ValueError(f"duplicate keys {twice}")
    return dict(pairs)


def _no_constant(name):
    raise ValueError(f"{name} is not a JSON number")


def loads(text: str):
    """Parse stage-file JSON: duplicate keys, NaN and Infinity are errors."""
    return json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)


def load(path):
    """Parse a stage file (UTF-8 JSON). Raises OSError or ValueError on unreadable input."""
    return loads(Path(path).read_bytes().decode("utf-8"))


def dumps(obj) -> str:
    """The canonical text of a stage file: UTF-8 JSON, one-space indent, final newline. Keys
    are written in the order of `obj`; the validator requires the specified order."""
    return json.dumps(obj, ensure_ascii=False, indent=1, allow_nan=False) + "\n"


def dump(obj, path) -> None:
    Path(path).write_text(dumps(obj), encoding="utf-8")


def sort_marks(symbols: dict) -> dict:
    """Put the marks of a symbols dict in canonical order (in place) and return it."""
    symbols["marks"].sort(key=geo.mark_order_key)
    return symbols


def relabel_marks(symbols: dict, truth: dict | None = None, seed: int = 0):
    """Give every mark a fresh random id (and the truth rows with it), shuffle the marks and
    restore canonical order. Returns new dicts; a stage that reads only symbols.json must
    give the same result on them (docs/formats.md, "Ids and order")."""
    rng = random.Random(seed)
    new_ids: dict = {}
    for m in symbols["marks"]:
        while (nid := f"r{rng.getrandbits(48):012x}") in new_ids.values():
            pass
        new_ids[m["id"]] = nid
    marks = [{**m, "id": new_ids[m["id"]]} for m in symbols["marks"]]
    rng.shuffle(marks)
    out = sort_marks({**symbols, "marks": marks})
    if truth is None:
        return out
    rows = {new_ids[k]: v for k, v in truth["marks"].items() if k in new_ids}
    marks_rows = {m["id"]: rows[m["id"]] for m in out["marks"] if m["id"] in rows}
    return out, {**truth, "marks": marks_rows}


def load_stage_inputs(folder, stage: str) -> dict:
    """The parsed files of a page folder that `stage` may read, by format name. Files the
    stage may not read are never opened; raises KeyError for an unknown stage."""
    folder = Path(folder)
    out = {}
    for fmt in STAGE_INPUTS[stage]:
        path = folder / FILE_NAMES[fmt]
        if path.exists():
            out[fmt] = load(path)
    return out


# ---- helpers --------------------------------------------------------------------------------
_UNREAD = object()


def _read(path: Path, problems: list):
    try:
        return load(path)
    except (OSError, ValueError, RecursionError) as e:
        problems.append(f"{path.name}: cannot read: {type(e).__name__}: {e}")
        return _UNREAD


def _structure(obj, name: str, expected: str | None = None) -> list[str]:
    """Format, version and field table of one parsed file."""
    if not isinstance(obj, dict):
        return [f"{name}: expected a JSON object, got {show(obj)}"]
    fmt = obj.get("format")
    if not isinstance(fmt, str) or fmt not in SCHEMAS:
        return [f"{name}: format {show(fmt)} is not a stage file format"]
    if expected is not None and fmt != expected:
        return [f"{name}: format is {fmt!r}, expected {expected!r} in a file of this name"]
    if obj.get("version") not in versions(fmt) or isinstance(obj.get("version"), bool):
        v = show(obj.get("version"))
        known = ", ".join(map(str, versions(fmt)))
        return [f"{name}: version {v} is not supported (this reader: {known})"]
    problems: list[str] = []
    SCHEMAS[fmt](obj, name, problems)
    return problems


def png_info(path: Path):
    """(width, height, bit depth, colour type) of a complete, decodable, non-interlaced PNG,
    or a string that says what is wrong."""
    try:
        data = Path(path).read_bytes()
    except OSError as e:
        return f"cannot read: {e}"
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return "not a PNG file"
    pos, chunks = 8, []
    while pos + 12 <= len(data):
        (n,) = struct.unpack(">I", data[pos : pos + 4])
        kind, body = data[pos + 4 : pos + 8], data[pos + 8 : pos + 8 + n]
        if len(body) != n or pos + 12 + n > len(data):
            return "truncated chunk"
        (crc,) = struct.unpack(">I", data[pos + 8 + n : pos + 12 + n])
        if zlib.crc32(kind + body) != crc:
            return f"bad CRC in chunk {kind!r}"
        chunks.append((kind, body))
        pos += 12 + n
    if not chunks or chunks[0][0] != b"IHDR" or chunks[-1][0] != b"IEND":
        return "missing IHDR or IEND"
    w, h, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", chunks[0][1])
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(colour)
    if channels is None or interlace != 0:
        return f"unsupported colour type {colour} or interlacing"
    try:
        raw = zlib.decompress(b"".join(b for k, b in chunks if k == b"IDAT"))
    except zlib.error as e:
        return f"image data does not decompress: {e}"
    if len(raw) != h * (1 + (w * channels * depth + 7) // 8):
        return "image data has the wrong size"
    return w, h, depth, colour


def _inside(box, size) -> bool:
    return size is None or (0 <= box[0] and 0 <= box[1] and box[2] <= size[0] and box[3] <= size[1])


def _objects_with_agent(fmt: str, obj: dict):
    if fmt == LAYOUT:
        for s in obj["systems"]:
            yield f"systems (id {s['id']})", s
            for key in ("staves", "barlines", "groups"):
                for o in s[key]:
                    yield f"{key} (id {o['id']})", o
        for t in obj["text_blocks"]:
            yield f"text_blocks (id {t['id']})", t
    elif fmt == SYMBOLS:
        for m in obj["marks"]:
            yield f"marks (id {m['id']})", m
    elif fmt == TEXT:
        for b in obj["blocks"]:
            yield f"blocks (block {b['block']})", b


def _check_agents(fmt: str, obj: dict, name: str, p: list) -> None:
    """Who made each object, and its confidence, agree with the file's kind and editors."""
    if fmt == TRUTH and obj["kind"] != "ground-truth":
        p.append(f"{name}: kind is {obj['kind']!r}; truth.json is always ground-truth")
    gt = obj["kind"] == "ground-truth"
    allowed = GROUND_TRUTH_PRODUCERS.get(fmt, ("generator", "person"))
    if gt and obj["producer"]["kind"] not in allowed:
        p.append(f"{name}: a ground-truth file produced by a {obj['producer']['kind']}")
    editors = [(e["kind"], e["name"]) for e in obj["edited_by"]]
    if len(set(editors)) != len(editors):
        p.append(f"{name}: edited_by names an editor twice: {editors}")
    changers = set()
    for where, o in _objects_with_agent(fmt, obj):
        if o["by"] != obj["producer"]["kind"]:
            changers.add(o["by"])
        if gt and o["by"] not in ("generator", "person"):
            p.append(f"{name} {where}: by {o['by']!r} in a ground-truth file")
        if o["by"] == "model" and o["score"] is None:
            p.append(f"{name} {where}: made by a model but has no score")
        if o["by"] in ("generator", "person") and o["score"] is not None:
            p.append(f"{name} {where}: score {o['score']} on an object made by a {o['by']}")
    missing = sorted(changers - {k for k, _ in editors})
    if missing:
        p.append(
            f"{name}: objects last changed by a {', '.join(missing)}, but edited_by names "
            f"no such editor"
        )


def _unique(ids, name: str, p: list) -> None:
    twice = sorted(i for i, k in Counter(ids).items() if k > 1)
    if twice:
        p.append(f"{name}: ids not unique: {twice[:10]}")


def _note_key(n: dict) -> tuple:
    if n["step"] is None:  # read, before the score stage gives it a pitch: its staff position
        return (n.get("position") or 0, 0)  # a missing position is reported on its own
    return (n["octave"] * 7 + STEPS.index(n["step"]), n["alter"])


def _above(a: dict, b: dict) -> bool:
    """Staff a lies above staff b: compared where both have lines, else at their starts."""
    (a0, a1), (b0, b1) = geo.staff_x_range(a), geo.staff_x_range(b)
    x0, x1 = max(a0, b0), min(a1, b1)
    if x0 <= x1:
        x = (x0 + x1) / 2
        return geo.line_y(a["lines"][4], x) < geo.line_y(b["lines"][0], x)
    return a["lines"][4][0][1] < b["lines"][0][0][1]


# ---- single files ---------------------------------------------------------------------------
def _check_page(o: dict, name: str, p: list) -> None:
    if (o["source"] == "render") != (o["render"] is not None):
        p.append(f"{name}: render must be set exactly when source is 'render'")
    if o["render"] is not None and o["score"] is None:
        p.append(f"{name}: a rendered page names the score it was rendered from")


def _check_layout(o: dict, name: str, p: list, size=None) -> None:
    ids = [s["id"] for s in o["systems"]]
    for s in o["systems"]:
        ids += [x["id"] for k in ("staves", "barlines", "groups") for x in s[k]]
    ids += [c["id"] for c in o["cells"]] + [t["id"] for t in o["text_blocks"]]
    n = len(p)
    _unique(ids, name, p)
    if len(p) > n:
        return
    idx = geo.LayoutIndex(o)
    gt = o["kind"] == "ground-truth"

    for s in o["systems"]:
        sw = f"{name} system {s['id']}"
        parts = [st["part"] for st in s["staves"] if st["part"] is not None]
        if len(set(parts)) != len(parts):
            p.append(f"{sw}: a part appears on two staves of one system: {sorted(parts)}")
        for st in s["staves"]:
            _check_staff(st, f"{name} staff {st['id']}", gt, size, p)
    if len(p) > n:
        return
    for s in o["systems"]:
        for a, b in itertools.pairwise(s["staves"]):
            if not _above(a, b):
                p.append(
                    f"{name} system {s['id']}: staves {a['id']}, {b['id']} "
                    f"not ordered top to bottom"
                )
    for s0, s1 in itertools.pairwise(o["systems"]):
        if not _above(s0["staves"][-1], s1["staves"][0]):
            p.append(f"{name}: systems {s0['id']}, {s1['id']} not ordered top to bottom")
    for s in o["systems"]:
        _check_barlines(s, idx, name, size, p)
    if len(p) > n:
        return  # cells and text are checked against sound staves and barlines
    _check_cells(o, idx, name, p)
    if len(p) > n:
        return

    keys = [geo.text_order_key(t) for t in o["text_blocks"]]
    if keys != sorted(keys):
        p.append(f"{name}: text_blocks not in canonical order (top to bottom, then left to right)")
    for t in o["text_blocks"]:
        w = f"{name} text block {t['id']}"
        if not _inside(t["box"], size):
            p.append(f"{w}: box {t['box']} outside the page")
        _check_text_owner(t["role"], t, idx, w, p)


def _check_staff(st: dict, w: str, gt: bool, size, p: list) -> None:
    lines = st["lines"]
    xs = [pt[0] for pt in lines[0]]
    if any([pt[0] for pt in line] != xs for line in lines):
        p.append(f"{w}: the five lines are not sampled at the same x positions")
        return
    if any(a >= b for a, b in itertools.pairwise(xs)):
        p.append(f"{w}: line samples not strictly increasing in x")
        return
    for i in range(len(xs)):
        ys = [line[i][1] for line in lines]
        if any(a >= b for a, b in itertools.pairwise(ys)):
            p.append(f"{w}: lines not ordered top to bottom at x = {xs[i]}")
            return
    if size is not None and not all(
        0 <= x <= size[0] and 0 <= y <= size[1] for line in lines for x, y in line
    ):
        p.append(f"{w}: a line point lies outside the {size[0]}x{size[1]} page")
    if abs(st["staff_space"] - geo.staff_space(st)) > TOL:
        p.append(
            f"{w}: staff_space {st['staff_space']} is not the mean line distance "
            f"{geo.staff_space(st):.3f} of its lines"
        )
    if gt and st["part"] is None:
        p.append(f"{w}: part is null in a ground-truth layout")


def _check_barlines(s: dict, idx: geo.LayoutIndex, name: str, size, p: list) -> None:
    order = [st["id"] for st in s["staves"]]
    for b in s["barlines"]:
        w = f"{name} barline {b['id']}"
        staves = [c["staff"] for c in b["crossings"]]
        if any(x not in order for x in staves):
            p.append(f"{w}: crosses a staff that is not in system {s['id']}")
            continue
        if [order.index(x) for x in staves] != sorted({order.index(x) for x in staves}):
            p.append(f"{w}: crossings not listed once each, top to bottom")
            continue
        spans = []
        for c in b["crossings"]:
            st = idx.staves[c["staff"]]
            x0, x1 = geo.staff_x_range(st)
            if not x0 - st["staff_space"] <= c["x"] <= x1 + st["staff_space"]:
                p.append(f"{w}: x {c['x']} on staff {c['staff']} is off the staff's lines")
            spans.append((geo.line_y(st["lines"][0], c["x"]), geo.line_y(st["lines"][4], c["x"])))
        if (b["kind"] == "invisible") != (not b["ink"]) or (b["width"] > 0) != bool(b["ink"]):
            p.append(
                f"{w}: kind {b['kind']!r}, width {b['width']} and {len(b['ink'])} ink "
                f"intervals; printed barlines have ink and width, invisible ones neither"
            )
        for y0, y1 in b["ink"]:
            if not y0 < y1 or (size is not None and not (0 <= y0 and y1 <= size[1])):
                p.append(f"{w}: ink interval [{y0}, {y1}] is empty or off the page")
        if any(a[1] > c[0] for a, c in itertools.pairwise(b["ink"])):
            p.append(f"{w}: ink intervals not sorted and disjoint")
        if b["ink"]:
            gap = idx.staves[staves[0]]["staff_space"]
            lo, hi = spans[0][0] - gap, spans[-1][1] + gap
            for y0, y1 in b["ink"]:
                if (
                    y0 < lo
                    or y1 > hi
                    or not any(y0 < sb and y1 > st for st, sb in spans)
                    and not any(a[1] <= y0 and y1 <= c[0] for a, c in itertools.pairwise(spans))
                ):
                    p.append(
                        f"{w}: ink [{y0}, {y1}] is neither on nor between the staves it crosses"
                    )
            for (top, bottom), staff in zip(spans, staves, strict=True):
                if not any(y0 <= top + 1 and y1 >= bottom - 1 for y0, y1 in b["ink"]):
                    p.append(
                        f"{w}: no ink interval covers staff {staff} from its top to its bottom line"
                    )
    for a, b in itertools.pairwise(s["barlines"]):
        for c in a["crossings"]:
            xb = idx.crossing_x(b["id"], c["staff"]) if b["id"] in idx.barlines else None
            if xb is not None and c["x"] >= xb:
                p.append(
                    f"{name} barlines {a['id']}, {b['id']}: not ordered left to right "
                    f"on staff {c['staff']}"
                )
                break
    starts = [b for b in s["barlines"] if b["kind"] == "start"]
    if starts and s["barlines"][0]["kind"] != "start" or len(starts) > 1:
        p.append(
            f"{name} system {s['id']}: a 'start' barline must be the system's first and only one"
        )
    for g in s["groups"]:
        pos = [order.index(x) for x in g["staves"] if x in order]
        if len(pos) != len(g["staves"]) or pos != list(range(pos[0], pos[0] + len(pos))):
            p.append(
                f"{name} group {g['id']}: staves are not consecutive staves of system {s['id']}"
            )
        if not _inside(g["box"], size):
            p.append(f"{name} group {g['id']}: box {g['box']} outside the page")


def _check_cells(o: dict, idx: geo.LayoutIndex, name: str, p: list) -> None:
    gt = o["kind"] == "ground-truth"
    order = [st["id"] for s in o["systems"] for st in s["staves"]]
    keys = []
    for c in o["cells"]:
        w = f"{name} cell {c['id']}"
        if c["staff"] not in idx.staves:
            p.append(f"{w}: staff {c['staff']!r} is not a staff of this layout")
            return
        for side in ("left", "right"):
            b = c[side]
            if b is not None and (b not in idx.barlines or idx.crossing_x(b, c["staff"]) is None):
                p.append(f"{w}: {side} {b!r} is not a barline crossing staff {c['staff']}")
                return
        if gt and c["bar"]["index"] is None:
            p.append(f"{w}: bar index is null in a ground-truth layout")
        x0, x1 = idx.cell_x_range(c["id"])
        if not x0 < x1:
            p.append(f"{w}: left border x {x0} is not left of right border x {x1}")
        keys.append((order.index(c["staff"]), x0))
    if keys != sorted(keys):
        p.append(
            f"{name}: cells not in canonical order (by staff top to bottom, then left to right)"
        )

    # the cells of a staff tile it from its first border to its last barline; a repeat start
    # may open a cell right of the previous border, leaving the stretch between to no cell
    for s in o["systems"]:
        for st in s["staves"]:
            w = f"{name} staff {st['id']}"
            crossing = [b for b in s["barlines"] if idx.crossing_x(b["id"], st["id"]) is not None]
            first = crossing[0]["id"] if crossing and crossing[0]["kind"] == "start" else None
            cells = [idx.cells[c] for c in idx.staff_cells.get(st["id"], [])]
            got_r = [c["right"] for c in cells]
            if got_r and got_r[-1] is None:
                got_r = got_r[:-1]
            lefts = [first] + [c["right"] for c in cells[:-1]]
            opened = {
                c["left"]
                for c, want in zip(cells, lefts, strict=False)
                if c["left"] != want
                and idx.barlines.get(c["left"], {}).get("kind") == "repeat_start"
            }
            lefts = [
                c["left"] if c["left"] in opened else want
                for c, want in zip(cells, lefts, strict=False)
            ]
            for a, b in itertools.pairwise(cells):
                if (
                    b["left"] in opened
                    and idx.cell_x_range(b["id"])[0] < idx.cell_x_range(a["id"])[1]
                ):
                    p.append(f"{w}: repeat start {b['left']} lies left of the border before it")
            rights = [b["id"] for b in crossing if b["kind"] != "start" and b["id"] not in opened]
            if not cells:
                p.append(f"{w}: has no cells")
            elif got_r != rights or [c["left"] for c in cells] != lefts:
                borders = [(c["left"], c["right"]) for c in cells]
                p.append(
                    f"{w}: cells do not tile the staff: cell borders {borders}, "
                    f"barlines crossing it {[b['id'] for b in crossing]}"
                )
            for a, b in itertools.pairwise(cells):
                ia, ib = a["bar"]["index"], b["bar"]["index"]
                if ia is not None and ib is not None and ib != ia + a["bar"]["count"]:
                    p.append(
                        f"{w}: bar index {ib} of cell {b['id']} does not follow {ia} "
                        f"(count {a['bar']['count']}) of cell {a['id']}"
                    )
    # a shared border is one musical boundary: cells ending at one barline end after the same
    # bar (index + count), cells starting at one barline start with the same bar (index)
    for side, end in (("right", True), ("left", False)):
        border: dict = {}
        for c in o["cells"]:
            if c[side] is not None and c["bar"]["index"] is not None:
                b = c["bar"]
                at = b["index"] + b["count"] if end else b["index"]
                border.setdefault(c[side], []).append((at, c))
        for b, rows in border.items():
            if len({at for at, _ in rows}) > 1:
                p.append(
                    f"{name}: cells at barline {b} disagree on the bar boundary there: "
                    f"{[(c['id'], c['bar']) for _, c in rows]}"
                )
    ends = [_system_span(s, idx) for s in o["systems"]]
    for (_, e0), (s1, _) in itertools.pairwise(ends):
        if e0 is not None and s1 is not None and s1 != e0:
            p.append(
                f"{name}: a system starts at bar index {s1}, but the system before ends at {e0}"
            )


def _system_span(s: dict, idx: geo.LayoutIndex):
    """(first bar index, the index after it ends) of a system's cells, or (None, None). A last
    cell without a right barline is a bar that continues on the next system."""
    cells = [idx.cells[c] for st in s["staves"] for c in idx.staff_cells.get(st["id"], [])]
    known = [c for c in cells if c["bar"]["index"] is not None]
    if not known:
        return None, None
    start = min(c["bar"]["index"] for c in known)
    open_end = [c["bar"]["index"] for c in known if c["right"] is None]
    end = min(open_end) if open_end else max(c["bar"]["index"] + c["bar"]["count"] for c in known)
    return start, end


def _check_text_owner(role: str, t: dict, idx: geo.LayoutIndex, w: str, p: list) -> None:
    own = t["owner"]
    level = (
        "page"
        if own is None
        else "system"
        if own in idx.systems
        else "staff"
        if own in idx.staves
        else "cell"
        if own in idx.cells
        else None
    )
    if level is None:
        p.append(f"{w}: owner {own!r} is not a system, staff or cell of this layout")
        return
    allowed = {
        "title": ("page",),
        "composer": ("page",),
        "instrument_name": ("staff",),
        "bar_number": ("system",),
    }.get(role, ("cell", "staff") if role in CELL_ROLES else None)
    if allowed is not None and level not in allowed:
        p.append(f"{w}: a {role} block owned by a {level}; expected {' or '.join(allowed)}")
    x = (t["box"][0] + t["box"][2]) / 2
    if level == "cell" and idx.cell_at(idx.cells[own]["staff"], x) != own:
        p.append(f"{w}: box centre x {x:.2f} is not inside its cell {own}")
    if level == "staff" and role in CELL_ROLES and idx.cell_at(own, x) is not None:
        p.append(f"{w}: owned by staff {own} but its centre lies in cell {idx.cell_at(own, x)}")


def _check_symbols(o: dict, name: str, p: list) -> None:
    _unique([m["id"] for m in o["marks"]], name, p)
    keys = [geo.mark_order_key(m) for m in o["marks"]]
    if keys != sorted(keys):
        bad = next(i for i in range(1, len(keys)) if keys[i] < keys[i - 1])
        p.append(
            f"{name}: marks not in canonical order (by box, then class), first at marks[{bad}]"
        )
    for m in o["marks"]:
        w = f"{name} mark {m['id']}"
        fam, g = family(m["cls"]), m["geometry"]
        want = "segments" if fam in STROKE_FAMILIES else "curve" if fam in CURVE_FAMILIES else None
        if (g["kind"] if g else None) != want:
            p.append(
                f"{w}: a {m['cls']} mark has geometry {g['kind'] if g else None}; "
                f"its family needs {want}"
            )
            continue
        if g is not None and g["kind"] == "segments":
            lo, hi = STROKE_FAMILIES[fam]
            if not lo <= len(g["segments"]) <= hi:
                p.append(f"{w}: {len(g['segments'])} segments; a {fam} has {lo} to {hi}")
            if any(tuple(a) > tuple(b) for a, b in g["segments"]):
                p.append(f"{w}: a segment does not start at its left (or top) end")
            if g["offset"] == [0, 0]:
                p.append(f"{w}: offset is zero")
        if g is not None and g["kind"] == "curve" and tuple(g["points"][0]) > tuple(g["points"][3]):
            p.append(f"{w}: the curve does not start at its left end")
        if g is not None:
            derived = geo.derived_box(g)
            if any(abs(a - b) > TOL for a, b in zip(m["box"], derived, strict=True)):
                p.append(
                    f"{w}: box {m['box']} is not the box of its geometry "
                    f"{[round(v, 2) for v in derived]}"
                )
        elif m["open"]:
            p.append(f"{w}: open sides {m['open']} on a mark without geometry")
        if len(set(m["open"])) != len(m["open"]):
            p.append(f"{w}: open lists a side twice")
        if m["staff"] is None and m["cell"] is not None:
            p.append(f"{w}: has cell {m['cell']} but no staff")
        if m["position"] is not None and m["staff"] is None:
            p.append(f"{w}: a position needs a staff")
        elif (m["position"] is not None) != (
            fam in POSITION_FAMILIES and m["staff"] is not None
        ) and not (m["position"] is None and fam in OPTIONAL_POSITION_FAMILIES):
            p.append(
                f"{w}: position {m['position']} on a {m['cls']} mark; marks of the families "
                f"{', '.join(POSITION_FAMILIES)} on a staff carry one, others none"
            )


def _check_events(o: dict, name: str, p: list) -> None:
    ids = [e["id"] for c in o["cells"] for e in c["events"]]
    ids += [n["id"] for c in o["cells"] for e in c["events"] for n in e["notes"]]
    _unique(ids, name, p)
    _unique([c["cell"] for c in o["cells"]], f"{name} cells", p)
    notes = set(ids[len([e for c in o["cells"] for e in c["events"]]) :])
    for c in o["cells"]:
        where = f"{name} cell {c['cell']}"
        _check_event_list(c["events"], where, o["kind"], p)
        for e in c["events"]:
            for n in e["notes"]:
                pitch = [n["step"], n["alter"], n["octave"]]
                if None in pitch and pitch != [None, None, None]:
                    p.append(f"{where} note {n['id']}: step, alter and octave all set or all null")
                elif None in pitch and (o["kind"] == "ground-truth" or n.get("position") is None):
                    p.append(
                        f"{where} note {n['id']}: no pitch; only a prediction may leave it to the "
                        "score stage, and then the note has a staff position"
                    )
        for sp in c.get("spans", []):
            bad = [x for x in (sp["start"], sp["end"]) if x is not None and x not in notes]
            if bad:
                p.append(f"{where} span of mark {sp['mark']}: {bad} are not notes of this file")


def _check_event_list(events: list, where: str, kind: str, p: list) -> None:
    keys = []
    for e in events:
        w = f"{where} event {e['id']}"
        if (e["kind"] == "rest") != (not e["notes"]):
            p.append(f"{w}: a {e['kind']} with {len(e['notes'])} notes")
        if parse_fraction(e["duration"]) == 0:
            p.append(f"{w}: duration is 0")
        if kind == "prediction" and not e["visible"]:
            p.append(f"{w}: a predicted event is always visible")
        notes = [_note_key(n) for n in e["notes"]]
        if notes != sorted(notes):  # a unison (two strings, one pitch) lists the pitch twice
            p.append(f"{w}: notes not listed low to high")
        keys.append((parse_fraction(e["onset"]), e["voice"], not e["grace"]))
    if keys != sorted(keys):
        p.append(f"{where}: events not ordered by onset, voice, grace first")


def _check_score(o: dict, name: str, p: list) -> None:
    parts = [x["id"] for x in o["parts"]]
    _unique(parts, f"{name} parts", p)
    if [b["index"] for b in o["bars"]] != list(range(len(o["bars"]))):
        p.append(f"{name}: bars[i].index must be i")
    ids = [e["id"] for m in o["measures"] for e in m["events"]]
    ids += [n["id"] for m in o["measures"] for e in m["events"] for n in e["notes"]]
    _unique(ids, name, p)
    seen = []
    for m in o["measures"]:
        w = f"{name} measure (part {m['part']}, bar {m['bar']})"
        if m["part"] not in parts or m["bar"] >= len(o["bars"]):
            p.append(f"{w}: part or bar does not exist")
            continue
        seen.append((m["bar"], parts.index(m["part"])))
        onsets = [parse_fraction(c["onset"]) for c in m["changes"]]
        if onsets != sorted(onsets):
            p.append(f"{w}: changes not ordered by onset")
        _check_event_list(m["events"], w, o["kind"], p)
    if seen != sorted(set(seen)):
        p.append(f"{name}: measures not ordered by bar, then part, each once")
    _check_score_links(o, name, set(parts), p)
    if o["kind"] != "ground-truth" or p:
        return
    if len(set(seen)) != len(parts) * len(o["bars"]):
        p.append(f"{name}: a ground-truth score needs a measure for every part and bar")
        return
    for m in o["measures"]:
        if m["bar"] == 0:
            stated = {c["kind"] for c in m["changes"] if c["onset"] == "0"}
            if stated != {"clef", "key", "time"}:
                p.append(
                    f"{name} part {m['part']}: the first bar states {sorted(stated)} at "
                    f"onset 0; a complete score states clef, key and time"
                )


def _check_score_links(o: dict, name: str, parts: set, p: list) -> None:
    """The fields added in M2: tie targets in the same part and later, spans over notes of
    their own part, endings within the bars; and no measure without events."""
    where = {}  # note id -> (part, bar, onset)
    for m in o["measures"]:
        if not m["events"]:
            p.append(f"{name} measure (part {m['part']}, bar {m['bar']}): no events")
        for e in m["events"]:
            for n in e["notes"]:
                where[n["id"]] = (m["part"], m["bar"], parse_fraction(e["onset"]))
    for m in o["measures"]:
        for e in m["events"]:
            for n in e["notes"]:
                if "tie_to" not in n:
                    continue
                target = n["tie_to"]
                ok = (target is not None) == n["tie"] and (
                    target in (None, "unresolved")
                    or (
                        target in where
                        and where[target][0] == m["part"]
                        and where[target][1:] > where[n["id"]][1:]
                    )
                )
                if not ok:
                    p.append(f"{name} note {n['id']}: tie_to {target!r} with tie {n['tie']}")
    n_bars = len(o["bars"])
    for s in o.get("spans", []):
        ends = [s["start"]] + ([s["end"]] if s["end"] is not None else [])
        if s["part"] not in parts or any(
            x["bar"] >= n_bars
            or (x["note"] is not None and where.get(x["note"], (None,))[0] != s["part"])
            for x in ends
        ):
            p.append(f"{name} span {s['id']}: unknown part, bar or note, or a note of another part")
    for k, e in enumerate(o.get("endings", [])):
        if not e["first"] <= e["last"] < n_bars:
            p.append(f"{name} endings[{k}]: bars {e['first']} to {e['last']} out of order or range")


def _check_cuts(o: dict, name: str, p: list) -> None:
    _unique([c["id"] for c in o["cuts"]], name, p)
    for c in o["cuts"]:
        w = f"{name} cut {c['id']}"
        want = {"cell": 1, "cell_margin": 1, "window": 2}.get(c["kind"])
        if want is not None and len(c["cells"]) != want:
            p.append(f"{w}: a {c['kind']} cut answers for {want} cell(s), not {len(c['cells'])}")
        try:
            geo.invert(c["to_page"])
        except ZeroDivisionError:
            p.append(f"{w}: to_page is not invertible")
        img = c["image"]
        if img is not None and (img.startswith("/") or "\\" in img or ".." in img.split("/")):
            p.append(
                f"{w}: image {img!r} is not a relative '/'-separated path inside the page folder"
            )


SINGLE = {
    PAGE: _check_page,
    SYMBOLS: _check_symbols,
    EVENTS: _check_events,
    SCORE: _check_score,
    CELLS: _check_cuts,
    TEXT: lambda o, name, p: _unique([b["block"] for b in o["blocks"]], f"{name} blocks", p),
    TRUTH: lambda o, name, p: None,
}


def _check_obj(obj, name: str, expected: str | None = None, size=None) -> list[str]:
    """Structure, then the rules of one file on its own (`size`: the page, when known)."""
    problems = _structure(obj, name, expected)
    if problems:
        return problems
    fmt = obj["format"]
    if fmt == LAYOUT:
        _check_layout(obj, name, problems, size)
    else:
        SINGLE[fmt](obj, name, problems)
    if fmt != PAGE:
        _check_agents(fmt, obj, name, problems)
    return problems


def _validate_file(path) -> list[str]:
    path = Path(path)
    problems: list[str] = []
    obj = _read(path, problems)
    return problems if obj is _UNREAD else _check_obj(obj, path.name)


# ---- page folders ---------------------------------------------------------------------------
def _validate_page_set(folder) -> list[str]:
    folder = Path(folder)
    if not (folder / FILE_NAMES[PAGE]).exists():
        return [f"{folder.name}: no {FILE_NAMES[PAGE]}"]
    p: list[str] = []
    page = _read(folder / FILE_NAMES[PAGE], p)
    if page is _UNREAD:
        return p
    p += _check_obj(page, FILE_NAMES[PAGE], PAGE)
    if p:
        return p
    size = (page["width"], page["height"])
    info = png_info(folder / IMAGE_NAME)
    if isinstance(info, str):
        p.append(f"{IMAGE_NAME}: {info}")
    else:
        w, h, depth, colour = info
        modes = ((8, 0),) if page["source"] == "render" else ((8, 0), (8, 2))
        if (w, h) != size:
            p.append(f"{IMAGE_NAME}: image is {w}x{h}, page.json says {size[0]}x{size[1]}")
        if (depth, colour) not in modes:
            p.append(
                f"{IMAGE_NAME}: bit depth {depth}, colour type {colour}; a {page['source']} "
                f"page is 8-bit grey{' or RGB' if page['source'] == 'scan' else ''}"
            )

    files: dict = {}
    for fmt in PAGE_STAGE_FILES:
        fname = FILE_NAMES[fmt]
        if not (folder / fname).exists():
            continue
        missing = [FILE_NAMES[n] for n in NEEDS[fmt] if not (folder / FILE_NAMES[n]).exists()]
        if missing:
            p.append(f"{fname}: needs {', '.join(missing)} in the same folder")
        obj = _read(folder / fname, p)
        if obj is _UNREAD:
            continue
        found = _check_obj(obj, fname, fmt, size)
        if not found and obj["page"] != page["id"]:
            found.append(f"{fname}: page {obj['page']!r} is not this page's id {page['id']!r}")
        p += found
        files[fmt] = obj
    if p or LAYOUT not in files:
        return p  # the checks across files need every present file to be well formed
    if TRUTH in files and any(f["kind"] == "prediction" for f in files.values() if "kind" in f):
        preds = [FILE_NAMES[k] for k, f in files.items() if f.get("kind") == "prediction"]
        return [
            f"{folder.name}: holds truth.json next to predictions {preds}; a run folder "
            f"never holds truth.json"
        ]

    layout = files[LAYOUT]
    idx = geo.LayoutIndex(layout)
    ids = list(_layout_ids(layout))
    if SYMBOLS in files:
        ids += [m["id"] for m in files[SYMBOLS]["marks"]]
        _cross_symbols(files[SYMBOLS], layout, idx, size, p)
    if EVENTS in files:
        ev = files[EVENTS]
        ids += [e["id"] for c in ev["cells"] for e in c["events"]]
        ids += [n["id"] for c in ev["cells"] for e in c["events"] for n in e["notes"]]
        _cross_events(ev, layout, idx, p)
        if SYMBOLS in files:
            _event_marks(ev, files[SYMBOLS], p)
    if CELLS in files:
        ids += [c["id"] for c in files[CELLS]["cuts"]]
        _cross_cuts(files[CELLS], layout, idx, folder, p)
    if TEXT in files:
        _cross_text(files[TEXT], layout, idx, p)
    twice = sorted(i for i, k in Counter(ids).items() if k > 1)
    if twice:
        p.append(f"{folder.name}: ids used twice in the page folder: {twice[:10]}")
    if TRUTH in files and not p:
        _cross_truth(files[TRUTH], files, idx, page, p)
    return p


def _layout_ids(layout):
    for s in layout["systems"]:
        yield s["id"]
        for k in ("staves", "barlines", "groups"):
            for x in s[k]:
                yield x["id"]
    for c in layout["cells"]:
        yield c["id"]
    for t in layout["text_blocks"]:
        yield t["id"]


def _same_kind(a: dict, b: dict, an: str, bn: str, p: list) -> None:
    if a["kind"] != b["kind"]:
        p.append(f"{an}: kind {a['kind']!r} differs from {bn} kind {b['kind']!r}")


def _cross_symbols(sym: dict, layout: dict, idx: geo.LayoutIndex, size, p: list) -> None:
    name = FILE_NAMES[SYMBOLS]
    gt = sym["kind"] == "ground-truth"
    if gt:
        _same_kind(sym, layout, name, FILE_NAMES[LAYOUT], p)
    for m in sym["marks"]:
        w = f"{name} mark {m['id']}"
        if not _inside(m["box"], size):
            p.append(f"{w}: box {m['box']} outside the {size[0]}x{size[1]} page")
        st, cell = m["staff"], m["cell"]
        if st is not None and st not in idx.staves:
            p.append(f"{w}: staff {st!r} is not a staff of the layout")
            continue
        if cell is not None and cell not in idx.cells:
            p.append(f"{w}: cell {cell!r} is not a cell of the layout")
            continue
        if cell is not None and idx.cells[cell]["staff"] != st:
            p.append(
                f"{w}: cell {cell} belongs to staff {idx.cells[cell]['staff']}, not to the "
                f"mark's staff {st}"
            )
            continue
        if st is not None:
            x = geo.anchor(m)[0]
            want = idx.cell_at(st, x)
            if want != cell:
                p.append(
                    f"{w}: anchor x {x:.2f} lies in cell {want} of staff {st}, "
                    f"but the mark names cell {cell}"
                )
        if gt and m["position"] is not None and family(m["cls"]) in MEASURED_FAMILIES:
            got = geo.measured_position(idx.staves[st], m["box"])
            if got != m["position"]:
                p.append(
                    f"{w}: position {m['position']}, but the staff lines of {st} give "
                    f"{got} at the mark's centre"
                )


def _event_marks(ev: dict, symbols: dict, p: list) -> None:
    """Every mark an event, note, sign or span names is a mark of symbols.json."""
    marks = {m["id"] for m in symbols["marks"]}
    name = FILE_NAMES[EVENTS]
    for c in ev["cells"]:
        named = [x for e in c["events"] for x in e.get("marks", [])]
        named += [n["head"] for e in c["events"] for n in e["notes"] if n.get("head")]
        named += [x for sg in c.get("signs", []) for x in sg["marks"]]
        named += [sp["mark"] for sp in c.get("spans", [])]
        bad = sorted({x for x in named if x not in marks})
        if bad:
            p.append(f"{name} cell {c['cell']}: marks {bad[:5]} are not marks of symbols.json")


def _cross_events(ev: dict, layout: dict, idx: geo.LayoutIndex, p: list) -> None:
    name = FILE_NAMES[EVENTS]
    order = [c["id"] for c in layout["cells"]]
    cells = [c["cell"] for c in ev["cells"]]
    unknown = [c for c in cells if c not in idx.cells]
    if unknown:
        p.append(f"{name}: cells {unknown[:5]} are not cells of the layout")
        return
    if [order.index(c) for c in cells] != sorted(order.index(c) for c in cells):
        p.append(f"{name}: cells not in the layout's cell order")
    if ev["kind"] == "ground-truth":
        if set(cells) != set(order):
            p.append(
                f"{name}: a ground-truth events file lists every cell; missing "
                f"{sorted(set(order) - set(cells))[:5]}"
            )
        empty = [c["cell"] for c in ev["cells"] if not c["events"]]
        if empty:
            p.append(
                f"{name}: ground-truth cells {empty[:5]} have no events; every bar of a "
                f"staff holds at least a rest"
            )


def _cross_text(text: dict, layout: dict, idx: geo.LayoutIndex, p: list) -> None:
    name = FILE_NAMES[TEXT]
    for b in text["blocks"]:
        if b["block"] not in idx.text_blocks:
            p.append(f"{name}: block {b['block']!r} is not a text block of the layout")
            continue
        t = idx.text_blocks[b["block"]]
        if text["kind"] == "ground-truth" and b["role"] != t["role"]:
            p.append(
                f"{name}: block {b['block']} has role {b['role']!r}, the layout says {t['role']!r}"
            )
        _check_text_owner(b["role"], t, idx, f"{name} block {b['block']} (its role)", p)
    if text["kind"] == "ground-truth":
        missing = sorted(set(idx.text_blocks) - {b["block"] for b in text["blocks"]})
        if missing:
            p.append(f"{name}: no string for text blocks {missing[:5]}")


def _cross_cuts(cuts: dict, layout: dict, idx: geo.LayoutIndex, folder: Path, p: list) -> None:
    name = FILE_NAMES[CELLS]
    _same_kind(cuts, layout, name, FILE_NAMES[LAYOUT], p)
    for c in cuts["cuts"]:
        w = f"{name} cut {c['id']}"
        if c["staff"] not in idx.staves:
            p.append(f"{w}: staff {c['staff']!r} is not a staff of the layout")
            continue
        row = idx.staff_cells.get(c["staff"], [])
        if any(x not in row for x in c["cells"]):
            p.append(f"{w}: cells {c['cells']} are not all cells of staff {c['staff']}")
            continue
        pos = [row.index(x) for x in c["cells"]]
        if pos != list(range(pos[0], pos[0] + len(pos))):
            p.append(f"{w}: cells {c['cells']} are not neighbours, left to right")
        if c["kind"] == "strip" and c["cells"] != row:
            p.append(f"{w}: a strip answers for every cell of its staff")
        to_cut = geo.invert(c["to_page"])
        for cid in c["cells"]:
            for pt in idx.cell_region(cid):
                u, v = geo.apply(to_cut, pt)
                if not (-0.5 <= u <= c["width"] + 0.5 and -0.5 <= v <= c["height"] + 0.5):
                    p.append(
                        f"{w}: cell {cid} reaches ({u:.1f}, {v:.1f}), outside the "
                        f"{c['width']}x{c['height']} cut"
                    )
                    break
        if c["kind"] != "cell_margin":  # tight cuts end at their borders, to one cut pixel
            staff = idx.staves[c["staff"]]
            if c["kind"] == "strip":
                x0, x1 = geo.staff_x_range(staff)
            else:
                x0, x1 = idx.cell_x_range(c["cells"][0])[0], idx.cell_x_range(c["cells"][-1])[1]
            u0 = geo.apply(to_cut, (x0, geo.line_y(staff["lines"][2], x0)))[0]
            u1 = geo.apply(to_cut, (x1, geo.line_y(staff["lines"][2], x1)))[0]
            if abs(u0) > 1 or abs(u1 - c["width"]) > 1:
                p.append(
                    f"{w}: a {c['kind']} cut runs from its first border to its last; its "
                    f"borders map to u = {u0:.1f} and {u1:.1f} of width {c['width']}"
                )
        if c["image"] is not None:
            got = png_info(folder / c["image"])
            if isinstance(got, str) or got[:2] != (c["width"], c["height"]):
                p.append(
                    f"{w}: image {c['image']} is missing, not a PNG, or not "
                    f"{c['width']}x{c['height']}"
                )


# what a truth row of each family links to: (event-list rule, needs source, level, fragment)
def _truth_rule(fam: str):
    return {
        "notehead": ("one note", True),
        "stem": ("one event", False),
        "flag": ("one event", False),
        "rest": ("one event", True),
        "artic": ("one event", False),
        "accidental": ("at most one note", False),
        "dot": ("at most one", False),
        "beam": ("one or more events", True),
        "curve": ("at most two notes", True),
        "hairpin": ("none", True),
    }.get(fam, ("none", False))


def _cross_truth(truth: dict, files: dict, idx: geo.LayoutIndex, page: dict, p: list) -> None:
    name = FILE_NAMES[TRUTH]
    marks = {m["id"]: m for m in files[SYMBOLS]["marks"]}
    if files[SYMBOLS]["kind"] != "ground-truth":
        p.append(f"{name}: belongs with a ground-truth symbols.json")
    if set(truth["marks"]) != set(marks):
        p.append(
            f"{name}: marks rows {sorted(set(truth['marks']) ^ set(marks))[:5]} do not "
            f"match the marks of symbols.json one to one"
        )
        return
    ev = files[EVENTS]
    event_cell = {e["id"]: c["cell"] for c in ev["cells"] for e in c["events"]}
    note_cell = {n["id"]: c["cell"] for c in ev["cells"] for e in c["events"] for n in e["notes"]}
    onset = {e["id"]: parse_fraction(e["onset"]) for c in ev["cells"] for e in c["events"]}
    grace = {e["id"]: e["grace"] for c in ev["cells"] for e in c["events"]}
    sources = set(truth["sources"].values()) | {r["source"] for r in truth["marks"].values()}
    leaked = sorted(set(marks) & sources)
    if leaked:
        p.append(f"{name}: mark ids {leaked[:5]} equal score source ids; mark ids must be fresh")
    frags: dict = {}
    for mid, row in truth["marks"].items():
        w = f"{name} marks[{mid}]"
        m, fam = marks[mid], family(marks[mid]["cls"])
        rule, needs_source = _truth_rule(fam)
        evs = row["events"]
        bad = [e for e in evs if e not in event_cell and e not in note_cell]
        if bad:
            p.append(f"{w}: events {bad} are not events or notes of events.json")
            continue
        notes, events = [e for e in evs if e in note_cell], [e for e in evs if e in event_cell]
        ok = {
            "one note": len(evs) == 1 and notes,
            "one event": len(evs) == 1 and events,
            "at most one note": len(evs) <= 1 and len(notes) == len(evs),
            "at most one": len(evs) <= 1,
            "one or more events": len(evs) >= 1 and len(events) == len(evs),
            "at most two notes": len(evs) <= 2 and len(notes) == len(evs),
            "none": not evs,
        }[rule]
        if not ok:
            p.append(f"{w}: a {m['cls']} links to {evs}; its family links to {rule}")
        if needs_source and row["source"] is None:
            p.append(f"{w}: a {m['cls']} needs its score source")
        if (row["level"] is not None) != (fam == "beam"):
            p.append(
                f"{w}: level {row['level']} on a {m['cls']}; beam strokes have one, others none"
            )
        spans = fam in ("curve", "hairpin")
        if (row["fragment"] is not None) != spans:
            p.append(
                f"{w}: fragment {row['fragment']} on a {m['cls']}; curves and hairpins "
                f"have one, others none"
            )
        if spans and row["fragment"] is not None and row["source"] is not None:
            frags.setdefault(row["source"], []).append(row["fragment"])
        if row["position_from_pitch"] is not None and m["position"] is None:
            p.append(f"{w}: position_from_pitch set on a mark without a position")
        cells = {note_cell.get(e) or event_cell.get(e) for e in evs}
        if (
            fam != "beam"
            and fam != "curve"
            and m["cell"] is not None
            and evs
            and cells != {m["cell"]}
        ):
            p.append(
                f"{w}: linked to events of cells {sorted(cells)}, "
                f"but the mark is in cell {m['cell']}"
            )
        if fam == "beam" and len(events) == len(evs) and len({event_cell[e] for e in evs}) == 1:
            # left to right: onsets never fall, and only grace events share an onset with the
            # event after them (grace notes take the onset of the note they precede)
            keys = [onset[e] for e in evs]
            if len(set(evs)) != len(evs) or any(
                b < a or (b == a and not grace[e])
                for a, b, e in zip(keys, keys[1:], evs, strict=False)
            ):
                p.append(f"{w}: beam events not listed left to right, each once")
    for src, ks in frags.items():
        if sorted(ks) != list(range(min(ks), min(ks) + len(ks))):
            p.append(
                f"{name}: fragments of {src} on this page are {sorted(ks)}, not one run of indices"
            )
    known = set(event_cell) | set(note_cell)
    if set(truth["sources"]) != known:
        p.append(
            f"{name}: sources must name the score element of every event and note of "
            f"events.json; mismatch {sorted(set(truth['sources']) ^ known)[:5]}"
        )
    if set(truth["cells"]) != set(idx.cells):
        p.append(
            f"{name}: cells rows {sorted(set(truth['cells']) ^ set(idx.cells))[:5]} do not "
            f"match the layout's cells one to one"
        )
        return
    by_cell = {c["cell"]: c["events"] for c in ev["cells"]}
    font = page["render"]["music_font"] if page["render"] else None
    for cid, row in truth["cells"].items():
        own = [m for m in marks.values() if m["cell"] == cid]
        heads = [m["position"] for m in own if family(m["cls"]) == "notehead"]
        evs = by_cell.get(cid, [])
        want = {
            "classes": dict(Counter(m["cls"] for m in own)),
            "noteheads": len(heads),
            "position_min": min(heads, default=None),
            "position_max": max(heads, default=None),
            "ledger_lines_max": max([max(0, (abs(x) - 4) // 2) for x in heads], default=0),
            "chord": any(len(e["notes"]) > 1 for e in evs),
            "second_voice": any(e["voice"] > 1 for e in evs),
            "font": font,
        }
        wrong = [k for k, v in want.items() if row[k] != v]
        if wrong:
            p.append(f"{name} cells[{cid}]: {wrong} do not match the marks, events and page")
    for h in truth["hidden"]:
        if h["cell"] is not None and h["cell"] not in idx.cells:
            p.append(f"{name}: hidden element {h['source']} names unknown cell {h['cell']!r}")


# ---- score folders --------------------------------------------------------------------------
def _validate_score_set(folder) -> list[str]:
    folder = Path(folder)
    p: list[str] = []
    score = _read(folder / FILE_NAMES[SCORE], p)
    if score is _UNREAD:
        return p
    found = _check_obj(score, FILE_NAMES[SCORE], SCORE)
    if found:
        return p + found
    pages_dir = folder / "pages"
    pages = sorted(d for d in pages_dir.iterdir() if d.is_dir()) if pages_dir.is_dir() else []
    if not pages:
        p.append(f"{folder.name}: no page folders under pages/")
    parts = {x["id"] for x in score["parts"]}
    measures = {(m["part"], m["bar"]): m for m in score["measures"]}
    page_ids, spans = [], []
    for d in pages:
        sub = _validate_page_set(d)
        p += [f"pages/{d.name}/{x}" for x in sub]
        if sub:
            continue
        page = load(d / FILE_NAMES[PAGE])
        where = f"pages/{d.name}"
        page_ids.append(page["id"])
        if not PAGE_FOLDER_RE.fullmatch(d.name) or (
            page["page_number"] is not None and int(d.name) != page["page_number"]
        ):
            p.append(f"{where}: a page folder is named by its page number, four digits")
        if page["score"] is not None and page["score"]["id"] != score["score"]:
            p.append(
                f"{where}/page.json: score id {page['score']['id']!r} is not {score['score']!r}"
            )
        if not (d / FILE_NAMES[LAYOUT]).exists():
            continue
        layout = load(d / FILE_NAMES[LAYOUT])
        idx = geo.LayoutIndex(layout)
        for st in idx.staves.values():
            if st["part"] is not None and st["part"] not in parts:
                p.append(
                    f"{where}/layout.json staff {st['id']}: part {st['part']!r} is not a "
                    f"part of score.json"
                )
        for c in layout["cells"]:
            bar = c["bar"]
            if bar["index"] is None:
                continue
            if bar["index"] + bar["count"] > len(score["bars"]):
                p.append(
                    f"{where}/layout.json cell {c['id']}: bar index {bar['index']} is beyond "
                    f"the score's {len(score['bars'])} bars"
                )
            elif score["bars"][bar["index"]]["number"] != bar["number"]:
                p.append(
                    f"{where}/layout.json cell {c['id']}: bar number {bar['number']!r} "
                    f"differs from score.json's {score['bars'][bar['index']]['number']!r}"
                )
        systems = layout["systems"]
        if systems:
            spans.append(
                (
                    page["page_number"],
                    _system_span(systems[0], idx)[0],
                    _system_span(systems[-1], idx)[1],
                )
            )
        events = d / FILE_NAMES[EVENTS]
        if score["kind"] == "ground-truth" and events.exists():
            ev = load(events)
            if ev["kind"] == "ground-truth":
                _page_against_score(ev, idx, measures, where, p)
    for (n0, _, e0), (n1, s1, _) in itertools.pairwise(spans):
        if None not in (n0, n1, e0, s1) and n1 == n0 + 1 and s1 != e0:
            p.append(f"pages: page {n1} starts at bar index {s1}, but page {n0} ends at {e0}")
    _unique(page_ids, f"{folder.name} page ids", p)
    return p


def _strip_ids(events: list) -> list:
    return [
        {
            **{k: v for k, v in e.items() if k not in ("id", "notes")},
            "notes": [{k: v for k, v in n.items() if k != "id"} for n in e["notes"]],
        }
        for e in events
    ]


def _page_against_score(ev: dict, idx: geo.LayoutIndex, measures: dict, where: str, p: list):
    """A ground-truth page's events equal the score's events of the same part and bar."""
    for c in ev["cells"]:
        cell = idx.cells[c["cell"]]
        part, bar = idx.staves[cell["staff"]]["part"], cell["bar"]
        if bar["count"] != 1 or (part, bar["index"]) not in measures:
            continue
        if _strip_ids(c["events"]) != _strip_ids(measures[(part, bar["index"])]["events"]):
            p.append(
                f"{where}/events.json cell {c['cell']}: events differ from score.json "
                f"part {part} bar {bar['index']}"
            )


def _never_raise(check, arg) -> list[str]:
    try:
        return check(arg)
    except Exception as e:  # a validator reports, it does not crash on bad input
        return [f"{arg}: the validator failed ({type(e).__name__}: {e}); this is a validator bug"]


def validate_file(path) -> list[str]:
    """Check one stage file on its own: format, version, fields, and the rules that need no
    other file. Returns the problems found."""
    return _never_raise(_validate_file, path)


def validate_page_set(folder) -> list[str]:
    """Check a page folder: page.json and page.png, and each stage file present, on its own
    and against the others (docs/formats.md, "Checks"). Returns the problems found."""
    return _never_raise(_validate_page_set, folder)


def validate_score_set(folder) -> list[str]:
    """Check a score folder: score.json, every page folder under pages/, and their
    agreement (parts, bars, events, score id). Returns the problems found."""
    return _never_raise(_validate_score_set, folder)
