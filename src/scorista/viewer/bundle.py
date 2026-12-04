"""Export rendered pages of one score as a bundle for the viewer app, and validate bundles.

A bundle is a folder holding page images and, per page, the labels to draw on them. Its
format is specified in docs/bundle-format.md. `write_bundle` lays out the generator's pages
and labels (`scorista.generator`) in version 0; `write_bundle_v1` writes version 1, in which a
page carries a layer of true symbols, a layer of the reader's predictions, or both, matched
by `scorista.viewer.compare`. `validate_bundle` checks either version.

    python -m scorista.viewer.bundle SCORE --out DIR [--pages 1-3] [--font Leland]
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import re
import shutil
import statistics
import struct
import sys
import tempfile
from collections import Counter
from pathlib import Path

from lxml import etree
from PIL import Image

from scorista.generator import render, staffpos, svglabels
from scorista.viewer import compare

FORMAT = "scorista-bundle"
VERSION = 0
VERSIONS = (0, 1)
KINDS = ("ground-truth", "prediction")
LAYERS = ("truth", "prediction")
# Fixed seed for the xml:ids Verovio assigns on import, so that exporting the same score
# twice gives the same symbol and cell ids.
XML_ID_SEED = 1
# Verovio's `spacingStaff`, the space between staves: four systems of a string quartet fit
# on an A4 page. Verovio's `scale` stays at the generator's 100; it only scales the SVG,
# which is rasterised to a fixed width.
SPACING_STAFF = 8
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
# Version 1
BUNDLE_KEYS_V1 = {
    "format",
    "version",
    "title",
    "source",
    "page_count_total",
    "pages",
    "layers",
    "reader",
}
READER_KEYS = {"name", "score_min"}
PAGE_KEYS_V1 = {"width", "height", "staff_space", "systems", "cells", "truth", "prediction"}
TRUTH_KEYS = SYMBOL_KEYS | {"match", "status"}
PREDICTION_KEYS = {"id", "cls", "box", "cell", "position", "score", "match", "status"}
TRUTH_STATUSES = ("correct", "wrong-class", "wrong-position", "missed", "not-comparable")
PREDICTION_STATUSES = ("correct", "wrong-class", "wrong-position", "extra", "not-comparable")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_UNREADABLE = object()


class BundleError(ValueError):
    """A bundle that does not match the format; `problems` lists what is wrong."""

    def __init__(self, where, problems: list[str]):
        self.problems = problems
        super().__init__(f"{where} is not a valid bundle:\n" + "\n".join(problems))


def check_font(tk, font: str) -> None:
    """Verovio falls back to its default font, with only a log line, when `font` is not
    one of its fonts; refuse such a font instead."""
    data = Path(tk.getResourcePath())
    if not (data / f"{font}.xml").is_file():
        known = sorted(p.stem for p in data.glob("*.xml"))
        raise ValueError(f"unknown music font {font!r}; Verovio has {', '.join(known)}")


def load_score(tk, path: str | Path):
    """Load MusicXML, compressed MusicXML (.mxl) or MEI into the Verovio toolkit `tk`.

    Verovio reads the file itself. It passes text in encodings other than UTF-8 through
    unconverted, which Python sees as undecodable bytes; such a score is refused rather
    than exported with garbled names.
    """
    if not tk.loadFile(str(path)):
        raise ValueError(f"Verovio could not load {path}")
    if re.search("[\udc80-\udcff]", tk.getMEI()):
        raise ValueError(f"{path}: the score's text is not UTF-8; convert the file to UTF-8")
    return tk


def parse_pages(spec: str) -> range:
    """Pages from "N" or "N-M" (1-based, inclusive)."""
    m = re.fullmatch(r"(\d+)(?:-(\d+))?", spec)
    if m is None or int(m[1]) < 1 or int(m[2] or m[1]) < int(m[1]):
        raise ValueError(f"bad page range {spec!r}; give N or N-M with 1 <= N <= M")
    return range(int(m[1]), int(m[2] or m[1]) + 1)


def select_pages(pages, total: int) -> list[int]:
    """The pages to export, in score order: all for None, else a nonempty collection of
    distinct integers in 1..total. A range is checked by its ends before it is expanded."""
    if pages is None:
        return list(range(1, total + 1))
    if isinstance(pages, range):
        if pages.step != 1 or not pages or pages.start < 1 or pages[-1] > total:
            raise ValueError(f"pages {pages.start}-{pages.stop - 1} not within 1-{total}")
        return list(pages)
    pages = list(pages)
    if not pages:
        raise ValueError("no pages selected; pass None for all pages")
    bad = [p for p in pages if not _is_int(p) or not 1 <= p <= total]
    if bad:
        raise ValueError(f"pages {bad} not within 1-{total}")
    if len(set(pages)) != len(pages):
        twice = sorted(p for p, k in Counter(pages).items() if k > 1)
        raise ValueError(f"pages selected twice: {twice}")
    return sorted(pages)


def _text(el) -> str:
    return " ".join("".join(el.itertext()).split()) if el is not None else ""


def score_info(root, score: Path) -> dict:
    """Part names (staff n -> name), bar numbers (measure id -> @n), title and source
    from the MEI tree that Verovio exports after import."""
    ns = staffpos.MEI
    names = {}
    for sd in root.iter(f"{ns}staffDef"):
        # a part of several staves (piano) is named on its staff group
        owners = [sd, *sd.iterancestors(f"{ns}staffGrp")]
        label = next((t for t in (_text(o.find(f"{ns}label")) for o in owners) if t), "")
        if label and sd.get("n") not in names:
            names[sd.get("n")] = label
    bars = {m.get(staffpos.XMLID): m.get("n", "") for m in root.iter(f"{ns}measure")}
    head = root.find(f"{ns}meiHead")
    title = composer = rights = ""
    if head is not None:
        title = _text(head.find(f".//{ns}titleStmt/{ns}title"))
        for form in ("composer", "persName[@role='composer']", "creator[@role='composer']"):
            composer = composer or _text(head.find(f".//{ns}{form}"))
        rights = _text(head.find(f".//{ns}pubStmt/{ns}availability"))
    return {
        "names": names,
        "bars": bars,
        "title": ", ".join(t for t in (composer, title) if t) or score.stem,
        "source": ", ".join(t for t in (score.name, rights) if t),
    }


def _r(values) -> list[float]:
    """Pixel coordinates rounded to 0.1 px."""
    return [round(v, 1) for v in values]


def _derived(label) -> bool:
    """Whether the generator made the label's id up rather than taking it from the score:
    noteheads and tie or slur continuations (their SVG group has no id of its own), ledger
    lines and system start lines (no group at all)."""
    if label._g is not None:
        return label._g.get("id") != label.id
    return label.cls in ("ledgerLine", "other:systemStartLine")


def _unique_ids(labels, reserved: set, page_no: int) -> list[str]:
    """Ids for `labels`. A score id must not repeat on the page. A derived id
    (`<note>-head`, `<staff>-ledgerN`, `<slur>-cont`, ...) is kept unless the score or an
    earlier mark on the page uses it; then it gets the first free suffix -2, -3, ..."""
    used, out = set(), []
    for lab in labels:
        lid = lab.id
        if not _derived(lab):
            if lid in used:
                raise ValueError(f"page {page_no}: two marks carry the score id {lid!r}")
        else:
            k = 1
            while lid in used or lid in reserved:
                k += 1
                lid = f"{lab.id}-{k}"
        used.add(lid)
        out.append(lid)
    return out


def export_page(tk, page_no: int, info: dict) -> tuple[Image.Image, dict]:
    """Render page `page_no`; return its 8-bit greyscale image (`GREY_LEVELS` levels) and
    its labels (a dict in the page format)."""
    svg, zoom = render.render_page(tk, page_no)
    page = svglabels.parse_page(svg, zoom)
    if page.unlabelled:
        raise ValueError(
            f"page {page_no}: the generator left {len(page.unlabelled)} drawn primitives "
            f"without a label, for example {page.unlabelled[:3]}"
        )
    step = 255 / (GREY_LEVELS - 1)
    image = render.rasterise(page.svg(), zoom).convert("L")
    image = image.point(lambda v: round(round(v / step) * step))
    staff_n_of, sym = info["staff_n_of"], info["sym"]

    five = {sid: si for sid, si in page.staves.items() if len(si.line_ys) == 5}
    if not five:
        raise ValueError(f"page {page_no} has no five-line staff; format version 0 needs one")
    cells = sorted(
        (
            {
                "id": si.id,
                "part": int(staff_n_of[si.id]),
                "part_name": info["names"].get(staff_n_of[si.id], f"Staff {staff_n_of[si.id]}"),
                "bar": info["bars"][si.measure],
                "system": si.system,
                "box": _r((si.x0, si.line_ys[0], si.x1, si.line_ys[-1])),
                "line_ys": _r(si.line_ys),
            }
            for si in five.values()
        ),
        key=lambda c: (c["system"], c["part"], c["box"][0]),
    )
    by_measure_n = {(si.measure, staff_n_of[si.id]): si for si in five.values()}
    spaces = [(c["line_ys"][4] - c["line_ys"][0]) / 4 for c in cells]

    symbols = []
    ids = _unique_ids(page.labels, info["reserved"], page_no)
    for lab, lid in zip(page.labels, ids, strict=True):
        position = from_pitch = None
        if lab.cls == "notehead":
            s = sym.get(lab.note_id, {})
            if s.get("position") is not None:
                from_pitch = s["position"] - MIDDLE_LINE
            # measured against the five-line staff the note is drawn on
            drawn = five.get(lab.staff)
            if s.get("cross"):
                drawn = by_measure_n.get((lab.measure, s["staff_n"]))
            if drawn is not None:
                position = staffpos.geometric_position(lab.box, drawn.line_ys)[0] - MIDDLE_LINE
        symbols.append(
            {
                "id": lid,
                "cls": lab.cls,
                "box": _r(lab.box),
                "cell": lab.staff if lab.staff in five else None,
                "position": position,
                "position_from_pitch": from_pitch,
            }
        )
    if {c["id"] for c in cells} & set(ids):
        raise ValueError(f"page {page_no}: a symbol id equals a cell id")
    labels = {
        "width": page.width,
        "height": page.height,
        "staff_space": round(statistics.median(spaces), 2),
        "systems": [{"box": _r(s["box"])} for s in page.systems],
        "cells": cells,
        "symbols": symbols,
    }
    return image, labels


def open_score(score: Path, font: str = "Leland"):
    """The Verovio toolkit with `score` loaded in the bundle's layout, and the score
    information `export_page` needs."""
    options = {"spacingStaff": SPACING_STAFF, "xmlIdSeed": XML_ID_SEED}
    tk = render.make_toolkit(font, options)
    check_font(tk, font)
    load_score(tk, score)
    mei = tk.getMEI()
    root = etree.fromstring(mei.encode())
    info = score_info(root, score)
    info["sym"] = staffpos.symbolic_positions(mei)
    info["staff_n_of"] = staffpos.staff_ids_by_n(mei)
    info["reserved"] = {el.get(staffpos.XMLID) for el in root.iter() if el.get(staffpos.XMLID)}
    return tk, info


def write_bundle(score: str | Path, out: str | Path, pages=None, font: str = "Leland") -> Path:
    """Render `pages` of `score` with music font `font`, validate the result and publish it
    as the bundle folder `out`, which must not exist or be empty.

    `pages` is None for all pages, else a nonempty collection of distinct page numbers
    (1-based); pages are written in score order. The bundle is written to a temporary
    folder next to `out` and renamed to `out` only once it validates, so a failed export
    leaves nothing behind.
    """
    score, out = Path(score), Path(out)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise FileExistsError(f"{out} exists and is not an empty folder")
    tk, info = open_score(score, font)
    total = tk.getPageCount()
    selected = select_pages(pages, total)

    tmp = _new_bundle_folder(out)
    try:
        (tmp / "pages").mkdir()
        entries = []
        for page_no in selected:
            image, labels = export_page(tk, page_no, info)
            stem = f"pages/{page_no:04d}"
            image.save(tmp / f"{stem}.png", optimize=True)
            _write_json(tmp / f"{stem}.json", labels)
            entries.append(
                {
                    "image": f"{stem}.png",
                    "labels": f"{stem}.json",
                    "width": labels["width"],
                    "height": labels["height"],
                }
            )
        meta = {
            "format": FORMAT,
            "version": VERSION,
            "title": info["title"],
            "source": info["source"],
            "kind": "ground-truth",
            "page_count_total": total,
            "pages": entries,
        }
        _write_json(tmp / "bundle.json", meta, indent=1)
        _publish(tmp, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def _new_bundle_folder(out: Path) -> Path:
    """A temporary folder next to `out`, which must not exist or be an empty folder."""
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise FileExistsError(f"{out} exists and is not an empty folder")
    out.parent.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=f".{out.name}.", dir=out.parent))


def _publish(tmp: Path, out: Path) -> None:
    """Validate the bundle in `tmp` and rename it to `out`."""
    problems = validate_bundle(tmp)
    if problems:
        raise BundleError(out, problems)
    tmp.chmod(0o755)  # mkdtemp makes the folder private
    try:
        os.rename(tmp, out)  # replaces an empty folder, fails on a non-empty one
    except OSError as e:
        raise FileExistsError(f"{out} was created or filled during the export") from e


def write_bundle_v1(
    out: str | Path,
    title: str,
    source: str,
    page_count_total: int,
    pages: list[dict],
    reader: dict | None = None,
    truth_class=compare.deepscores_class,
    prediction_class=compare.deepscores_class,
) -> Path:
    """Write a version 1 bundle to `out` (must not exist or be empty) and return it.

    `pages` are dicts with `number` (page number in the whole score, for the file names),
    `image` (an 8-bit greyscale PIL image) and `labels`: `width`, `height`, `staff_space`,
    `systems`, `cells`, and `truth` and `prediction`, each a list of symbols or None. Every
    page has the same layers. Symbols come without `match` and `status`; on pages with both
    layers they are computed with `compare.match` under the two class maps, else set to None.
    `reader` ({"name", "score_min"}) is required when there is a prediction layer.
    """
    out = Path(out)
    layers = [name for name in LAYERS if pages and pages[0]["labels"][name] is not None]
    tmp = _new_bundle_folder(out)
    try:
        (tmp / "pages").mkdir()
        entries = []
        for page in pages:
            labels = dict(page["labels"])
            truth, prediction = labels["truth"], labels["prediction"]
            if [n for n in LAYERS if labels[n] is not None] != layers:
                raise ValueError(f"page {page['number']} has other layers than {layers}")
            if truth is not None and prediction is not None:
                compare.match(truth, prediction, truth_class, prediction_class)
            else:
                for s in truth or prediction or []:
                    s["match"] = s["status"] = None
            stem = f"pages/{page['number']:04d}"
            page["image"].save(tmp / f"{stem}.png", optimize=True)
            _write_json(tmp / f"{stem}.json", labels)
            entries.append(
                {
                    "image": f"{stem}.png",
                    "labels": f"{stem}.json",
                    "width": labels["width"],
                    "height": labels["height"],
                }
            )
        meta = {
            "format": FORMAT,
            "version": 1,
            "title": title,
            "source": source,
            "page_count_total": page_count_total,
            "pages": entries,
            "layers": layers,
            "reader": reader if "prediction" in layers else None,
        }
        _write_json(tmp / "bundle.json", meta, indent=1)
        _publish(tmp, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def _write_json(path: Path, obj, indent=None) -> None:
    separators = None if indent else (",", ":")
    text = json.dumps(obj, ensure_ascii=False, indent=indent, separators=separators)
    path.write_text(text + "\n", encoding="utf-8")


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v) -> bool:
    return _is_int(v) or (isinstance(v, float) and math.isfinite(v))


def _is_box(v) -> bool:
    return isinstance(v, list) and len(v) == 4 and all(map(_is_num, v))


def _keys(obj, expected: set, where: str, problems: list) -> bool:
    if not isinstance(obj, dict):
        problems.append(f"{where}: not an object")
        return False
    if set(obj) != expected:
        missing, extra = sorted(expected - set(obj)), sorted(set(obj) - expected)
        problems.append(f"{where}: missing keys {missing}, unknown keys {extra}")
        return False
    return True


def _check_box(box, width, height, where: str, problems: list) -> bool:
    if not _is_box(box):
        problems.append(f"{where}: box is not four numbers")
        return False
    if not (0 <= box[0] <= box[2] <= width and 0 <= box[1] <= box[3] <= height):
        problems.append(f"{where}: box {box} not inside the {width}x{height} page")
        return False
    return True


def _read_json(path: Path, where: str, problems: list):
    """Parsed UTF-8 JSON, or `_UNREADABLE` with a problem recorded."""
    try:
        return json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError, RecursionError) as e:  # UnicodeDecodeError is a ValueError
        problems.append(f"{where}: {type(e).__name__}: {e}")
        return _UNREADABLE


def _file(root: Path, rel, where: str, problems: list) -> Path | None:
    """The resolved path of `rel` if it is a regular file inside the bundle `root`."""
    if not isinstance(rel, str) or not rel or rel.startswith("/") or ".." in rel.split("/"):
        problems.append(f"{where}: {rel!r} is not a relative '/'-separated path without '..'")
        return None
    try:
        path = (root / rel).resolve()
        ok = path.is_relative_to(root) and path.is_file()
    except (OSError, RuntimeError, ValueError) as e:
        problems.append(f"{where}: {rel!r}: {e}")
        return None
    if not ok:
        problems.append(f"{where}: {rel} is not a file inside the bundle")
        return None
    return path


def _check_png(path: Path, rel: str, width: int, height: int, problems: list) -> None:
    try:
        with open(path, "rb") as f:
            head = f.read(26)
        with Image.open(path) as im:
            im.load()  # decodes every row, so a cut or corrupt file fails here
            fmt, mode, size = im.format, im.mode, im.size
    except Exception as e:  # Pillow raises many types for bad files; report, never raise
        problems.append(f"{rel}: not a readable PNG: {type(e).__name__}: {e}")
        return
    if fmt != "PNG" or head[:8] != PNG_SIGNATURE or head[12:16] != b"IHDR":
        problems.append(f"{rel}: not a PNG file")
        return
    depth, colour = struct.unpack(">BB", head[24:26])
    if (depth, colour, mode) != (8, 0, "L"):
        problems.append(f"{rel}: bit depth {depth}, colour type {colour}; not 8-bit greyscale")
    if size != (width, height):
        problems.append(f"{rel}: image is {size[0]}x{size[1]}, not {width}x{height}")


def _check_page(
    labels, width: int, height: int, where: str, problems: list, version=0, layers=()
) -> None:
    if not _keys(labels, PAGE_KEYS if version == 0 else PAGE_KEYS_V1, where, problems):
        return
    if not (_is_int(labels["width"]) and _is_int(labels["height"])) or (
        labels["width"],
        labels["height"],
    ) != (width, height):
        problems.append(f"{where}: width and height are not the integers in bundle.json")
    if not (_is_num(labels["staff_space"]) and labels["staff_space"] > 0):
        problems.append(f"{where}: staff_space is not a positive number")
    lists = ("systems", "cells", "symbols") if version == 0 else ("systems", "cells")
    for name in lists:
        if not isinstance(labels[name], list):
            problems.append(f"{where}: {name} is not a list")
            return
    if version == 1:
        for name in LAYERS:
            if name in layers and not isinstance(labels[name], list):
                problems.append(f"{where}: {name} is not a list, but bundle.json lists the layer")
                return
            if name not in layers and labels[name] is not None:
                problems.append(
                    f"{where}: {name} is not null, but bundle.json does not list the layer"
                )
                return

    system_boxes = []
    for i, system in enumerate(labels["systems"]):
        w = f"{where} systems[{i}]"
        ok = _keys(system, SYSTEM_KEYS, w, problems) and _check_box(
            system["box"], width, height, w, problems
        )
        system_boxes.append(system["box"] if ok else None)

    ids = Counter()
    cell_ids = set()
    for i, cell in enumerate(labels["cells"]):
        w = f"{where} cells[{i}]"
        if not _keys(cell, CELL_KEYS, w, problems):
            continue
        if isinstance(cell["id"], str) and cell["id"]:
            ids[cell["id"]] += 1
            cell_ids.add(cell["id"])
        else:
            problems.append(f"{w}: id is not a non-empty string")
        if not (_is_int(cell["part"]) and cell["part"] >= 1):
            problems.append(f"{w}: part is not a positive integer")
        for key in ("part_name", "bar"):
            if not isinstance(cell[key], str):
                problems.append(f"{w}: {key} is not a string")
        box_ok = _check_box(cell["box"], width, height, w, problems)
        s = cell["system"]
        if not (_is_int(s) and 0 <= s < len(system_boxes)):
            problems.append(f"{w}: system {s!r} is not an index into systems")
        elif box_ok and system_boxes[s] is not None:
            sb, cb = system_boxes[s], cell["box"]
            if not (sb[0] <= cb[0] and sb[1] <= cb[1] and cb[2] <= sb[2] and cb[3] <= sb[3]):
                problems.append(f"{w}: box {cb} not inside its system's box {sb}")
        ys = cell["line_ys"]
        if not (isinstance(ys, list) and len(ys) == 5 and all(map(_is_num, ys))):
            problems.append(f"{w}: line_ys is not five numbers")
        elif not all(a < b for a, b in itertools.pairwise(ys)):
            problems.append(f"{w}: line_ys not strictly increasing")
        elif box_ok and [ys[0], ys[-1]] != cell["box"][1::2]:
            problems.append(f"{w}: box top and bottom are not the first and last of line_ys")

    if version == 0:
        _check_symbols(
            labels["symbols"],
            SYMBOL_KEYS,
            "symbols",
            0,
            cell_ids,
            ids,
            width,
            height,
            where,
            problems,
        )
    else:
        for name, keys in (("truth", TRUTH_KEYS), ("prediction", PREDICTION_KEYS)):
            if labels[name] is not None:
                _check_symbols(
                    labels[name], keys, name, 1, cell_ids, ids, width, height, where, problems
                )
    repeated = sorted(i for i, k in ids.items() if k > 1)
    if repeated:
        problems.append(f"{where}: ids not unique: {repeated[:10]}")
    if version == 1 and not repeated:
        _check_matches(labels, where, problems)


def _check_symbols(
    symbols, keys, layer, version, cell_ids, ids, width, height, where, problems
) -> None:
    for i, s in enumerate(symbols):
        w = f"{where} {layer}[{i}]"
        if not _keys(s, keys, w, problems):
            continue
        if isinstance(s["id"], str) and s["id"]:
            ids[s["id"]] += 1
        else:
            problems.append(f"{w}: id is not a non-empty string")
        if not (isinstance(s["cls"], str) and s["cls"]):
            problems.append(f"{w}: cls is not a non-empty string")
            continue
        _check_box(s["box"], width, height, w, problems)
        if s["cell"] is not None and not (isinstance(s["cell"], str) and s["cell"] in cell_ids):
            problems.append(f"{w}: cell {s['cell']!r} is not a cell on this page")
        notehead = s["cls"] == "notehead" if version == 0 else compare.is_notehead(s["cls"])
        for key in ("position", "position_from_pitch"):
            if key not in s:
                continue
            if s[key] is not None and not _is_int(s[key]):
                problems.append(f"{w}: {key} is neither an integer nor null")
            if s[key] is not None and not notehead:
                problems.append(f"{w}: {key} set on a {s['cls']!r}")
        if "score" in s and not (_is_num(s["score"]) and 0 <= s["score"] <= 1):
            problems.append(f"{w}: score is not a number from 0 to 1")


def _check_matches(labels, where: str, problems: list) -> None:
    """Statuses and matches of a version 1 page: null with one layer; with both, a status of
    the layer's list, and matches that pair a true and a predicted symbol both ways."""
    truth, prediction = labels["truth"], labels["prediction"]
    layers = [(n, labels[n]) for n in LAYERS if isinstance(labels[n], list)]
    for _, symbols in layers:
        for s in symbols:
            if not isinstance(s, dict) or not {"id", "match", "status"} <= set(s):
                return  # reported by _check_symbols
            if not isinstance(s["id"], str):
                return
    if len(layers) == 1:
        name, symbols = layers[0]
        if any(s["match"] is not None or s["status"] is not None for s in symbols):
            problems.append(f"{where}: {name} has a match or status, but the page has one layer")
        return
    if len(layers) == 0:
        return
    by_id = {"truth": {s["id"]: s for s in truth}, "prediction": {s["id"]: s for s in prediction}}
    allowed = {"truth": TRUTH_STATUSES, "prediction": PREDICTION_STATUSES}
    other = {"truth": "prediction", "prediction": "truth"}
    for name, symbols in layers:
        for s in symbols:
            w = f"{where} {name} {s['id']!r}"
            if s["status"] not in allowed[name]:
                problems.append(f"{w}: status {s['status']!r} is not one of {allowed[name]}")
                continue
            paired = s["status"] in compare.BY_RANK
            if s["match"] is None:
                if paired:
                    problems.append(f"{w}: status {s['status']} without a match")
                continue
            partner = by_id[other[name]].get(s["match"]) if isinstance(s["match"], str) else None
            if partner is None:
                problems.append(
                    f"{w}: match {s['match']!r} is not a {other[name]} symbol of the page"
                )
            elif not paired:
                problems.append(f"{w}: status {s['status']} with a match")
            elif partner["match"] != s["id"] or partner["status"] != s["status"]:
                problems.append(
                    f"{w}: its match {s['match']!r} does not match it back with the same status"
                )


