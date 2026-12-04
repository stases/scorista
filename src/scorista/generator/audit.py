"""Check written pages against their own image: no mark without a label, no label without ink,
and notehead positions against pitch.

    python -m scorista.generator.audit FOLDER... [--json OUT] [--workers N]

FOLDER is a page folder or any folder above page folders (a score, a variant, a set). Per page:

* labels without ink: marks, text blocks and printed barlines whose box holds no pixel darker
  than 128 in page.png;
* ink without a label: dark pixels (< 128) outside every labelled region (staff lines, barline
  ink, group, text and mark boxes, each grown by one pixel), as a count and as connected
  pieces larger than four pixels, with their boxes;
* positions: noteheads whose measured position differs from `position_from_pitch` in
  truth.json, or that have none;
* curve owners: slurs and ties with a closed end nearer to a notehead of another staff than to
  any notehead of their own.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from scorista import formats
from scorista.formats import geometry as geo
from scorista.formats.schema import family

DARK = 128
GROW = 1


def page_audit(folder: Path) -> dict:
    grey = np.asarray(Image.open(folder / formats.IMAGE_NAME).convert("L"))
    dark = grey < DARK
    layout = formats.load(folder / "layout.json")
    symbols = formats.load(folder / "symbols.json")
    truth = formats.load(folder / "truth.json")
    idx = formats.LayoutIndex(layout)
    h, w = grey.shape
    mask = Image.new("1", (w, h), 0)
    d = ImageDraw.Draw(mask)
    labels = []  # (kind, id, box)

    def cover(box):
        d.rectangle([box[0] - GROW, box[1] - GROW, box[2] + GROW, box[3] + GROW], fill=1)

    for s in layout["systems"]:
        for st in s["staves"]:
            half = max(1.0, st["staff_space"] * 0.08)
            for line in st["lines"]:
                for (x0, y0), (x1, y1) in zip(line, line[1:], strict=False):
                    d.polygon(
                        [
                            (x0, y0 - half - GROW),
                            (x1, y1 - half - GROW),
                            (x1, y1 + half + GROW),
                            (x0, y0 + half + GROW),
                        ],
                        fill=1,
                    )
        for b in s["barlines"]:
            for y0, y1 in b["ink"]:
                box = barline_box(b, idx, y0, y1)
                cover(box)
                labels.append(("barline", b["id"], box))
        for g in s["groups"]:
            cover(g["box"])
            labels.append(("group", g["id"], g["box"]))
    for t in layout["text_blocks"]:
        cover(t["box"])
        labels.append(("text", t["id"], t["box"]))
    for m in symbols["marks"]:
        cover(m["box"])
        labels.append((m["cls"], m["id"], m["box"]))

    blank = []
    for kind, lid, box in labels:
        x0, y0 = max(0, int(np.floor(box[0]))), max(0, int(np.floor(box[1])))
        x1, y1 = min(w, int(np.ceil(box[2]))), min(h, int(np.ceil(box[3])))
        if x1 <= x0 or y1 <= y0 or not dark[y0:y1, x0:x1].any():
            blank.append({"kind": kind, "id": lid, "box": box})
    covered = np.asarray(mask, dtype=bool)
    loose = dark & ~covered
    pieces = _pieces(loose)
    heads = [m for m in symbols["marks"] if family(m["cls"]) == "notehead"]
    pos = {"agree": 0, "differ": [], "no_pitch": 0}
    for m in heads:
        want = truth["marks"][m["id"]]["position_from_pitch"]
        if want is None:
            pos["no_pitch"] += 1
        elif want == m["position"]:
            pos["agree"] += 1
        else:
            pos["differ"].append(
                {"id": m["id"], "box": m["box"], "position": m["position"], "pitch": want}
            )
    return {
        "page": str(folder),
        "curves_nearer_another_staff": curve_owners(symbols, layout),
        "labels": len(labels),
        "labels_without_ink": blank,
        "dark_pixels": int(dark.sum()),
        "dark_unlabelled": int(loose.sum()),
        "unlabelled_pieces": pieces,
        "noteheads": len(heads),
        "positions": pos,
    }


def curve_owners(symbols: dict, layout: dict) -> list:
    """Curves with a closed end that lies nearer to a notehead of another staff of its system
    than to every notehead of its own staff. A curve meets its notes on the side away from its
    bulge (an arc over the notes ends above them), so only noteheads on that side count."""
    idx = formats.LayoutIndex(layout)
    heads = {}
    for m in symbols["marks"]:
        if family(m["cls"]) == "notehead" and m["staff"] is not None:
            b = m["box"]
            heads.setdefault(m["staff"], []).append(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
    out = []
    for m in symbols["marks"]:
        if m["cls"] != "curve" or m["staff"] is None:
            continue
        system = idx.systems[idx.staff_system[m["staff"]]]
        pts = m["geometry"]["points"]
        over = pts[1][1] + pts[2][1] < pts[0][1] + pts[3][1]  # bulges upwards
        slack = idx.staves[m["staff"]]["staff_space"] / 2
        for side, p in (("left", pts[0]), ("right", pts[3])):
            if side in m["open"]:
                continue
            near = {
                st["id"]: min(
                    (
                        np.hypot(x - p[0], y - p[1])
                        for x, y in heads.get(st["id"], [])
                        if (y > p[1] - slack if over else y < p[1] + slack)
                    ),
                    default=np.inf,
                )
                for st in system["staves"]
            }
            best = min(near, key=near.get)
            if best != m["staff"] and near[best] < near[m["staff"]]:
                out.append({"id": m["id"], "side": side, "staff": m["staff"], "nearer": best})
    return out


def barline_box(b: dict, idx, y0: float, y1: float) -> list:
    """Box of one ink interval of a barline: its path (through the crossings, at each staff's
    middle line, vertical beyond the first and last) between y0 and y1, grown by half its
    width."""
    path = [
        (c["x"], geo.line_y(idx.staves[c["staff"]]["lines"][2], c["x"])) for c in b["crossings"]
    ]

    def x_at(y):
        if y <= path[0][1] or len(path) == 1:
            return path[0][0]
        for (xa, ya), (xb, yb) in zip(path, path[1:], strict=False):
            if y <= yb:
                return xa + (xb - xa) * (y - ya) / (yb - ya)
        return path[-1][0]

    xs = [x_at(y0), x_at(y1)] + [x for x, y in path if y0 < y < y1]
    return [min(xs) - b["width"] / 2, y0, max(xs) + b["width"] / 2, y1]


def _pieces(mask, min_size: int = 5) -> list:
    """Boxes and sizes of the 8-connected pieces of `mask` with more than `min_size` pixels."""
    seen = np.zeros_like(mask)
    out = []
    ys, xs = np.nonzero(mask)
    for y, x in zip(ys.tolist(), xs.tolist(), strict=True):
        if seen[y, x]:
            continue
        stack, pix = [(y, x)], []
        seen[y, x] = True
        while stack:
            cy, cx = stack.pop()
            pix.append((cy, cx))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = cy + dy, cx + dx
                    if (
                        0 <= ny < mask.shape[0]
                        and 0 <= nx < mask.shape[1]
                        and mask[ny, nx]
                        and not seen[ny, nx]
                    ):
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        if len(pix) >= min_size:
            py, px = zip(*pix, strict=True)
            out.append({"pixels": len(pix), "box": [min(px), min(py), max(px) + 1, max(py) + 1]})
    return sorted(out, key=lambda p: -p["pixels"])


def page_folders(folders) -> list:
    out = []
    for f in folders:
        f = Path(f)
        out += [p.parent for p in sorted(f.rglob(formats.FILE_NAMES["scorista-truth"]))]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folders", nargs="+", type=Path)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--workers", type=int, default=1)
    args = ap.parse_args(argv)
    with multiprocessing.Pool(args.workers) as pool:
        rows = pool.map(page_audit, page_folders(args.folders), chunksize=4)
    total = {
        "pages": len(rows),
        "labels": sum(r["labels"] for r in rows),
        "labels_without_ink": sum(len(r["labels_without_ink"]) for r in rows),
        "dark_pixels": sum(r["dark_pixels"] for r in rows),
        "dark_unlabelled": sum(r["dark_unlabelled"] for r in rows),
        "unlabelled_pieces": sum(len(r["unlabelled_pieces"]) for r in rows),
        "noteheads": sum(r["noteheads"] for r in rows),
        "positions_agree": sum(r["positions"]["agree"] for r in rows),
        "positions_differ": sum(len(r["positions"]["differ"]) for r in rows),
        "positions_without_pitch": sum(r["positions"]["no_pitch"] for r in rows),
        "curves_nearer_another_staff": sum(len(r["curves_nearer_another_staff"]) for r in rows),
    }
    print(json.dumps(total, indent=1))
    if args.json:
        args.json.write_text(json.dumps({"total": total, "pages": rows}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
