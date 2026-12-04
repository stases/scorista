"""Load, write and validate stage files (docs/formats.md, format version 1).

`validate_file(path)` checks one file on its own; `validate_page_set(folder)` checks the
files of one page folder, each on its own and against each other; `validate_score_set(folder)`
checks a score folder (score.json and every page folder under pages/). All three return a
list of problems, empty when everything is valid, and never raise on bad input.
"""

from __future__ import annotations

import itertools
import json
import random
import struct
from collections import Counter
from pathlib import Path

from . import geometry as geo
from ._check import parse_fraction, show
from .schema import (
    CELLS,
    EVENTS,
    FILE_NAMES,
    IMAGE_NAME,
    LAYOUT,
    PAGE,
    SCHEMAS,
    SCORE,
    SYMBOLS,
    TEXT,
    TRUTH,
    VERSION,
)

TOL = 0.011  # px; stored numbers are rounded to 0.01 px by writers
PAGE_STAGE_FILES = (LAYOUT, CELLS, SYMBOLS, TEXT, TRUTH, EVENTS)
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


# ---- reading and writing ------------------------------------------------------------------
def load(path) -> dict:
    """Parse a stage file (UTF-8 JSON). Raises OSError or ValueError on unreadable input."""
    return json.loads(Path(path).read_bytes().decode("utf-8"))


def dumps(obj) -> str:
    """The canonical text of a stage file: UTF-8 JSON, one-space indent, final newline."""
    return json.dumps(obj, ensure_ascii=False, indent=1) + "\n"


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
    new_ids = {}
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
    return out, {
        **truth,
        "marks": {m["id"]: rows[m["id"]] for m in out["marks"] if m["id"] in rows},
    }


# ---- helpers --------------------------------------------------------------------------------
def _read(path: Path, problems: list):
    try:
        return load(path)
    except (OSError, ValueError, RecursionError) as e:
        problems.append(f"{path.name}: cannot read: {type(e).__name__}: {e}")
        return None


def _structure(obj, name: str, expected: str | None = None) -> list[str]:
    """Format, version and field table of one parsed file."""
    if not isinstance(obj, dict):
        return [f"{name}: expected a JSON object, got {show(obj)}"]
    fmt = obj.get("format")
    if fmt not in SCHEMAS:
        return [f"{name}: format {show(fmt)} is not a stage file format"]
    if expected is not None and fmt != expected:
        return [f"{name}: format is {fmt!r}, expected {expected!r} in a file of this name"]
    if obj.get("version") != VERSION:
        return [
            f"{name}: version {show(obj.get('version'))} is not supported (this reader: {VERSION})"
        ]
    problems: list[str] = []
    SCHEMAS[fmt](obj, name, problems)
    return problems


def _png_size(path: Path):
    """(width, height) from a PNG header, or None when the file is not a PNG."""
    try:
        with open(path, "rb") as f:
            head = f.read(24)
    except OSError:
        return None
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", head[16:24])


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
    if gt and obj["producer"]["kind"] not in ("generator", "person"):
        p.append(f"{name}: a ground-truth file produced by a {obj['producer']['kind']}")
    changed = False
    for where, o in _objects_with_agent(fmt, obj):
        if o["by"] != obj["producer"]["kind"]:
            changed = True
        if gt and o["by"] not in ("generator", "person"):
            p.append(f"{name} {where}: by {o['by']!r} in a ground-truth file")
        if o["by"] == "model" and o["score"] is None:
            p.append(f"{name} {where}: made by a model but has no score")
        if o["by"] in ("generator", "person") and o["score"] is not None:
            p.append(f"{name} {where}: score {o['score']} on an object made by a {o['by']}")
    if changed and not obj["edited_by"]:
        p.append(
            f"{name}: objects changed by another agent than the producer, but edited_by is empty"
        )


def _unique(ids, name: str, p: list) -> None:
    twice = sorted(i for i, k in Counter(ids).items() if k > 1)
    if twice:
        p.append(f"{name}: ids not unique: {twice[:10]}")


