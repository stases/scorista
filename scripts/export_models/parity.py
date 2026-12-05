"""Do the ONNX models read pages as the torch models do? 20 real and 20 rendered validation pages.

    python scripts/export_models/parity.py read --backend torch-cpu --layout L.pt --reader R.pt \
        --out ROOT [--threads N]
    python scripts/export_models/parity.py read --backend onnx-cpu --models DIR --out ROOT
    python scripts/export_models/parity.py read --backend torch-gpu --layout L.pt --reader R.pt \
        --out ROOT
    python scripts/export_models/parity.py compare --out ROOT

`read` runs the whole pipeline (`scorista.pipeline.read_page`, then assembly, the stitcher and
the MusicXML writer on the page alone, as scripts/pipeline_check/real_to_musicxml.py does) on
every page and writes ROOT/<backend>/<page>/: the stage files, events.json, page.musicxml,
layout_boxes.json (the layout model's boxes of every pass) and reader_on_ref.json (the reader's
detections on the staves of the torch-cpu run's layout, so that the readers can be compared on
the same strips; torch-cpu runs first). `compare` pairs onnx-cpu with torch-cpu and with
torch-gpu, and torch-gpu with torch-cpu, and writes ROOT/compare.json.

Real pages only through `scripts/scan_look/realguard.py` (the two validation works), 10 of each
work evenly spread; rendered pages from `rendered/m1-quartets-v2`, render_validation, 20 evenly
spread over all their pages.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

import scorista.infer  # noqa: F401  before onnxruntime: turns its telemetry off

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[0] / "scan_look"))
import realguard  # noqa: E402

from scorista import formats  # noqa: E402

PAIRS = (("torch-cpu", "onnx-cpu"), ("torch-gpu", "onnx-cpu"), ("torch-cpu", "torch-gpu"))
PER_WORK, RENDERED = 10, 20


def data() -> Path:
    return Path(os.environ["SCORISTA_DATA"])


def spread(items: list, n: int) -> list:
    if len(items) < n:
        raise ValueError(f"{len(items)} items, {n} wanted")
    return [items[i] for i in np.linspace(0, len(items) - 1, n).round().astype(int)]


def pages() -> list[tuple[str, str, int | None, object]]:
    """(name, page id, page number, opener) of the 40 pages."""
    from scorista.eval.round_trip import score_variants

    out = []
    real = realguard.manifest(data())
    for work in sorted(realguard.ALLOWED.values()):
        keys = sorted(k for k, p in real.items() if p.work == work and p.xml is not None)
        for key in spread(keys, PER_WORK):
            p = real[key]
            name = f"{p.work}_p{p.page:03d}"
            out.append(
                (
                    name,
                    f"real/{name}",
                    p.page,
                    lambda p=p: realguard.read_real(
                        p.full, real, lambda f: Image.open(f).convert("L")
                    ),
                )
            )
    variants, _ = score_variants(data() / "rendered" / "m1-quartets-v2", "render_validation", None)
    rendered = sorted(
        page for v in variants for page in (v / "pages").iterdir() if (page / "page.png").exists()
    )
    for page in spread(rendered, RENDERED):
        meta = formats.load(page / "page.json")
        out.append(
            (
                f"{page.parents[1].parent.name}_{page.parents[1].name}_{page.name}",
                meta["id"],
                meta["page_number"],
                lambda page=page: Image.open(page / "page.png").convert("L"),
            )
        )
    return out


class Recording:
    """The models, with the layout model's boxes of every call kept."""

    def __init__(self, models):
        self.models, self.names, self.calls = models, models.names, []

    def detect_layout(self, gray, space=None):
        boxes, used = self.models.detect_layout(gray, space=space)
        self.calls.append({"space": used, "boxes": boxes})
        return boxes, used

    def read(self, gray, staves):
        return self.models.read(gray, staves)


def read(args) -> None:
    from scorista import infer
    from scorista.pipeline.edit import reassemble, rescore
    from scorista.pipeline.read import Models, detect_staves, read_page

    if args.backend.startswith("onnx"):
        models = infer.load(args.models, threads=args.threads, provider="cpu")
    else:
        if args.threads:
            import torch

            torch.set_num_threads(args.threads)
        models = Models(args.layout, args.reader, "cuda" if args.backend == "torch-gpu" else "cpu")
    out_root = args.out / (args.name or args.backend)
    timing = {}
    for name, page_id, number, open_page in pages():
        out = out_root / name
        out.mkdir(parents=True, exist_ok=True)
        gray = open_page()
        rec = Recording(models)
        t = time.perf_counter()
        files = read_page(gray, rec, page_id, number)
        timing[name] = round(time.perf_counter() - t, 3)
        for fname, obj in files.items():
            formats.dump(obj, out / fname)
        (out / "layout_boxes.json").write_text(json.dumps(rec.calls))
        ref = args.out / "torch-cpu" / name / "layout.json"
        if ref.exists():
            layout = formats.load(ref)
            staves = [st["id"] for s in layout["systems"] for st in s["staves"]]
            dets = detect_staves(gray, layout, staves, models)
            (out / "reader_on_ref.json").write_text(json.dumps(dets))
        try:
            events, _ = reassemble(files["layout.json"], files["symbols.json"], None, set())
            _, xml = rescore([(files["layout.json"], events, None, files["symbols.json"])])
            (out / "events.json").write_text(json.dumps(events, sort_keys=True))
        except Exception as e:  # compared as a failed page
            xml = f"failed: {type(e).__name__}: {e}"
        (out / "page.musicxml").write_text(xml)
        print(name, timing[name], flush=True)
    (out_root / "timing.json").write_text(json.dumps(timing, indent=1) + "\n")


