"""Export rendered pages of one score as a bundle for the viewer app, and validate bundles.

A bundle is a folder holding page images and, per page, the labels to draw on them. Its
format (version 0) is specified in docs/bundle-format.md. The pages and labels come from
the generator (`scorista.generator`); this module only lays them out in that format.

    python -m scorista.viewer.bundle SCORE --out DIR [--pages 1-3] [--font Leland]
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import struct
import sys
import zipfile
from collections import Counter
from pathlib import Path

from lxml import etree

from scorista.generator import render, staffpos, svglabels

FORMAT = "scorista-bundle"
VERSION = 0
KINDS = ("ground-truth", "prediction")
# Fixed seed for the xml:ids Verovio assigns on import, so that exporting the same score
# twice gives the same symbol and cell ids.
XML_ID_SEED = 1
# The generator counts staff positions from the bottom line; the bundle from the middle line.
MIDDLE_LINE = 4
# Page images keep 32 grey levels, evenly spaced from 0 to 255. Paper (255) and full ink (0)
# are unchanged; anti-aliased edge pixels move by at most 4 grey values, and the PNGs get
# about 20 % smaller.
GREY_LEVELS = 32

BUNDLE_KEYS = {"format", "version", "title", "source", "kind", "page_count_total", "pages"}
PAGE_ENTRY_KEYS = {"image", "labels", "width", "height"}
PAGE_KEYS = {"width", "height", "staff_space", "systems", "cells", "symbols"}
SYSTEM_KEYS = {"box"}
CELL_KEYS = {"id", "part", "part_name", "bar", "system", "box", "line_ys"}
SYMBOL_KEYS = {"id", "cls", "box", "cell", "position", "position_from_pitch"}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


# ---------------------------------------------------------------- export


def read_mxl(path: str | Path) -> str:
    """The MusicXML text of a compressed MusicXML file: the first root file that
    META-INF/container.xml names."""
    with zipfile.ZipFile(path) as z:
        container = etree.fromstring(z.read("META-INF/container.xml"))
        rootfile = next(container.iter("{*}rootfile"), None)
        if rootfile is None or not rootfile.get("full-path"):
            raise ValueError(f"{path}: META-INF/container.xml names no root file")
        return z.read(rootfile.get("full-path")).decode("utf-8", errors="replace")


def load_score(tk, path: str | Path):
    """Load MusicXML, MEI or compressed MusicXML (.mxl) into the Verovio toolkit `tk`."""
    if Path(path).suffix.lower() != ".mxl":
        return render.load(tk, path)
    if not tk.loadData(read_mxl(path)):
        raise RuntimeError(f"Verovio could not load {path}: {tk.getLog()}")
    return tk


def parse_pages(spec: str) -> list[int]:
    """Page numbers from "N" or "N-M" (1-based, inclusive)."""
    first, _, last = spec.partition("-")
    a, b = int(first), int(last or first)
    if not 1 <= a <= b:
        raise ValueError(f"bad page range {spec!r}")
    return list(range(a, b + 1))


def _text(el) -> str:
    return " ".join("".join(el.itertext()).split()) if el is not None else ""


def score_info(mei: str, score: Path) -> dict:
    """Part names (staff n -> label), bar numbers (measure id -> @n), title and source
    from the MEI that Verovio exports after import."""
    root = etree.fromstring(mei.encode())
    ns = staffpos.MEI
    names = {}
    for sd in root.iter(f"{ns}staffDef"):
        label = _text(sd.find(f"{ns}label"))
        if label and sd.get("n") not in names:
            names[sd.get("n")] = label
    bars = {m.get(staffpos.XMLID): m.get("n") for m in root.iter(f"{ns}measure")}
    title = _text(root.find(f"{ns}meiHead//{ns}titleStmt/{ns}title"))
    composer = _text(root.find(f"{ns}meiHead//{ns}titleStmt//{ns}persName[@role='composer']"))
    rights = _text(root.find(f"{ns}meiHead//{ns}pubStmt/{ns}availability"))
    return {
        "names": names,
        "bars": bars,
        "title": ", ".join(t for t in (composer, title) if t) or score.stem,
        "source": ", ".join(t for t in (score.name, rights) if t),
    }


def _r(values) -> list[float]:
    """Pixel coordinates rounded to 0.1 px."""
    return [round(v, 1) for v in values]


def _drawn(label) -> bool:
    """Whether any of the label's SVG primitives is visible. Verovio writes elements that
    the score marks invisible (MEI @visible="false") with visibility="hidden"; they leave no
    ink, but the generator labels them."""

    def visible(el) -> bool:
        for e in (el, *el.iterancestors()):
            if e.get("visibility"):  # the nearest visibility attribute decides
                return e.get("visibility") != "hidden"
        return True

    return any(map(visible, label.elems))


def export_page(tk, page_no: int, info: dict, sym: dict, staff_n_of: dict):
    """Render page `page_no`; return its 8-bit greyscale image (`GREY_LEVELS` levels) and
    its labels (a dict in the page format)."""
    svg, zoom = render.render_page(tk, page_no)
    page = svglabels.parse_page(svg, zoom)
    step = 255 / (GREY_LEVELS - 1)
    image = render.rasterise(page.svg(), zoom).convert("L")
    image = image.point(lambda v: round(round(v / step) * step))
    width, height = image.size

    cells = []
    for si in page.staves.values():
        if len(si.line_ys) != 5:
            continue
        n = staff_n_of[si.id]
        cells.append(
            {
                "id": si.id,
                "part": int(n),
                "part_name": info["names"].get(n, f"Staff {n}"),
                "bar": info["bars"][si.measure],
                "system": si.system,
                "box": _r((si.x0, si.line_ys[0], si.x1, si.line_ys[-1])),
                "line_ys": _r(si.line_ys),
            }
        )
    if not cells:
        raise ValueError(f"page {page_no} has no five-line staff")
    cells.sort(key=lambda c: (c["system"], c["part"], c["box"][0]))
    cell_ids = {c["id"] for c in cells}
    spaces = [(c["line_ys"][-1] - c["line_ys"][0]) / 4 for c in cells]

    rows = {r["id"]: r for r in staffpos.note_positions(page, sym, staff_n_of)}
    symbols = []
    for lab in filter(_drawn, page.labels):
        row = rows.get(lab.note_id) if lab.cls == "notehead" else None
        geo, pitch = (row["geo"], row["sym"]) if row else (None, None)
        symbols.append(
            {
                "id": lab.id,
                "cls": lab.cls,
                "box": _r(lab.box),
                "cell": lab.staff if lab.staff in cell_ids else None,
                "position": None if geo is None else geo - MIDDLE_LINE,
                "position_from_pitch": None if pitch is None else pitch - MIDDLE_LINE,
            }
        )

    ids = Counter([c["id"] for c in cells] + [s["id"] for s in symbols])
    repeated = [i for i, k in ids.items() if k > 1]
    assert not repeated, f"page {page_no}: ids not unique: {repeated[:10]}"
    labels = {
        "width": width,
        "height": height,
        "staff_space": round(statistics.median(spaces), 2),
        "systems": [{"box": _r(s["box"])} for s in page.systems],
        "cells": cells,
        "symbols": symbols,
    }
    return image, labels


def write_bundle(
    score: str | Path,
    out: str | Path,
    pages: list[int] | None = None,
    font: str = "Leland",
    scale: int = 55,
    spacing_staff: int = 8,
) -> Path:
    """Render `pages` (1-based; default all) of `score` with music font `font` and write
    them as a bundle to the folder `out`, which must not exist or be empty.

    `scale` and `spacing_staff` are Verovio's `scale` and `spacingStaff`; the defaults
    fit a string quartet page legibly on A4 at 300 dpi.
    """
    score, out = Path(score), Path(out)
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} is not empty")
    options = {"scale": scale, "spacingStaff": spacing_staff, "xmlIdSeed": XML_ID_SEED}
    tk = load_score(render.make_toolkit(font, options), score)
    mei = tk.getMEI()
    info = score_info(mei, score)
    sym, staff_n_of = staffpos.symbolic_positions(mei), staffpos.staff_ids_by_n(mei)
    total = tk.getPageCount()
    pages = pages or list(range(1, total + 1))
    if max(pages) > total:
        raise ValueError(f"{score.name} has {total} pages; asked for page {max(pages)}")

    (out / "pages").mkdir(parents=True, exist_ok=True)
    entries = []
    for page_no in pages:
        image, labels = export_page(tk, page_no, info, sym, staff_n_of)
        stem = f"pages/{page_no:04d}"
        image.save(out / f"{stem}.png", optimize=True)
        (out / f"{stem}.json").write_text(json.dumps(labels, separators=(",", ":")))
        entries.append(
            {
                "image": f"{stem}.png",
                "labels": f"{stem}.json",
                "width": labels["width"],
                "height": labels["height"],
            }
        )
    bundle = {
        "format": FORMAT,
        "version": VERSION,
        "title": info["title"],
        "source": info["source"],
        "kind": "ground-truth",
        "page_count_total": total,
        "pages": entries,
    }
    (out / "bundle.json").write_text(json.dumps(bundle, indent=1) + "\n")
    return out


# ---------------------------------------------------------------- validation


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v) -> bool:
    return (_is_int(v) or isinstance(v, float)) and math.isfinite(v)


def _keys(obj, expected: set, where: str, problems: list) -> bool:
    if not isinstance(obj, dict):
        problems.append(f"{where}: not an object")
        return False
    if set(obj) != expected:
        missing, extra = sorted(expected - set(obj)), sorted(set(obj) - expected)
        problems.append(f"{where}: missing keys {missing}, unknown keys {extra}")
        return False
    return True


def _check_box(box, width, height, where: str, problems: list) -> None:
    if not (isinstance(box, list) and len(box) == 4 and all(_is_num(v) for v in box)):
        problems.append(f"{where}: box is not four numbers")
    elif not (0 <= box[0] <= box[2] <= width and 0 <= box[1] <= box[3] <= height):
        problems.append(f"{where}: box {box} not inside the {width}x{height} page")


def _png_header(path: Path):
    """(width, height, bit depth, colour type) from a PNG's IHDR chunk, or None."""
    with open(path, "rb") as f:
        head = f.read(26)
    if len(head) < 26 or head[:8] != PNG_SIGNATURE or head[12:16] != b"IHDR":
        return None
    return struct.unpack(">IIBB", head[16:26])