# ---- single files ---------------------------------------------------------------------------
def _check_page(o: dict, name: str, p: list) -> None:
    if (o["source"] == "render") != (o["render"] is not None):
        p.append(f"{name}: render must be set exactly when source is 'render'")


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

    prev_top = None
    for s in o["systems"]:
        sw = f"{name} system {s['id']}"
        tops = []
        parts = [st["part"] for st in s["staves"] if st["part"] is not None]
        if len(set(parts)) != len(parts):
            p.append(f"{sw}: a part appears on two staves of one system: {sorted(parts)}")
        for st in s["staves"]:
            w = f"{name} staff {st['id']}"
            lines = st["lines"]
            xs = [pt[0] for pt in lines[0]]
            if any([pt[0] for pt in line] != xs for line in lines):
                p.append(f"{w}: the five lines are not sampled at the same x positions")
                continue
            if any(a >= b for a, b in itertools.pairwise(xs)):
                p.append(f"{w}: line samples not strictly increasing in x")
                continue
            for i in range(len(xs)):
                ys = [line[i][1] for line in lines]
                if any(a >= b for a, b in itertools.pairwise(ys)):
                    p.append(f"{w}: lines not ordered top to bottom at x = {xs[i]}")
                    break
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
            tops.append(lines[0][0][1])
        if any(a >= b for a, b in itertools.pairwise(tops)):
            p.append(f"{sw}: staves not ordered top to bottom")
        if tops and prev_top is not None and tops[0] <= prev_top:
            p.append(f"{sw}: systems not ordered top to bottom")
        prev_top = tops[0] if tops else prev_top

        order = [st["id"] for st in s["staves"]]
        for b in s["barlines"]:
            w = f"{name} barline {b['id']}"
            staves = [c["staff"] for c in b["crossings"]]
            if any(x not in order for x in staves):
                p.append(f"{w}: crosses a staff that is not in system {s['id']}")
                continue
            if [order.index(x) for x in staves] != sorted({order.index(x) for x in staves}):
                p.append(f"{w}: crossings not listed once each, top to bottom")
            for c in b["crossings"]:
                x0, x1 = geo.staff_x_range(idx.staves[c["staff"]])
                sp = idx.staves[c["staff"]]["staff_space"]
                if not x0 - sp <= c["x"] <= x1 + sp:
                    p.append(f"{w}: x {c['x']} on staff {c['staff']} is off the staff's lines")
            for y0, y1 in b["ink"]:
                if not y0 < y1 or (size is not None and not (0 <= y0 and y1 <= size[1])):
                    p.append(f"{w}: ink interval [{y0}, {y1}] is empty or off the page")
            if any(a[1] > b2[0] for a, b2 in itertools.pairwise(b["ink"])):
                p.append(f"{w}: ink intervals not sorted and disjoint")
            if (b["kind"] == "invisible") != (not b["ink"]):
                p.append(f"{w}: kind {b['kind']!r} with {len(b['ink'])} ink intervals")
        for a, b in itertools.pairwise(s["barlines"]):
            shared = [
                c["staff"]
                for c in a["crossings"]
                if idx.crossing_x(b["id"], c["staff"]) is not None
            ]
            if shared and idx.crossing_x(a["id"], shared[0]) >= idx.crossing_x(b["id"], shared[0]):
                p.append(f"{name} barlines {a['id']}, {b['id']}: not ordered left to right")
        starts = [b for b in s["barlines"] if b["kind"] == "start"]
        if starts and s["barlines"][0]["kind"] != "start" or len(starts) > 1:
            p.append(f"{sw}: a 'start' barline must be the system's first and only one")
        for g in s["groups"]:
            pos = [order.index(x) for x in g["staves"] if x in order]
            if len(pos) != len(g["staves"]) or pos != list(range(pos[0], pos[0] + len(pos))):
                p.append(
                    f"{name} group {g['id']}: staves are not consecutive staves of system {s['id']}"
                )
            if not _inside(g["box"], size):
                p.append(f"{name} group {g['id']}: box {g['box']} outside the page")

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
        own, role = t["owner"], t["role"]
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
            continue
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

    # the cells of a staff tile it from its first border to its last barline
    for s in o["systems"]:
        for st in s["staves"]:
            w = f"{name} staff {st['id']}"
            crossing = [b for b in s["barlines"] if idx.crossing_x(b["id"], st["id"]) is not None]
            first = crossing[0]["id"] if crossing and crossing[0]["kind"] == "start" else None
            rights = [b["id"] for b in crossing if b["kind"] != "start"]
            cells = [idx.cells[c] for c in idx.staff_cells.get(st["id"], [])]
            got_r = [c["right"] for c in cells]
            if got_r and got_r[-1] is None:
                got_r = got_r[:-1]
            lefts = [first] + [c["right"] for c in cells[:-1]]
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
    columns: dict = {}
    for c in o["cells"]:
        if c["right"] is not None:
            columns.setdefault(c["right"], []).append(c)
    for b, cells in columns.items():
        if any(c["bar"] != cells[0]["bar"] for c in cells):
            p.append(
                f"{name}: cells ending at barline {b} disagree on their bar: "
                f"{[(c['id'], c['bar']) for c in cells]}"
            )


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
        if m["geometry"] is not None:
            want = geo.derived_box(m["geometry"])
            if any(abs(a - b) > TOL for a, b in zip(m["box"], want, strict=True)):
                p.append(
                    f"{w}: box {m['box']} is not the box of its geometry "
                    f"{[round(v, 2) for v in want]}"
                )
        elif m["open"]:
            p.append(f"{w}: open sides {m['open']} on a mark without geometry")
        if len(set(m["open"])) != len(m["open"]):
            p.append(f"{w}: open lists a side twice")
        if m["staff"] is None and m["cell"] is not None:
            p.append(f"{w}: has cell {m['cell']} but no staff")


