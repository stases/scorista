"""The fixed evaluation set of the real check: expected values and the staff rows and bars of
every validation page, computed once, so that every reader checkpoint is measured on the same
strips and the same bars.

Pages: the 70 validation pages of Haydn Op. 76 No. 2 and Dvořák Op. 51, only through the
manifest of `scripts/scan_look/realguard.py`. Per page:

- `expected/<page>.json`: `expected.page_expect` of the page's LEGATO MusicXML, with the
  MusicXML's and the code's SHA-256 (a cache: rebuilt when either changes).
- `layout/<page>.json`: as in the measured-failure study (docs/failures/02): the geometry
  prototype finds the staves on the page scaled to 16 px per staff space; when it finds
  4 x systems staves, they are the staff rows in page order (system s, part p = staff 4 s + p),
  else the page is not used. The first layout model's staff boxes (score >= 0.5) take the
  prototype's lines and are the staves the reader reads (`read_staves`); a row is read by the
  staves whose middle line lies within half a staff space of its own. Bars of a row: the layout
  model's bar boxes (score >= 0.5, duplicates merged) when their number is the expected one,
  else the prototype's barlines when theirs is, else the row is compared only as a whole.
- `layout/index.json`: what the set holds (pages, staff rows, bars, reliable bars, notes).

    python scripts/real_check/fixed_set.py [--layout-weights W.pt]     # one GPU, once
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scan_look"))
import realguard  # noqa: E402
from expected import page_expect  # noqa: E402

LAYOUT_WEIGHTS = "weights/layout-first/layout-pages-v0-yolo26s-best.pt"  # in SCORISTA_DATA
PROTO_SPACE = 16.0  # px per staff space for the geometry prototype
STRUCT = 0.5  # score of the layout boxes that make staves and bars
FOLDER = "derived/real_check"  # in SCORISTA_DATA


def data_root() -> Path:
    if "SCORISTA_DATA" not in os.environ:
        sys.exit("export SCORISTA_DATA first")
    return Path(os.environ["SCORISTA_DATA"])


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def page_name(p) -> str:
    return f"{p.work}_p{p.page:03d}"


def validation_pages(data: Path) -> dict:
    """{page name: realguard.RealPage} of the two validation works, each with its MusicXML."""
    pages = realguard.manifest(data)
    missing = [k for k, p in pages.items() if p.xml is None]
    if missing:
        raise realguard.SealedAccess(f"no MusicXML in the LEGATO index for {missing[:3]}")
    return {page_name(p): p for p in pages.values()}


def expected_for(data: Path, pages: dict, name: str) -> dict:
    """The page's expectation, from the cache when the MusicXML and the code are unchanged."""
    p = pages[name]
    xml = realguard.pinned(p.xml).read_bytes()
    code = sha256((HERE / "expected.py").read_bytes())
    cache = realguard.pinned(data / FOLDER / "expected" / f"{name}.json")
    if cache.exists():
        e = json.loads(cache.read_text())
        if e.get("page") != name or e.get("musicxml") != str(p.xml):
            raise realguard.SealedAccess(f"wrong MusicXML or page in {cache}")
        if e["musicxml_sha256"] == sha256(xml) and e["code_sha256"] == code:
            return e
    e = {
        "page": name,
        "musicxml": str(p.xml),
        "musicxml_sha256": sha256(xml),
        "code_sha256": code,
        **page_expect(xml),
    }
    write_json(cache, e)
    return e


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
        tmp.write(json.dumps(obj) + "\n")
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


def load_layout(data: Path, pages: dict) -> dict:
    """{page name: layout} of the fixed set; refuses a layout that names a file outside the
    manifest."""
    folder = data / FOLDER / "layout"
    if not realguard.pinned(folder / "index.json").exists():
        sys.exit(f"no fixed set in {folder}: run scripts/real_check/fixed_set.py once")
    out = {}
    for name in sorted(pages):
        cache = realguard.pinned(folder / f"{name}.json")
        lay = json.loads(cache.read_text())
        if lay.get("page") != name or lay.get("image") != str(pages[name].full):
            raise realguard.SealedAccess(f"wrong scan or page in {cache}")
        out[name] = lay
    return out