def _file(bundle: Path, rel, where: str, problems: list) -> Path | None:
    if not isinstance(rel, str) or rel.startswith("/") or ".." in Path(rel).parts:
        problems.append(f"{where}: {rel!r} is not a relative path inside the bundle")
        return None
    path = bundle / rel
    if not path.is_file():
        problems.append(f"{where}: {rel} does not exist")
        return None
    return path


def _check_page(labels, width: int, height: int, where: str, problems: list) -> None:
    if not _keys(labels, PAGE_KEYS, where, problems):
        return
    if (labels["width"], labels["height"]) != (width, height):
        problems.append(f"{where}: size differs from its entry in bundle.json")
    if not (_is_num(labels["staff_space"]) and labels["staff_space"] > 0):
        problems.append(f"{where}: staff_space is not a positive number")
    for name in ("systems", "cells", "symbols"):
        if not isinstance(labels[name], list):
            problems.append(f"{where}: {name} is not a list")
            return
    for i, system in enumerate(labels["systems"]):
        if _keys(system, SYSTEM_KEYS, f"{where} systems[{i}]", problems):
            _check_box(system["box"], width, height, f"{where} systems[{i}]", problems)

    ids = Counter()
    cell_ids = set()
    for i, cell in enumerate(labels["cells"]):
        w = f"{where} cells[{i}]"
        if not _keys(cell, CELL_KEYS, w, problems):
            continue
        ids[cell["id"]] += 1
        cell_ids.add(cell["id"])
        if not (isinstance(cell["id"], str) and cell["id"]):
            problems.append(f"{w}: id is not a non-empty string")
        if not (_is_int(cell["part"]) and cell["part"] >= 1):
            problems.append(f"{w}: part is not a positive integer")
        for key in ("part_name", "bar"):
            if not isinstance(cell[key], str):
                problems.append(f"{w}: {key} is not a string")
        if not (_is_int(cell["system"]) and 0 <= cell["system"] < len(labels["systems"])):
            problems.append(f"{w}: system {cell['system']!r} is not an index into systems")
        _check_box(cell["box"], width, height, w, problems)
        ys = cell["line_ys"]
        if not (isinstance(ys, list) and len(ys) == 5 and all(_is_num(y) for y in ys)):
            problems.append(f"{w}: line_ys is not five numbers")
        elif ys != sorted(ys):
            problems.append(f"{w}: line_ys not sorted top to bottom")
        elif isinstance(cell["box"], list) and [ys[0], ys[-1]] != cell["box"][1::2]:
            problems.append(f"{w}: box top and bottom are not the first and last of line_ys")

    for i, s in enumerate(labels["symbols"]):
        w = f"{where} symbols[{i}]"
        if not _keys(s, SYMBOL_KEYS, w, problems):
            continue
        ids[s["id"]] += 1
        if not (isinstance(s["id"], str) and s["id"]):
            problems.append(f"{w}: id is not a non-empty string")
        if not (isinstance(s["cls"], str) and s["cls"]):
            problems.append(f"{w}: cls is not a non-empty string")
        _check_box(s["box"], width, height, w, problems)
        if s["cell"] is not None and s["cell"] not in cell_ids:
            problems.append(f"{w}: cell {s['cell']!r} is not a cell on this page")
        for key in ("position", "position_from_pitch"):
            if s[key] is not None and not _is_int(s[key]):
                problems.append(f"{w}: {key} is neither an integer nor null")
            if s[key] is not None and s["cls"] != "notehead":
                problems.append(f"{w}: {key} set on a {s['cls']}")
    repeated = sorted(i for i, k in ids.items() if k > 1)
    if repeated:
        problems.append(f"{where}: ids not unique: {repeated[:10]}")