def compare(args) -> None:
    from scorista.eval import compare_musicxml
    from scorista.infer.compare import match

    result = {}
    pairs = [tuple(p.split(":")) for p in args.pairs] if args.pairs else PAIRS
    for a, b in pairs:
        if not (args.out / a).is_dir() or not (args.out / b).is_dir():
            continue
        rows = []
        for page in sorted(d.name for d in (args.out / a).iterdir() if d.is_dir()):
            pa, pb = args.out / a / page, args.out / b / page
            la, lb = (json.loads((p / "layout_boxes.json").read_text()) for p in (pa, pb))
            row = {
                "page": page,
                "passes": [len(la), len(lb)],
                "layout": match(la[-1]["boxes"], lb[-1]["boxes"]),
                "layout_json_same": strip(formats.load(pa / "layout.json"))
                == strip(formats.load(pb / "layout.json")),
                "marks": match(*(formats.load(p / "symbols.json")["marks"] for p in (pa, pb))),
                "reader_same_strips": match(
                    *(json.loads((p / "reader_on_ref.json").read_text()) for p in (pa, pb))
                ),
            }
            ea, eb = ((p / "events.json") for p in (pa, pb))
            row["events_same"] = ea.exists() and eb.exists() and ea.read_text() == eb.read_text()
            xa, xb = ((p / "page.musicxml").read_text() for p in (pa, pb))
            row["musicxml_same"] = xml_same(xa, xb)
            row["failed"] = [n for n, x in ((a, xa), (b, xb)) if failed(x)]
            if not row["musicxml_same"] and not row["failed"]:
                rep = compare_musicxml(xa, xb)
                row["musicxml"] = {
                    "notes_f1": round(rep["notes"]["f1"], 4),
                    "bars_exact": rep["bars"]["exact"],
                    "bars": rep["bars"]["expected"],
                    "kinds": dict(Counter(m["kind"] for m in rep["mismatches"])),
                }
            rows.append(row)
        result[f"{a} vs {b}"] = {"summary": summarize(rows), "pages": rows}
        print(f"{a} vs {b}:", json.dumps(result[f"{a} vs {b}"]["summary"], indent=1), flush=True)
    name = "-".join(["compare", *(p.replace(":", "_") for p in args.pairs or [])]) + ".json"
    (args.out / name).write_text(json.dumps(result, indent=1) + "\n")


def failed(xml: str) -> bool:
    """A page whose assembly, stitching or writing failed (`read` writes the error instead)."""
    return xml.startswith("failed")


def xml_same(a: str, b: str) -> bool:
    """Both sides wrote MusicXML and it is the same: two failures are not a match."""
    return not failed(a) and not failed(b) and a == b


def strip(layout: dict) -> dict:
    """layout.json without who made it."""
    return {k: v for k, v in layout.items() if k not in ("producer",)}


def summarize(rows: list[dict]) -> dict:
    def worst(key, field):
        r = max(rows, key=lambda r: r[key][field])
        return {"value": r[key][field], "page": r["page"]}

    out = {"pages": len(rows)}
    for key in ("layout", "marks", "reader_same_strips"):
        out[key] = {
            "ref": sum(r[key]["ref"] for r in rows),
            "got": sum(r[key]["got"] for r in rows),
            "unpaired": sum(len(r[key]["only_ref"]) + len(r[key]["only_got"]) for r in rows),
            "pages_with_unpaired": sum(
                bool(r[key]["only_ref"] or r[key]["only_got"]) for r in rows
            ),
            "worst_box": worst(key, "box"),
            "worst_score": worst(key, "score"),
        }
    out["second_pass_differs"] = sum(r["passes"][0] != r["passes"][1] for r in rows)
    out["layout_json_same"] = sum(r["layout_json_same"] for r in rows)
    out["events_same"] = sum(r["events_same"] for r in rows)
    out["musicxml_same"] = sum(r["musicxml_same"] for r in rows)
    out["failed"] = [(r["page"], r["failed"]) for r in rows if r["failed"]]
    diff = [r for r in rows if "musicxml" in r]
    out["musicxml_differing"] = [
        {"page": r["page"], **{k: r["musicxml"][k] for k in ("notes_f1", "bars_exact", "bars")}}
        for r in sorted(diff, key=lambda r: r["musicxml"]["notes_f1"])
    ]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="step", required=True)
    r = sub.add_parser("read")
    r.add_argument("--backend", required=True, choices=("torch-cpu", "torch-gpu", "onnx-cpu"))
    r.add_argument("--layout", type=Path)
    r.add_argument("--reader", type=Path)
    r.add_argument("--models", type=Path)
    r.add_argument("--threads", type=int)
    r.add_argument("--name", help="folder name of the run under OUT (default: the backend)")
    r.add_argument("--out", required=True, type=Path)
    c = sub.add_parser("compare")
    c.add_argument("--out", required=True, type=Path)
    c.add_argument("--pairs", nargs="*", help="reference:other run names (default: PAIRS)")
    args = ap.parse_args(argv)
    read(args) if args.step == "read" else compare(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
