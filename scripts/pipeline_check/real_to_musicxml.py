"""Real validation pages, each alone, from the scan to MusicXML, compared with the page's
LEGATO MusicXML (the two validation works only, through `scripts/scan_look/realguard.py`).

1. `read` (one GPU): the whole pipeline (`scorista.pipeline.read_page`) on each page; the
   stage files go to OUT/<page>/.
2. `compare` (CPU): assembly and checks, then the stitcher and the MusicXML writer on the page
   as a document of one page (`scorista.pipeline.edit.reassemble`, `rescore`); the result is
   compared with the page's MusicXML by `scorista.eval.compare_musicxml`. Writes
   OUT/<page>/page.musicxml, OUT/report.json (per page and in total) and prints a summary.

A page starts in the middle of the piece: clef and key are printed at every system start and
are read from there; the time signature is printed only where it starts or changes, so a page
whose first system shows none has no meter but the bar lengths assembly infers. Parts are
paired in order (the four staves of each system, top to bottom) by the comparison.

    python scripts/pipeline_check/real_to_musicxml.py read --layout-weights L \
        --reader-weights R --out OUT
    python scripts/pipeline_check/real_to_musicxml.py read --models DIR --out OUT
    python scripts/pipeline_check/real_to_musicxml.py compare --out OUT
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scan_look"))
import realguard  # noqa: E402

from scorista import formats  # noqa: E402


def manifest():
    return realguard.manifest(Path(os.environ["SCORISTA_DATA"]))


def name_of(p) -> str:
    return f"{p.work}_p{p.page:03d}"


def read(args) -> None:
    from PIL import Image

    from scorista.pipeline.read import Models, load_models, read_page

    if args.models:
        models = load_models(args.models)
    else:
        models = Models(args.layout_weights, args.reader_weights)
    pages = manifest()
    for key in sorted(pages):
        p = pages[key]
        if p.xml is None:
            continue
        out = args.out / name_of(p)
        if (out / "symbols.json").exists():
            continue
        image = realguard.read_real(p.full, pages, lambda f: Image.open(f).convert("L"))
        files = read_page(image, models, f"real/{name_of(p)}", p.page)
        out.mkdir(parents=True, exist_ok=True)
        for fname, obj in files.items():
            formats.dump(obj, out / fname)
        print(out, flush=True)


def compare(args) -> None:
    from scorista.eval import compare_musicxml
    from scorista.pipeline.edit import reassemble, rescore

    pages = {name_of(p): p for p in manifest().values()}
    rows, kinds = [], Counter()
    totals = Counter()
    for folder in sorted(d for d in args.out.iterdir() if (d / "symbols.json").exists()):
        p = pages[folder.name]
        layout = formats.load(folder / "layout.json")
        symbols = formats.load(folder / "symbols.json")
        row = {"page": folder.name, "staves": sum(len(s["staves"]) for s in layout["systems"])}
        try:
            events, _ = reassemble(layout, symbols, None, set())
            _, xml = rescore([(layout, events, None, symbols)])
        except Exception as e:  # scored as an empty page
            row["failed"] = f"{type(e).__name__}: {e}"
            xml = ""
        (folder / "page.musicxml").write_text(xml)
        xml_path = realguard.read_real(p.xml, manifest(), Path)
        rep = compare_musicxml(xml_path, xml, single_page=args.single_page)
        row.update(
            notes=rep["notes"],
            bars=rep["bars"],
            kinds=dict(Counter(m["kind"] for m in rep["mismatches"])),
        )
        kinds.update(row["kinds"])
        for k in ("found", "expected", "got"):
            totals[f"notes {k}"] += rep["notes"][k]
        totals["bars expected"] += rep["bars"]["expected"]
        totals["bars exact"] += rep["bars"]["exact"]
        rows.append(row)
        print(
            folder.name,
            round(rep["notes"]["f1"], 3),
            rep["bars"]["exact"],
            "/",
            rep["bars"]["expected"],
            flush=True,
        )
    precision = totals["notes found"] / max(totals["notes got"], 1)
    recall = totals["notes found"] / max(totals["notes expected"], 1)
    summary = {
        "pages": len(rows),
        "notes": {
            "precision": precision,
            "recall": recall,
            "f1": 2 * precision * recall / max(precision + recall, 1e-9),
            **{k.split()[1]: v for k, v in totals.items() if k.startswith("notes")},
        },
        "bars": {"expected": totals["bars expected"], "exact": totals["bars exact"]},
        "kinds": dict(kinds.most_common()),
        "worst": [r["page"] for r in sorted(rows, key=lambda r: r["notes"]["f1"])[:5]],
        "best": [r["page"] for r in sorted(rows, key=lambda r: -r["notes"]["f1"])[:5]],
        "failed": [r["page"] for r in rows if "failed" in r],
    }
    name = "report-single-page.json" if args.single_page else "report.json"
    (args.out / name).write_text(json.dumps({"summary": summary, "pages": rows}, indent=1))
    print(json.dumps(summary, indent=1))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="step", required=True)
    r = sub.add_parser("read")
    r.add_argument("--layout-weights")
    r.add_argument("--reader-weights")
    r.add_argument("--models", type=Path, help="a models folder (scorista.pipeline.load_models)")
    r.add_argument("--out", required=True, type=Path)
    c = sub.add_parser("compare")
    c.add_argument("--out", required=True, type=Path)
    c.add_argument(
        "--single-page",
        action="store_true",
        help="compare_musicxml's single_page option (a first-bar meter on one side only is not "
        "counted); writes report-single-page.json",
    )
    args = ap.parse_args(argv)
    weights = args.step == "read" and args.layout_weights and args.reader_weights
    if args.step == "read" and not args.models and not weights:
        ap.error("read: give --models, or --layout-weights and --reader-weights")
    read(args) if args.step == "read" else compare(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