def validate_bundle(path: str | Path) -> list[str]:
    """Check a bundle folder against format version 0; return the problems found
    (an empty list for a valid bundle)."""
    bundle = Path(path)
    problems: list[str] = []
    try:
        meta = json.loads((bundle / "bundle.json").read_text())
    except (OSError, ValueError) as e:
        return [f"bundle.json: {e}"]
    if not _keys(meta, BUNDLE_KEYS, "bundle.json", problems):
        return problems
    if meta["format"] != FORMAT:
        problems.append(f"bundle.json: format is {meta['format']!r}, not {FORMAT!r}")
    if not (_is_int(meta["version"]) and meta["version"] == VERSION):
        problems.append(f"bundle.json: version is {meta['version']!r}, not {VERSION}")
    for key in ("title", "source"):
        if not isinstance(meta[key], str):
            problems.append(f"bundle.json: {key} is not a string")
    if meta["kind"] not in KINDS:
        problems.append(f"bundle.json: kind {meta['kind']!r} is not one of {KINDS}")
    pages = meta["pages"]
    if not (isinstance(pages, list) and pages):
        problems.append("bundle.json: pages is not a non-empty list")
        return problems
    if not (_is_int(meta["page_count_total"]) and meta["page_count_total"] >= len(pages)):
        problems.append("bundle.json: page_count_total is not an integer >= len(pages)")

    seen = set()
    for i, entry in enumerate(pages):
        where = f"bundle.json pages[{i}]"
        if not _keys(entry, PAGE_ENTRY_KEYS, where, problems):
            continue
        width, height = entry["width"], entry["height"]
        if not (_is_int(width) and _is_int(height) and width > 0 and height > 0):
            problems.append(f"{where}: width and height are not positive integers")
            continue
        for key in ("image", "labels"):
            if entry[key] in seen:
                problems.append(f"{where}: {entry[key]} is used twice")
            seen.add(entry[key])
        image = _file(bundle, entry["image"], where, problems)
        if image is not None:
            header = _png_header(image)
            if header is None:
                problems.append(f"{entry['image']}: not a PNG file")
            elif header != (width, height, 8, 0):
                problems.append(
                    f"{entry['image']}: (width, height, bit depth, colour type) is "
                    f"{header}, not ({width}, {height}, 8, 0) (8-bit greyscale)"
                )
        labels_path = _file(bundle, entry["labels"], where, problems)
        if labels_path is not None:
            try:
                labels = json.loads(labels_path.read_text())
            except ValueError as e:
                problems.append(f"{entry['labels']}: {e}")
                continue
            _check_page(labels, width, height, entry["labels"], problems)
    return problems