# ------------------------------------------------------------------ staff rows and bars


def mid_y(st: dict, x=None) -> float:
    if x is None:
        x = (st["x0"] + st["x1"]) / 2
    return float(np.interp(x, st["xs"], st["lines"][2]))


def space_of(st: dict) -> float:
    return float(np.median((np.array(st["lines"][4]) - np.array(st["lines"][0])) / 4))


def overlap(a0, a1, b0, b1) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0)) / max(min(a1 - a0, b1 - b0), 1e-9)


def layout_bar_edges(layout: list[dict], st: dict) -> list[float]:
    """Bar edges of a staff from the layout model's bar boxes over it (score >= STRUCT, a box
    that overlaps a better one by more than half in x dropped): x0, the gaps between boxes, x1."""
    x0, x1 = st["x0"], st["x1"]
    top, bottom = float(np.min(st["lines"][0])), float(np.max(st["lines"][4]))
    kept = []
    for b in sorted(layout, key=lambda b: -b["score"]):
        bx = b["box"]
        if b["cls"] != "bar" or b["score"] < STRUCT:
            continue
        if overlap(bx[1], bx[3], top, bottom) <= 0.5 or overlap(bx[0], bx[2], x0, x1) <= 0.5:
            continue
        if any(overlap(bx[0], bx[2], k[0], k[2]) > 0.5 for k in kept):
            continue
        kept.append(bx)
    kept.sort(key=lambda b: b[0])
    if not kept:
        return [x0, x1]
    return (
        [min(x0, kept[0][0])]
        + [(a[2] + b[0]) / 2 for a, b in zip(kept, kept[1:], strict=False)]
        + [max(x1, kept[-1][2])]
    )


def frame_rows(proto: dict, layout: list[dict], read_staves: list[dict], expect: dict) -> list:
    """Staff rows of a page (empty when the prototype's staves are not 4 x systems)."""
    pst = proto["staves"]
    n_parts = expect["n_parts"]
    if len(pst) != expect["n_systems"] * n_parts:
        return []
    order = sorted(range(len(pst)), key=lambda i: mid_y(pst[i]))
    proto_edges = {}
    for s in proto["systems"]:
        for j, i in enumerate(s["staves"]):
            proto_edges[i] = [pst[i]["x0"]] + [b[j] for b in s["bars_staff"]]
    readers: dict = {}
    for r, st in enumerate(read_staves):
        xc = (st["x0"] + st["x1"]) / 2
        best = min(range(len(pst)), key=lambda i: abs(mid_y(pst[i], xc) - mid_y(st, xc)))
        if abs(mid_y(pst[best], xc) - mid_y(st, xc)) < 0.5 * space_of(pst[best]):
            readers.setdefault(best, []).append(r)
    rows = []
    for k, i in enumerate(order):
        system, part = divmod(k, n_parts)
        n_exp = expect["bars_per_system"][system]
        e_lay = layout_bar_edges(layout, pst[i])
        e_pro = proto_edges.get(i, [pst[i]["x0"], pst[i]["x1"]])
        source = (
            "layout" if len(e_lay) - 1 == n_exp else "proto" if len(e_pro) - 1 == n_exp else None
        )
        rows.append(
            {
                "system": system,
                "part": part,
                "read_staves": readers.get(i, []),
                "space": space_of(pst[i]),
                "bars_expected": n_exp,
                "bars_layout": len(e_lay) - 1,
                "bars_proto": len(e_pro) - 1,
                "source": source,
                "edges": {"layout": e_lay, "proto": e_pro}.get(source),
            }
        )
    return rows


# ------------------------------------------------------------------ build (GPU)


