"""Snapshots of the reader's training run, and the two models as a models folder for the app.

    python scripts/export_models/export.py snapshot [--run reader-v2/reader-v2-a]
    python scripts/export_models/export.py export --layout L.pt --reader R.pt --out DIR
    python scripts/export_models/export.py all [--run reader-v2/reader-v2-a] [--layout L.pt]

`snapshot` copies the run's `weights/best.pt` and `weights/last.pt` once each (never reading
the live files again) to `$SCORISTA_DATA/weights/<run>/../snapshots/` as
`<run name>-e<epochs>-<best|last>.pt`, where <epochs> is the number of finished epochs read
from the copy (from `train_results` for a finished run, whose checkpoints say epoch -1), and
chooses one: the newer, unless it is worse than the other on the run's own validation
(mAP50-95 or mAP50 of `train_metrics`), then the other.

`export` writes DIR (refused when it exists) with `layout.onnx`, `reader.onnx` and
`manifest.json` (`scorista.infer`): Ultralytics' ONNX export in FP32, the layout model with its
one-to-one head (no NMS, top `MAX_DET` boxes, any page size), the reader with its one-to-many
head (NMS in `scorista.infer.decode`, any batch). The Ultralytics metadata are cut down to what
`scorista.infer` reads (no paths, no dates), the files are searched for private strings, and the
raw outputs are compared with the torch model on CPU on the fixture page before the manifest is
written.

`all` is `snapshot` and `export` of the chosen snapshot with the layout model into
`$SCORISTA_DATA/models/layout-v1-<snapshot>/`. jobs/export_models.sbatch runs it.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_PAGE = ROOT / "tests/data/fixtures/trio/pages/0001/page.png"
LAYOUT = "weights/layout-v1/layout-pages-v1-inked-yolo26s-best.pt"
RUN = "reader-v2/reader-v2-a"
KEEP_META = ("names", "stride", "task", "end2end", "imgsz", "version")
TRACE = {"layout": (1280, 960), "reader": (416, 1280)}  # export trace sizes (h, w)
RAW = {"box": 0.05, "score": 1e-3}  # px, score: raw torch fp32 vs ONNX Runtime outputs
METRICS = ("metrics/mAP50-95(B)", "metrics/mAP50(B)")


def data_root() -> Path:
    root = os.environ.get("SCORISTA_DATA")
    if not root:
        sys.exit("export SCORISTA_DATA first")
    return Path(root)


def setup_ultralytics() -> None:
    settings = data_root() / "weights" / "ultralytics" / "settings"
    settings.mkdir(parents=True, exist_ok=True)
    os.environ["YOLO_CONFIG_DIR"] = str(settings)
    os.environ["MPLCONFIGDIR"] = str(settings / "matplotlib")


def rel(path: Path) -> str:
    """A data path as it may be recorded: relative to $SCORISTA_DATA."""
    return str(Path(path).resolve().relative_to(data_root().resolve()))


# ---------------------------------------------------------------- snapshots


def load_ckpt(path: Path) -> dict:
    from ultralytics.utils.patches import torch_load

    return torch_load(path, map_location="cpu")


def finished_epochs(ckpt: dict) -> int:
    """Epochs finished when the checkpoint was written. A stripped checkpoint (epoch -1) is
    found by its validation metrics among the rows of its `train_results`."""
    if ckpt.get("epoch", -1) >= 0:
        return ckpt["epoch"] + 1
    results, metrics = ckpt.get("train_results") or {}, ckpt.get("train_metrics") or {}
    keys = [k for k in metrics if k in results and k.startswith(("metrics/", "val/"))]
    if not keys:
        raise ValueError("checkpoint has neither an epoch nor results to find it in")
    rows = [
        i
        for i in range(len(results["epoch"]))
        if all(round(float(results[k][i]), 5) == round(float(metrics[k]), 5) for k in keys)
    ]
    if len(rows) != 1:
        raise ValueError(f"checkpoint metrics match {len(rows)} result rows, not one")
    return int(results["epoch"][rows[0]])


def snapshot(run: str) -> dict:
    """Copy best.pt and last.pt of the run and choose one (module docstring)."""
    from scorista.infer import sha256

    run_dir = data_root() / "runs" / run
    dest = data_root() / "weights" / Path(run).parent / "snapshots"
    dest.mkdir(parents=True, exist_ok=True)
    taken = []
    for kind in ("best", "last"):
        tmp = dest / f".{Path(run).name}-{kind}.copying-{os.getpid()}"
        shutil.copyfile(run_dir / "weights" / f"{kind}.pt", tmp)  # the only read of the live file
        ckpt = load_ckpt(tmp)
        epochs = finished_epochs(ckpt)
        final = dest / f"{Path(run).name}-e{epochs:03d}-{kind}.pt"
        digest = sha256(tmp)
        if final.exists() and sha256(final) != digest:
            tmp.unlink()
            raise FileExistsError(f"{final} exists with other content")
        os.replace(tmp, final)
        metrics = ckpt.get("train_metrics") or {}
        taken.append(
            {
                "kind": kind,
                "path": final,
                "epochs": epochs,
                "sha256": digest,
                "finished_run": ckpt.get("epoch", -1) < 0,
                **{k: round(float(metrics[k]), 5) for k in METRICS if k in metrics},
            }
        )
        scores = ", ".join(f"{k} {taken[-1].get(k)}" for k in METRICS)
        print(f"{kind}.pt -> {final.name}: {epochs} epochs, {scores}", flush=True)
    best, last = taken
    newer, older = (last, best) if last["epochs"] >= best["epochs"] else (best, last)
    worse = [k for k in METRICS if newer.get(k, -1) < older.get(k, -1)]
    chosen = older if worse else newer
    why = (
        f"the newer ({newer['epochs']} epochs) is worse on {', '.join(worse)}"
        if worse
        else "both are the same epoch"
        if newer["epochs"] == older["epochs"]
        else f"the newer ({newer['epochs']} epochs) is not worse on {', '.join(METRICS)}"
    )
    print(f"chosen: {chosen['path'].name} ({why})", flush=True)
    return {**chosen, "why": why, "run": run}


# ---------------------------------------------------------------- export


def commit() -> str:
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=no"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return head + ("+uncommitted" if dirty else "")


def export_onnx(pt: Path, kind: str, work: Path) -> tuple[Path, dict]:
    """The checkpoint as ONNX in `work`, with its metadata cut down; (file, model facts)."""
    import onnx
    from ultralytics import YOLO

    copy = work / f"{kind}.pt"
    shutil.copyfile(pt, copy)
    model = YOLO(str(copy))
    if kind == "layout" and not getattr(model.model, "end2end", False):
        raise ValueError(f"{pt}: the layout model has no one-to-one head; the torch path runs NMS")
    from scorista.layout.predict import MAX_DET as LAYOUT_DET
    from scorista.reader.predict import MAX_DET as READER_DET

    out = model.export(
        format="onnx",
        imgsz=TRACE[kind],
        dynamic=True,
        nms=False if kind == "layout" else None,  # False: one-to-one head; None: raw output
        max_det=LAYOUT_DET if kind == "layout" else READER_DET,
        simplify=True,
        half=False,
        batch=1,
        device="cpu",
    )
    m = onnx.load(out)
    meta = {p.key: p.value for p in m.metadata_props}
    del m.metadata_props[:]
    for k in KEEP_META:
        entry = m.metadata_props.add()
        entry.key, entry.value = k, meta[k]
    m.doc_string = ""
    if kind == "layout" and meta["end2end"] != "True":
        raise ValueError("layout export lost its one-to-one head")
    if kind == "reader" and meta["end2end"] != "False":
        raise ValueError("reader export kept the one-to-one head")
    final = work / f"{kind}.onnx"
    onnx.save(m, final)
    ckpt = load_ckpt(pt)
    names = [model.names[i] for i in range(len(model.names))]
    facts = {
        "classes": names,
        "epochs": finished_epochs(ckpt),
        "run": (ckpt.get("train_args") or {}).get("name"),
        "opset": m.opset_import[0].version,
    }
    return final, facts


def private_strings(path: Path) -> list[str]:
    """Paths, the user's name and host names found in a file's bytes."""
    data = path.read_bytes()
    words = {"/nvmestore", "/home/", "ivi-", os.environ.get("USER") or "/home/"}
    return sorted(w for w in words if w.encode() in data)


def check_raw(folder: Path, layout_pt: Path, reader_pt: Path) -> dict:
    """Torch (CPU, FP32) against the ONNX files on the fixture page: the layout model's boxes
    after decoding (its top-k order may swap near-equal scores), and the reader's raw output on
    the first batch of the page's strip windows, anchor by anchor. Raises beyond RAW."""
    import numpy as np
    import torch
    from PIL import Image

    from scorista import infer
    from scorista.infer.compare import match
    from scorista.layout.predict import LayoutModel
    from scorista.pipeline.read import to_reader_staff
    from scorista.reader import predict as rp
    from scorista.reader.deepscores_strips import windows

    onnx_models = infer.load(folder)
    gray = Image.open(FIXTURE_PAGE).convert("L")
    m = match(LayoutModel(layout_pt, "cpu").detect(gray)[0], onnx_models.detect_layout(gray)[0])
    out = {"layout": m}
    if m["only_ref"] or m["only_got"] or m["box"] > 1 or m["score"] > RAW["score"] + 1e-4:
        raise ValueError(f"layout: ONNX differs from torch: {m}")

    layout = json.loads((FIXTURE_PAGE.parent / "layout.json").read_text())
    crops = []
    for st in (st for s in layout["systems"] for st in s["staves"]):
        strip = rp.strip_of(to_reader_staff(st))
        full = np.asarray(rp.cut_strip(gray, strip))
        crops += [full[:, o : o + w] for o, w in windows(strip.width)]
    batch, _ = rp.window_batch(crops[: rp.BATCH])
    x = infer.to_input(batch)
    with torch.no_grad():
        ref = rp.Reader(reader_pt, "cpu").model(torch.from_numpy(x))[0].numpy()
    (got,) = onnx_models.reader.run(None, {"images": x})
    keep = ref[:, 4:].max(axis=1) > rp.SCORE_MIN  # (batch, anchors)
    ref, got = np.moveaxis(ref, 1, 2)[keep], np.moveaxis(got, 1, 2)[keep]
    out["reader"] = {
        "anchors": int(len(ref)),
        "box": float(np.abs(ref[:, :4] - got[:, :4]).max(initial=0)),
        "score": float(np.abs(ref[:, 4:] - got[:, 4:]).max(initial=0)),
    }
    if out["reader"]["box"] > RAW["box"] or out["reader"]["score"] > RAW["score"]:
        raise ValueError(f"reader: ONNX differs from torch: {out['reader']}")
    return out