# ---------------------------------------------------------------- command line


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m scorista.viewer.bundle",
        description="Render pages of a score and write them as a viewer bundle.",
    )
    ap.add_argument("score", type=Path, help="MusicXML (.musicxml, .xml, .mxl) or MEI file")
    ap.add_argument("--out", type=Path, required=True, help="bundle folder (new or empty)")
    ap.add_argument("--pages", type=parse_pages, help="page or page range, e.g. 1-3 (default all)")
    ap.add_argument("--font", default="Leland", help="Verovio music font (default Leland)")
    args = ap.parse_args(argv)

    out = write_bundle(args.score, args.out, args.pages, args.font)
    meta = json.loads((out / "bundle.json").read_text())
    for entry in meta["pages"]:
        labels = json.loads((out / entry["labels"]).read_text())
        heads = [s for s in labels["symbols"] if s["cls"] == "notehead"]
        differ = sum(s["position"] != s["position_from_pitch"] for s in heads)
        print(
            f"{entry['image']}: {len(labels['cells'])} cells, {len(labels['symbols'])} "
            f"symbols, {len(heads)} noteheads, {differ} position disagreements"
        )
    problems = validate_bundle(out)
    for p in problems:
        print(p, file=sys.stderr)
    print(
        f"{out}: {len(meta['pages'])} of {meta['page_count_total']} pages, "
        + ("valid" if not problems else f"{len(problems)} problems")
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