def _check_events(o: dict, name: str, p: list) -> None:
    ids = [e["id"] for c in o["cells"] for e in c["events"]]
    ids += [n["id"] for c in o["cells"] for e in c["events"] for n in e["notes"]]
    _unique(ids, name, p)
    _unique([c["cell"] for c in o["cells"]], f"{name} cells", p)
    for c in o["cells"]:
        _check_event_list(c["events"], f"{name} cell {c['cell']}", p)


def _check_event_list(events: list, where: str, p: list) -> None:
    keys = []
    for e in events:
        w = f"{where} event {e['id']}"
        if (e["kind"] == "rest") != (not e["notes"]):
            p.append(f"{w}: a {e['kind']} with {len(e['notes'])} notes")
        if parse_fraction(e["duration"]) == 0:
            p.append(f"{w}: duration is 0")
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
        _check_event_list(m["events"], w, p)
    if seen != sorted(set(seen)):
        p.append(f"{name}: measures not ordered by bar, then part, each once")
    if o["kind"] == "ground-truth" and len(set(seen)) != len(parts) * len(o["bars"]):
        p.append(f"{name}: a ground-truth score needs a measure for every part and bar")


def _check_cuts(o: dict, name: str, p: list) -> None:
    _unique([c["id"] for c in o["cuts"]], name, p)
    for c in o["cuts"]:
        want = {"cell": 1, "cell_margin": 1, "window": 2}.get(c["kind"])
        if want is not None and len(c["cells"]) != want:
            p.append(
                f"{name} cut {c['id']}: a {c['kind']} cut answers for {want} cell(s), "
                f"not {len(c['cells'])}"
            )
        try:
            geo.invert(c["to_page"])
        except ZeroDivisionError:
            p.append(f"{name} cut {c['id']}: to_page is not invertible")