def validate_bundle(path: str | Path) -> list[str]:
    """Check a bundle folder against format version 0 or 1; return the problems found
    (an empty list for a valid bundle). Never raises on bad input."""
    problems: list[str] = []
    try:
        root = Path(path).resolve()
    except (OSError, RuntimeError, ValueError, TypeError) as e:
        return [f"{path!r}: {e}"]
    manifest = _file(root, "bundle.json", "bundle", problems)
    if manifest is None:
        return problems
    meta = _read_json(manifest, "bundle.json", problems)
    if meta is _UNREADABLE:
        return problems
    version = meta.get("version") if isinstance(meta, dict) else None
    if not (_is_int(version) and version in VERSIONS):
        problems.append(f"bundle.json: version is {version!r}, not one of {VERSIONS}")
        return problems
    if not _keys(meta, BUNDLE_KEYS if version == 0 else BUNDLE_KEYS_V1, "bundle.json", problems):
        return problems
    if meta["format"] != FORMAT:
        problems.append(f"bundle.json: format is {meta['format']!r}, not {FORMAT!r}")
    for key in ("title", "source"):
        if not isinstance(meta[key], str):
            problems.append(f"bundle.json: {key} is not a string")
    layers = ()
    if version == 0 and meta["kind"] not in KINDS:
        problems.append(f"bundle.json: kind {meta['kind']!r} is not one of {KINDS}")
    if version == 1:
        layers = meta["layers"]
        if not (
            isinstance(layers, list) and layers and layers == [n for n in LAYERS if n in layers]
        ):
            problems.append(
                f"bundle.json: layers is not a non-empty list from {list(LAYERS)} in that order"
            )
            return problems
        reader = meta["reader"]
        if "prediction" not in layers and reader is not None:
            problems.append("bundle.json: reader is not null, but there is no prediction layer")
        if "prediction" in layers and not (
            _keys(reader, READER_KEYS, "bundle.json reader", problems)
            and isinstance(reader["name"], str)
            and _is_num(reader["score_min"])
            and 0 <= reader["score_min"] <= 1
        ):
            problems.append("bundle.json: reader needs a name and a score_min from 0 to 1")
    pages = meta["pages"]
    if not (isinstance(pages, list) and pages):
        problems.append("bundle.json: pages is not a non-empty list")
        return problems
    if not (_is_int(meta["page_count_total"]) and meta["page_count_total"] >= len(pages)):
        problems.append("bundle.json: page_count_total is not an integer >= len(pages)")

    seen = {manifest}
    for i, entry in enumerate(pages):
        where = f"bundle.json pages[{i}]"
        if not _keys(entry, PAGE_ENTRY_KEYS, where, problems):
            continue
        width, height = entry["width"], entry["height"]
        if not (_is_int(width) and _is_int(height) and width > 0 and height > 0):
            problems.append(f"{where}: width and height are not positive integers")
            continue
        image = _file(root, entry["image"], where, problems)
        labels_path = _file(root, entry["labels"], where, problems)
        for f in (image, labels_path):
            if f is not None and f in seen:
                problems.append(f"{where}: {f.relative_to(root)} is used twice")
            seen.add(f)
        if image is not None:
            _check_png(image, entry["image"], width, height, problems)
        if labels_path is not None:
            labels = _read_json(labels_path, entry["labels"], problems)
            if labels is not _UNREADABLE:
                _check_page(labels, width, height, entry["labels"], problems, version, layers)
    return problems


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

    try:
        out = write_bundle(args.score, args.out, args.pages, args.font)
    except (OSError, ValueError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    meta = json.loads((out / "bundle.json").read_text(encoding="utf-8"))
    for entry in meta["pages"]:
        labels = json.loads((out / entry["labels"]).read_text(encoding="utf-8"))
        heads = [s for s in labels["symbols"] if s["cls"] == "notehead"]
        differ = sum(s["position"] != s["position_from_pitch"] for s in heads)
        print(
            f"{entry['image']}: {len(labels['cells'])} cells, {len(labels['symbols'])} "
            f"symbols, {len(heads)} noteheads, {differ} position disagreements"
        )
    print(f"{out}: {len(meta['pages'])} of {meta['page_count_total']} pages, valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
