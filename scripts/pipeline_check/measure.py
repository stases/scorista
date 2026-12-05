"""Read time and accuracy of `scorista.pipeline.read_page` on a few validation pages.

Rendered pages (render_validation scores of m1-quartets-v2, clean, 30 px per staff space):
compared with their ground truth.
- staves found: a true staff is found when a predicted staff's middle line lies within half a
  staff space of its own at the true staff's centre;
- bars per staff row: the number of cells of the found staff equals the true number;
- barlines: true barline crossings (not the start line) with a predicted crossing on the same
  staff within half a staff space;
- marks: greedy one-to-one matching of same-class boxes with IoU >= 0.5; recall and
  precision; noteheads matched whose staff position is the true one.
Real pages (the two validation works only, through `scripts/scan_look/realguard.py`):
bars per staff row against the expected number of the page's MusicXML and the fixed set's
layout (`$SCORISTA_DATA/derived/real_check/layout/<page>.json`), rows matched by system and
part index when the page has 4 staves per system.

Writes the stage files of every page under OUT/pages/, OUT/results.json, and overlays of the
first OVERLAYS pages to --overlays.

    python scripts/pipeline_check/measure.py --layout-weights L.pt --reader-weights R.pt \
        --device cuda --out DIR --overlays DIR
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scan_look"))
import realguard  # noqa: E402

from scorista import formats  # noqa: E402
from scorista.formats import geometry as geo  # noqa: E402
from scorista.pipeline.layout import iou  # noqa: E402
from scorista.pipeline.read import Models, read_page  # noqa: E402

RENDERED = "rendered/m1-quartets-v2"
REAL = [
    ("Haydn_Op76No2", 2),
    ("Haydn_Op76No2", 9),
    ("Dvorak_Op51", 3),
    ("Dvorak_Op51", 12),
    ("Dvorak_Op51", 25),
]
N_RENDERED = 5
OVERLAYS = 6


def data_root() -> Path:
    if "SCORISTA_DATA" not in os.environ:
        sys.exit("export SCORISTA_DATA first")
    return Path(os.environ["SCORISTA_DATA"])


def rendered_pages(data: Path, split_file: Path) -> list[Path]:
    """Page 2 (no title block) of the first N_RENDERED validation scores that have one."""
    rows = csv.DictReader(split_file.open(), delimiter="\t")
    out = []
    for r in rows:
        if r["split"] != "render_validation":
            continue
        pages = sorted((data / RENDERED / r["score_id"]).glob("*/pages/0002"))
        if pages:
            out.append(pages[0])
        if len(out) == N_RENDERED:
            break
    return out


def staves_of(layout):
    return [st for s in layout["systems"] for st in s["staves"]]


def mid(st, x):
    return geo.line_y(st["lines"][2], x)


def match_staff(truth_st, pred):
    xa, xb = geo.staff_x_range(truth_st)
    x = (xa + xb) / 2
    best = min(pred, key=lambda p: abs(mid(p, x) - mid(truth_st, x)), default=None)
    if best is not None and abs(mid(best, x) - mid(truth_st, x)) < 0.5 * truth_st["staff_space"]:
        return best
    return None


def compare_rendered(truth_layout, truth_symbols, layout, symbols) -> dict:
    tidx, pidx = formats.LayoutIndex(truth_layout), formats.LayoutIndex(layout)
    pred = staves_of(layout)
    found = exact = 0
    bar_true = bar_hit = 0
    for st in staves_of(truth_layout):
        p = match_staff(st, pred)
        crossings = [
            c["x"]
            for s in truth_layout["systems"]
            for b in s["barlines"]
            if b["kind"] != "start"
            for c in b["crossings"]
            if c["staff"] == st["id"]
        ]
        bar_true += len(crossings)
        if p is None:
            continue
        found += 1
        exact += len(tidx.staff_cells[st["id"]]) == len(pidx.staff_cells.get(p["id"], []))
        mine = [
            c["x"]
            for s in layout["systems"]
            for b in s["barlines"]
            if b["kind"] != "start"
            for c in b["crossings"]
            if c["staff"] == p["id"]
        ]
        bar_hit += sum(any(abs(x - y) <= 0.5 * st["staff_space"] for y in mine) for x in crossings)
    used, matched, heads, heads_right = set(), 0, 0, 0
    for t in truth_symbols["marks"]:
        best, best_iou = None, 0.5
        for k, m in enumerate(symbols["marks"]):
            if k in used or m["cls"] != t["cls"]:
                continue
            v = iou(t["box"], m["box"])
            if v >= best_iou:
                best, best_iou = k, v
        if best is None:
            continue
        used.add(best)
        matched += 1
        if t["cls"].startswith("notehead"):
            heads += 1
            heads_right += symbols["marks"][best]["position"] == t["position"]
    n_true = len(truth_symbols["marks"])
    true_heads = sum(t["cls"].startswith("notehead") for t in truth_symbols["marks"])
    return {
        "staves_true": len(staves_of(truth_layout)),
        "staves_found": found,
        "staves_predicted": len(pred),
        "staff_rows_bars_exact": exact,
        "barlines_true": bar_true,
        "barlines_found": bar_hit,
        "marks_true": n_true,
        "marks_predicted": len(symbols["marks"]),
        "marks_matched": matched,
        "noteheads_true": true_heads,
        "noteheads_matched": heads,
        "noteheads_position_right": heads_right,
    }


def compare_real(name: str, data: Path, layout: dict) -> dict:
    fixed = json.loads((data / "derived/real_check/layout" / f"{name}.json").read_text())
    rows = fixed["rows"]
    out = {
        "rows": len(rows),
        "rows_compared": 0,
        "bars_exact_vs_musicxml": 0,
        "bars_exact_vs_fixed_set": 0,
        "rows_with_fixed_bars": 0,
    }
    systems = layout["systems"]
    if not rows or any(len(s["staves"]) != 4 for s in systems) or len(systems) * 4 != len(rows):
        out["note"] = (
            f"{len(systems)} systems with {[len(s['staves']) for s in systems]} "
            f"staves; the fixed set has {len(rows)} rows"
        )
        return out
    idx = formats.LayoutIndex(layout)
    for r in rows:
        st = systems[r["system"]]["staves"][r["part"]]
        n = len(idx.staff_cells[st["id"]])
        out["rows_compared"] += 1
        out["bars_exact_vs_musicxml"] += n == r["bars_expected"]
        if r["edges"] is not None:
            out["rows_with_fixed_bars"] += 1
            out["bars_exact_vs_fixed_set"] += n == len(r["edges"]) - 1
    return out


def overlay(image: Image.Image, layout: dict, symbols: dict, path: Path) -> None:
    """Staff lines blue, barlines red, cells green, marks purple (score >= 0.5) or orange,
    noteheads with their position; half size."""
    k = 0.5
    im = image.convert("RGB").resize((round(image.width * k), round(image.height * k)))
    d = ImageDraw.Draw(im)
    for s in layout["systems"]:
        for st in s["staves"]:
            for line in st["lines"]:
                d.line([(x * k, y * k) for x, y in line], fill=(40, 90, 230), width=1)
        for b in s["barlines"]:
            for c in b["crossings"]:
                st = next(t for t in s["staves"] if t["id"] == c["staff"])
                y0, y1 = geo.line_y(st["lines"][0], c["x"]), geo.line_y(st["lines"][4], c["x"])
                d.line(
                    [(c["x"] * k, y0 * k - 4), (c["x"] * k, y1 * k + 4)],
                    fill=(220, 30, 30),
                    width=3 if b["kind"] == "start" else 2,
                )
    idx = formats.LayoutIndex(layout)
    for c in layout["cells"]:
        x0, x1 = idx.cell_x_range(c["id"])
        st = idx.staves[c["staff"]]
        y0 = geo.line_y(st["lines"][0], x0) - 1.2 * st["staff_space"]
        y1 = geo.line_y(st["lines"][4], x0) + 1.2 * st["staff_space"]
        d.rectangle(
            [x0 * k + 3, y0 * k, max(x0 * k + 3, x1 * k - 3), y1 * k],
            outline=(30, 160, 60),
            width=1,
        )
    for m in symbols["marks"]:
        b = [v * k for v in m["box"]]
        col = (150, 40, 200) if m["score"] is None or m["score"] >= 0.5 else (240, 140, 0)
        d.rectangle(b, outline=col, width=1)
        if m["cls"].startswith("notehead"):
            d.text((b[2] + 1, b[1] - 3), str(m["position"]), fill=col)
    for t in layout["text_blocks"]:
        d.rectangle([v * k for v in t["box"]], outline=(120, 120, 120), width=1)
        d.text((t["box"][0] * k, t["box"][3] * k + 1), t["role"], fill=(90, 90, 90))
    im.save(path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--layout-weights", required=True)
    ap.add_argument("--reader-weights", required=True)
    ap.add_argument("--device", default=None)
    ap.add_argument("--threads", type=int, default=None)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--overlays", type=Path)
    ap.add_argument("--splits", type=Path, default=Path("splits/quartets.tsv"))
    args = ap.parse_args(argv)
    import torch

    if args.threads:
        torch.set_num_threads(args.threads)
    cuda = torch.cuda.is_available() and args.device != "cpu"
    data = data_root()
    t0 = time.time()
    models = Models(args.layout_weights, args.reader_weights, args.device)
    load_s = time.time() - t0
    real_manifest = realguard.manifest(data)
    jobs = [("rendered", p) for p in rendered_pages(data, args.splits)]
    jobs += [("real", real_manifest[key]) for key in REAL]
    results = []
    for n, (kind, src) in enumerate(jobs):
        if kind == "rendered":
            name = f"{src.parents[2].name}_p{src.name}"
            with Image.open(src / "page.png") as im:
                image = im.convert("L")
        else:
            name = f"{src.work}_p{src.page:03d}"
            image = realguard.read_real(
                src.full, real_manifest, lambda p: Image.open(p).convert("L")
            )
        if cuda:
            torch.cuda.synchronize()
        t = time.time()
        files = read_page(image, models, f"check/{name}", 1)
        if cuda:
            torch.cuda.synchronize()
        seconds = time.time() - t
        folder = args.out / "pages" / name
        folder.mkdir(parents=True, exist_ok=True)
        image.save(folder / "page.png")
        for fname, obj in files.items():
            formats.dump(obj, folder / fname)
        problems = formats.validate_page_set(folder)
        row = {
            "page": name,
            "kind": kind,
            "size": image.size,
            "seconds": round(seconds, 2),
            "valid": not problems,
            "problems": problems[:5],
            "staves": len(staves_of(files["layout.json"])),
            "marks": len(files["symbols.json"]["marks"]),
        }
        if kind == "rendered":
            row.update(
                compare_rendered(
                    formats.load(src / "layout.json"),
                    formats.load(src / "symbols.json"),
                    files["layout.json"],
                    files["symbols.json"],
                )
            )
        else:
            row.update(compare_real(name, data, files["layout.json"]))
        results.append(row)
        print(json.dumps(row), flush=True)
        if args.overlays is not None and n in (0, 1, 2, N_RENDERED, N_RENDERED + 2, N_RENDERED + 3):
            args.overlays.mkdir(parents=True, exist_ok=True)
            overlay(
                image, files["layout.json"], files["symbols.json"], args.overlays / f"{name}.png"
            )
    summary = {
        "device": args.device,
        "threads": torch.get_num_threads(),
        "load_seconds": round(load_s, 1),
    }
    for kind in ("rendered", "real"):
        rows = [r for r in results if r["kind"] == kind]
        summary[f"{kind}_seconds_median"] = statistics.median(r["seconds"] for r in rows)
        keys = [k for k, v in rows[0].items() if isinstance(v, int) and not isinstance(v, bool)]
        summary[kind] = {k: sum(r[k] for r in rows) for k in keys}
    print(json.dumps(summary), flush=True)
    (args.out / "results.json").write_text(
        json.dumps({"summary": summary, "pages": results}, indent=1)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