def prototype(gray: Image.Image) -> dict:
    """The geometry prototype's staves and systems on the page, in page pixels."""
    from scorista.layout.predict import estimate_staff_space
    from scorista.reader.predict import Staff
    from scorista.viewer.samples import GEOMETRY

    sys.path.insert(0, str(GEOMETRY))
    import layout_geo  # the prototype, used as it is

    k = PROTO_SPACE / estimate_staff_space(np.asarray(gray))
    small = gray.resize((round(gray.width * k), round(gray.height * k)), Image.Resampling.LANCZOS)
    r = layout_geo.analyse(np.asarray(small))
    kx = gray.width / small.width
    staves = [
        Staff.from_dict({"x0": s["x0"], "x1": s["x1"], "xs": s["x"], "lines": s["lines"]})
        .scaled(kx)
        .to_dict()
        for s in r["staves"]
    ]
    systems = [
        {"staves": s["staves"], "bars_staff": [[x * kx for x in b["x_staff"]] for b in s["bars"]]}
        for s in r["systems"]
    ]
    return {"staves": staves, "systems": systems}


def build(data: Path, layout_weights: Path) -> dict:
    from scorista.layout.predict import LayoutModel
    from scorista.reader.predict import Staff
    from scorista.viewer.samples import SCORE_MIN, STAFF_SCORE, fitted_lines, nms

    pages = validation_pages(data)
    model = LayoutModel(layout_weights)
    totals = dict.fromkeys(("pages", "pages_used", "staff_rows", "staff_rows_read"), 0)
    totals |= dict.fromkeys(("rows_segmented", "bars", "bars_reliable", "notes"), 0)
    for name in sorted(pages):
        p = pages[name]
        expect = expected_for(data, pages, name)
        gray = Image.open(realguard.pinned(p.full)).convert("L")
        proto = prototype(gray)
        found = [Staff.from_dict(s) for s in proto["staves"]]
        layout, _ = model.detect(gray, SCORE_MIN)
        boxes = nms([b for b in layout if b["cls"] == "staff" and b["score"] >= STAFF_SCORE])
        boxes.sort(key=lambda b: (b["box"][1], b["box"][0]))
        read_staves = [
            (fitted_lines(b["box"], found) or Staff.from_box(b["box"])).to_dict() for b in boxes
        ]
        rows = frame_rows(proto, layout, read_staves, expect)
        write_json(
            realguard.pinned(data / FOLDER / "layout" / f"{name}.json"),
            {
                "page": name,
                "image": str(p.full),
                "width": gray.width,
                "height": gray.height,
                "proto_staves": len(proto["staves"]),
                "read_staves": read_staves,
                "rows": rows,
            },
        )
        segmented = [r for r in rows if r["read_staves"] and r["edges"] is not None]
        exp = {(b["system"], b["part"]): [] for b in expect["bars"]}
        for b in expect["bars"]:
            exp[(b["system"], b["part"])].append(b)
        reliable = [
            b for r in segmented for b in exp[(r["system"], r["part"])] if not b["unreliable"]
        ]
        totals["pages"] += 1
        totals["pages_used"] += bool(rows)
        totals["staff_rows"] += len(rows)
        totals["staff_rows_read"] += sum(bool(r["read_staves"]) for r in rows)
        totals["rows_segmented"] += len(segmented)
        totals["bars"] += sum(r["bars_expected"] for r in segmented)
        totals["bars_reliable"] += len(reliable)
        totals["notes"] += sum(len(b["seq"]) for b in reliable)
        print(
            f"{name}: prototype {len(proto['staves'])} staves, {len(read_staves)} read, "
            f"{len(rows)} rows, {len(segmented)} segmented",
            flush=True,
        )
    index = {
        "built": date.today().isoformat(),
        "layout_weights": str(layout_weights),
        "layout_weights_sha256": sha256(Path(layout_weights).read_bytes()),
        "prototype": str(sys.modules["layout_geo"].__file__),
        **totals,
    }
    write_json(realguard.pinned(data / FOLDER / "layout" / "index.json"), index)
    return index


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--layout-weights", type=Path, default=None)
    args = ap.parse_args(argv)
    data = data_root()
    index = build(data, args.layout_weights or data / LAYOUT_WEIGHTS)
    print(json.dumps(index, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