def export(layout_pt: Path, reader_pt: Path, out: Path, chosen: dict | None = None) -> Path:
    import onnxruntime
    import torch
    import ultralytics

    from scorista.infer import FORMAT, MANIFEST, input_spec, sha256

    if out.exists():
        raise FileExistsError(f"{out} exists; a models folder is never replaced")
    setup_ultralytics()
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f".{out.name}.", dir=out.parent))
    manifest = {"format": FORMAT}
    for kind, pt in (("layout", layout_pt), ("reader", reader_pt)):
        f, facts = export_onnx(pt, kind, work)
        found = private_strings(f)
        if found:
            raise ValueError(f"{f.name} holds private strings: {found}")
        stem = Path(pt).stem
        manifest[kind] = {
            "file": f.name,
            "name": stem,
            "version": f"{facts['run'] or stem} after {facts['epochs']} epochs",
            "sha256": sha256(f),
            "input": input_spec(kind),
            "classes": facts["classes"],
            "source": {
                "checkpoint": rel(pt),
                "checkpoint_sha256": sha256(pt),
                "run": facts["run"],
                "epochs": facts["epochs"],
                "commit": commit(),
                "ultralytics": ultralytics.__version__,
                "torch": torch.__version__.split("+")[0],
                "onnx_opset": facts["opset"],
            },
        }
        if kind == "reader" and chosen:
            manifest[kind]["source"]["chosen"] = chosen["why"]
        for p in work.glob(f"{kind}.pt"):
            p.unlink()
    manifest["built"] = datetime.date.today().isoformat()
    manifest["onnxruntime"] = onnxruntime.__version__
    (work / MANIFEST).write_text(json.dumps(manifest, indent=1) + "\n")
    raw = check_raw(work, layout_pt, reader_pt)
    print("raw outputs, torch CPU FP32 against ONNX Runtime CPU:", json.dumps(raw), flush=True)
    for p in work.iterdir():
        if p.name not in ("layout.onnx", "reader.onnx", MANIFEST):
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    os.replace(work, out)
    for p in sorted(out.iterdir()):
        print(f"{p}: {p.stat().st_size / 1e6:.1f} MB", flush=True)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="step", required=True)
    s = sub.add_parser("snapshot")
    s.add_argument("--run", default=RUN)
    e = sub.add_parser("export")
    e.add_argument("--layout", required=True, type=Path)
    e.add_argument("--reader", required=True, type=Path)
    e.add_argument("--out", required=True, type=Path)
    a = sub.add_parser("all")
    a.add_argument("--run", default=RUN)
    a.add_argument("--layout", type=Path, default=None)
    args = ap.parse_args(argv)
    if args.step == "snapshot":
        snapshot(args.run)
    elif args.step == "export":
        export(args.layout, args.reader, args.out)
    else:
        chosen = snapshot(args.run)
        layout = args.layout or data_root() / LAYOUT
        name = re.sub(r"-(best|last)$", "", chosen["path"].stem)
        export(layout, chosen["path"], data_root() / "models" / f"layout-v1-{name}", chosen)
    return 0


if __name__ == "__main__":
    sys.exit(main())