SINGLE = {
    PAGE: _check_page,
    LAYOUT: _check_layout,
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
    """Check one stage file on its own: format, version, fields, and the rules that need no
    other file. Returns the problems found."""
    path = Path(path)
    problems: list[str] = []
    obj = _read(path, problems)
    return problems if obj is None else _check_obj(obj, path.name)


# ---- page folders ---------------------------------------------------------------------------
def _validate_page_set(folder) -> list[str]:
    """Check a page folder: page.json and page.png, and each stage file present, on its own
    and against the others (docs/formats.md, "Checks"). Returns the problems found."""
    folder = Path(folder)
    p: list[str] = []
    if not (folder / FILE_NAMES[PAGE]).exists():
        return [f"{folder.name}: no {FILE_NAMES[PAGE]}"]
    page = _read(folder / FILE_NAMES[PAGE], p)
    if page is None:
        return p
    p += _check_obj(page, FILE_NAMES[PAGE], PAGE)
    if p:
        return p
    size = (page["width"], page["height"])
    png = _png_size(folder / IMAGE_NAME)
    if png is None:
        p.append(f"{IMAGE_NAME}: missing or not a PNG file")
    elif png != size:
        p.append(f"{IMAGE_NAME}: image is {png[0]}x{png[1]}, page.json says {size[0]}x{size[1]}")

    files: dict = {}
    for fmt in PAGE_STAGE_FILES:
        fname = FILE_NAMES[fmt]
        if not (folder / fname).exists():
            continue
        missing = [FILE_NAMES[n] for n in NEEDS[fmt] if not (folder / FILE_NAMES[n]).exists()]
        if missing:
            p.append(f"{fname}: needs {', '.join(missing)} in the same folder")
        obj = _read(folder / fname, p)
        if obj is None:
            continue
        found = _check_obj(obj, fname, fmt, size)
        if not found and obj["page"] != page["id"]:
            found.append(f"{fname}: page {obj['page']!r} is not this page's id {page['id']!r}")
        p += found
        files[fmt] = obj
    if p or LAYOUT not in files:
        return p  # the checks across files need every present file to be well formed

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
    if CELLS in files:
        ids += [c["id"] for c in files[CELLS]["cuts"]]
        _cross_cuts(files[CELLS], layout, idx, folder, p)
    if TEXT in files:
        _cross_text(files[TEXT], layout, idx, p)
    if TRUTH in files:
        _cross_truth(files[TRUTH], files, idx, p)
    twice = sorted(i for i, k in Counter(ids).items() if k > 1)
    if twice:
        p.append(f"{folder.name}: ids used twice in the page folder: {twice[:10]}")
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
        if gt and m["position"] is not None:
            if st is None:
                p.append(f"{w}: position set on a mark without a staff")
            else:
                got = geo.measured_position(idx.staves[st], m["box"])
                if got != m["position"]:
                    p.append(
                        f"{w}: position {m['position']}, but the staff lines of {st} give "
                        f"{got} at the mark's centre"
                    )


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
    if ev["kind"] == "ground-truth" and set(cells) != set(order):
        p.append(
            f"{name}: a ground-truth events file lists every cell; missing "
            f"{sorted(set(order) - set(cells))[:5]}"
        )


def _cross_text(text: dict, layout: dict, idx: geo.LayoutIndex, p: list) -> None:
    name = FILE_NAMES[TEXT]
    for b in text["blocks"]:
        if b["block"] not in idx.text_blocks:
            p.append(f"{name}: block {b['block']!r} is not a text block of the layout")
        elif text["kind"] == "ground-truth" and b["role"] != idx.text_blocks[b["block"]]["role"]:
            p.append(
                f"{name}: block {b['block']} has role {b['role']!r}, the layout says "
                f"{idx.text_blocks[b['block']]['role']!r}"
            )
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
        if c["image"] is not None:
            got = _png_size(folder / c["image"]) if "/.." not in "/" + c["image"] else None
            if got != (c["width"], c["height"]):
                p.append(
                    f"{w}: image {c['image']} is missing, not a PNG, or not "
                    f"{c['width']}x{c['height']}"
                )


def _cross_truth(truth: dict, files: dict, idx: geo.LayoutIndex, p: list) -> None:
    name = FILE_NAMES[TRUTH]
    marks = {m["id"]: m for m in files[SYMBOLS]["marks"]}
    if files[SYMBOLS]["kind"] != "ground-truth":
        p.append(f"{name}: belongs with a ground-truth symbols.json")
    if set(truth["marks"]) != set(marks):
        p.append(
            f"{name}: marks rows {sorted(set(truth['marks']) ^ set(marks))[:5]} do not "
            f"match the marks of symbols.json one to one"
        )
    ev = files[EVENTS]
    known = {e["id"] for c in ev["cells"] for e in c["events"]}
    known |= {n["id"] for c in ev["cells"] for e in c["events"] for n in e["notes"]}
    frags = Counter()
    for mid, row in truth["marks"].items():
        w = f"{name} marks[{mid}]"
        bad = [e for e in row["events"] if e not in known]
        if bad:
            p.append(f"{w}: events {bad} are not events or notes of events.json")
        m = marks.get(mid)
        if m is None:
            continue
        if row["position_from_pitch"] is not None and m["position"] is None:
            p.append(f"{w}: position_from_pitch set on a mark without a position")
        if row["fragment"] is not None:
            if m["geometry"] is None:
                p.append(f"{w}: fragment set on a mark without geometry")
            frags[(row["source"], row["fragment"])] += 1
    twice = [k for k, n in frags.items() if n > 1]
    if twice:
        p.append(f"{name}: two fragments with the same source and index: {twice[:5]}")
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
    for h in truth["hidden"]:
        if h["cell"] is not None and h["cell"] not in idx.cells:
            p.append(f"{name}: hidden element {h['source']} names unknown cell {h['cell']!r}")


# ---- score folders --------------------------------------------------------------------------
def _validate_score_set(folder) -> list[str]:
    """Check a score folder: score.json, every page folder under pages/, and their
    agreement (parts, bars, score id). Returns the problems found."""
    folder = Path(folder)
    p: list[str] = []
    score = _read(folder / FILE_NAMES[SCORE], p)
    if score is None:
        return p
    found = _check_obj(score, FILE_NAMES[SCORE], SCORE)
    if found:
        return p + found
    pages = (
        sorted(d for d in (folder / "pages").iterdir() if d.is_dir())
        if (folder / "pages").is_dir()
        else []
    )
    if not pages:
        p.append(f"{folder.name}: no page folders under pages/")
    parts = {x["id"] for x in score["parts"]}
    page_ids = []
    for d in pages:
        sub = _validate_page_set(d)
        p += [f"pages/{d.name}/{x}" for x in sub]
        if sub:
            continue
        page = load(d / FILE_NAMES[PAGE])
        page_ids.append(page["id"])
        if page["score"] is not None and page["score"]["id"] != score["score"]:
            p.append(
                f"pages/{d.name}/page.json: score id {page['score']['id']!r} "
                f"is not {score['score']!r}"
            )
        if (d / FILE_NAMES[LAYOUT]).exists():
            layout = load(d / FILE_NAMES[LAYOUT])
            idx = geo.LayoutIndex(layout)
            for st in idx.staves.values():
                if st["part"] is not None and st["part"] not in parts:
                    p.append(
                        f"pages/{d.name}/layout.json staff {st['id']}: part {st['part']!r} "
                        f"is not a part of score.json"
                    )
            for c in layout["cells"]:
                bar = c["bar"]
                if bar["index"] is None:
                    continue
                if bar["index"] + bar["count"] > len(score["bars"]):
                    p.append(
                        f"pages/{d.name}/layout.json cell {c['id']}: bar index {bar['index']} "
                        f"is beyond the score's {len(score['bars'])} bars"
                    )
                elif score["bars"][bar["index"]]["number"] != bar["number"]:
                    p.append(
                        f"pages/{d.name}/layout.json cell {c['id']}: bar number "
                        f"{bar['number']!r} differs from score.json's "
                        f"{score['bars'][bar['index']]['number']!r}"
                    )
    _unique(page_ids, f"{folder.name} page ids", p)
    return p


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
    agreement (parts, bars, score id). Returns the problems found."""
    return _never_raise(_validate_score_set, folder)
