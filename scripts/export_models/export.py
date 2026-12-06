"""Snapshots of the reader's training run, and the two models as a models folder for the app.

    python scripts/export_models/export.py snapshot [--run reader-v2/reader-v2-a]
    python scripts/export_models/export.py export --layout L.pt --reader R.pt --out DIR
    python scripts/export_models/export.py publish --models DIR
    python scripts/export_models/export.py all [--run reader-v2/reader-v2-a] [--layout L.pt] \
        [--publish]

`snapshot` copies the run's `weights/best.pt` and `weights/last.pt` once each (never reading
the live files again) to `$SCORISTA_DATA/weights/<run>/../snapshots/` as
`<run name>-e<epochs>-<best|last>.pt`, where <epochs> is the number of finished epochs read
from the copy (from `train_results` for a finished run, whose checkpoints say epoch -1), and
chooses one: the newer, unless it is worse than the other on the run's own validation
(mAP50-95 or mAP50 of `train_metrics`), then the other.

`export` writes DIR (refused when it exists) with `layout.onnx`, `reader.onnx` and
`manifest.json` (`scorista.infer`): Ultralytics' ONNX export in FP32 of the one-to-many head
that the torch path runs (both checkpoints say their head is not end-to-end), any image size
and batch; NMS is done in `scorista.infer.decode`. The Ultralytics metadata are cut down to what
`scorista.infer` reads (no paths, no dates), the files are searched for private strings, and the
raw outputs are compared with the torch model on CPU on the fixture page before the manifest is
written.

`publish` commits the folder's three files to the orphan branch `models` of the repository (from
a worktree of its own, never a source branch) and pushes it: the copy the app's build fetches.

`all` is `snapshot` and `export` of the chosen snapshot with the layout model into
`$SCORISTA_DATA/models/layout-v1-<snapshot>/`, and with `--publish` also `publish`.
jobs/export_models.sbatch runs it.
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

import scorista.infer  # noqa: F401  before onnxruntime: turns its telemetry off

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_PAGE = ROOT / "tests/data/fixtures/trio/pages/0001/page.png"
LAYOUT = "weights/layout-v1/layout-pages-v1-inked-yolo26s-best.pt"
RUN = "reader-v2/reader-v2-a"
KEEP_META = ("names", "stride", "task", "end2end", "imgsz", "version")
TRACE = {"layout": (1280, 960), "reader": (416, 1280)}  # export trace sizes (h, w)
OPSET = 18  # the pinned exporter's own choice, stated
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
    chosen, why = choose(*taken)
    print(f"chosen: {chosen['path'].name} ({why})", flush=True)
    return {**chosen, "why": why, "run": run}


def choose(best: dict, last: dict) -> tuple[dict, str]:
    """The newer snapshot unless it is worse on a validation metric of METRICS; and why."""
    newer, older = (last, best) if last["epochs"] >= best["epochs"] else (best, last)
    worse = [k for k in METRICS if newer.get(k, -1) < older.get(k, -1)]
    if worse:
        return older, f"the newer ({newer['epochs']} epochs) is worse on {', '.join(worse)}"
    if newer["epochs"] == older["epochs"]:
        return newer, "both are the same epoch"
    return newer, f"the newer ({newer['epochs']} epochs) is not worse on {', '.join(METRICS)}"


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


def expected_classes(kind: str) -> list[str]:
    """The class names in index order from the repository, independent of the checkpoint:
    `scorista.layout.labels.CLASSES` and `src/scorista/reader/classes_v2.json`."""
    if kind == "layout":
        from scorista.layout.labels import CLASSES

        return list(CLASSES)
    table = json.loads((ROOT / "src/scorista/reader/classes_v2.json").read_text())
    return [c["name"] for c in table["classes"]]


def check_classes(kind: str, names: list[str]) -> None:
    if names != expected_classes(kind):
        raise ValueError(
            f"{kind}: the checkpoint's class names or their order differ from the repository's"
        )


def export_onnx(local: Path, kind: str, work: Path) -> tuple[Path, dict]:
    """The checkpoint `local` (a copy in `work`, the only file read) as ONNX in `work`, with its
    metadata cut down; (file, model facts)."""
    import onnx
    from ultralytics import YOLO

    model = YOLO(str(local))
    if getattr(model.model, "end2end", False):
        raise ValueError(f"{kind}: an end-to-end head; scorista.infer decodes the one-to-many head")
    names = [model.names[i] for i in range(len(model.names))]
    check_classes(kind, names)
    from scorista.layout.predict import MAX_DET as LAYOUT_DET
    from scorista.reader.predict import MAX_DET as READER_DET

    out = model.export(
        format="onnx",
        imgsz=TRACE[kind],
        dynamic=True,
        nms=None,  # the one-to-many head's raw output; NMS in scorista.infer.decode
        max_det=LAYOUT_DET if kind == "layout" else READER_DET,
        simplify=True,
        opset=OPSET,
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
    # onnxslim's shape annotations of intermediate values vary from run to run (2,033 or 2,199
    # entries for the same checkpoint) while nodes and weights do not; ONNX Runtime infers them
    # itself, so they go and two exports of one checkpoint give the same bytes.
    del m.graph.value_info[:]
    if meta["end2end"] != "False":
        raise ValueError(f"{kind}: the export has an end-to-end head")
    final = work / f"{kind}.onnx"
    onnx.save(m, final)
    ckpt = load_ckpt(local)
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


def raw_diff(ref, got, score_min: float) -> dict:
    """Largest differences of two raw one-to-many outputs (batch, 4 + classes, anchors): the
    scores of every anchor and class, and the boxes of every anchor that either side scores
    above `score_min`. Non-finite values or different shapes raise."""
    import numpy as np

    if ref.shape != got.shape:
        raise ValueError(f"shapes {ref.shape} and {got.shape}")
    if not (np.isfinite(ref).all() and np.isfinite(got).all()):
        raise ValueError("non-finite values in the outputs")
    keep = (ref[:, 4:].max(axis=1) > score_min) | (got[:, 4:].max(axis=1) > score_min)
    boxes_ref, boxes_got = (np.moveaxis(o[:, :4], 1, 2)[keep] for o in (ref, got))
    return {
        "anchors": int(keep.sum()),
        "box": float(np.abs(boxes_ref - boxes_got).max(initial=0)),
        "score": float(np.abs(ref[:, 4:] - got[:, 4:]).max(initial=0)),
    }


def check_raw(folder: Path, layout_pt: Path, reader_pt: Path) -> dict:
    """Torch (CPU, FP32) against the ONNX files (CPU provider) on the fixture page: the layout
    model's boxes after decoding, paired both ways, and the reader's raw output on the first
    windows of the page's strips (`raw_diff`). Raises beyond RAW."""
    import numpy as np
    import torch
    from PIL import Image

    from scorista import infer
    from scorista.infer.compare import match
    from scorista.layout.predict import LayoutModel
    from scorista.pipeline.read import to_reader_staff
    from scorista.reader import predict as rp
    from scorista.reader.deepscores_strips import windows

    onnx_models = infer.load(folder, provider="cpu")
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
    out["reader"] = raw_diff(ref, got, rp.SCORE_MIN)
    if out["reader"]["box"] > RAW["box"] or out["reader"]["score"] > RAW["score"]:
        raise ValueError(f"reader: ONNX differs from torch: {out['reader']}")
    return out


def versions() -> dict:
    import onnxruntime
    import torch
    import ultralytics

    return {
        "ultralytics": ultralytics.__version__,
        "torch": torch.__version__.split("+")[0],
        "onnxruntime": onnxruntime.__version__,
    }


def export(layout_pt: Path, reader_pt: Path, out: Path, chosen: dict | None = None) -> Path:
    """The models folder `out` from the two checkpoints, each copied once into a work folder
    and read only from there (a live run may replace the original meanwhile)."""
    from scorista.infer import FORMAT, MANIFEST, input_spec, sha256

    if out.exists():
        raise FileExistsError(f"{out} exists; a models folder is never replaced")
    setup_ultralytics()
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f".{out.name}.", dir=out.parent))
    v = versions()
    manifest = {"format": FORMAT}
    local = {}
    for kind, pt in (("layout", layout_pt), ("reader", reader_pt)):
        local[kind] = work / f"{kind}-source.pt"
        shutil.copyfile(pt, local[kind])  # the only read of the checkpoint
        f, facts = export_onnx(local[kind], kind, work)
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
                "checkpoint_sha256": sha256(local[kind]),
                "run": facts["run"],
                "epochs": facts["epochs"],
                "commit": commit(),
                "ultralytics": v["ultralytics"],
                "torch": v["torch"],
                "onnx_opset": facts["opset"],
            },
        }
        if kind == "reader" and chosen:
            manifest[kind]["source"]["chosen"] = chosen["why"]
    manifest["built"] = datetime.date.today().isoformat()
    manifest["onnxruntime"] = v["onnxruntime"]
    (work / MANIFEST).write_text(json.dumps(manifest, indent=1) + "\n")
    raw = check_raw(work, local["layout"], local["reader"])
    print("raw outputs, torch CPU FP32 against ONNX Runtime CPU:", json.dumps(raw), flush=True)
    for p in work.iterdir():
        if p.name not in ("layout.onnx", "reader.onnx", MANIFEST):
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    os.replace(work, out)
    for p in sorted(out.iterdir()):
        print(f"{p}: {p.stat().st_size / 1e6:.1f} MB", flush=True)
    return out


def identity(remote: str) -> dict:
    """Author and committer of a models commit: no person's name and no host name, the
    repository owner's GitHub no-reply address (from the remote's URL)."""
    match = re.search(r"github\.com[:/]([^/]+)/", remote)
    if not match:
        raise ValueError(f"no GitHub owner in the remote {remote!r}")
    email = f"{match.group(1)}@users.noreply.github.com"
    return {
        f"GIT_{role}_{key}": value
        for role in ("AUTHOR", "COMMITTER")
        for key, value in (("NAME", "scorista models"), ("EMAIL", email))
    }


def publish(folder: Path) -> None:
    """Commit the models folder's three files to the orphan branch `models` (the copy the app's
    build fetches) from a worktree of its own, so that no source branch gets binary files, and
    push it."""
    from scorista.infer import MANIFEST, read_manifest

    manifest = read_manifest(folder)
    files = [MANIFEST, manifest["layout"]["file"], manifest["reader"]["file"]]
    for f in files:
        if (folder / f).stat().st_size >= 100 * 10**6:
            raise ValueError(f"{f}: GitHub refuses files of 100 MB or more")
    git = ["git", "-C", str(ROOT)]
    have = (
        subprocess.run(
            [*git, "fetch", "origin", "models:refs/remotes/origin/models"], capture_output=True
        ).returncode
        == 0
    )  # FETCH_HEAD belongs to this worktree, not to the one made below
    work = Path(tempfile.mkdtemp(prefix="models-branch-"))
    subprocess.run([*git, "worktree", "add", "--detach", str(work)], check=True)
    try:
        g = ["git", "-C", str(work)]
        if have:
            subprocess.run([*g, "checkout", "-q", "-B", "models", "origin/models"], check=True)
        else:
            subprocess.run([*g, "checkout", "-q", "--orphan", "models"], check=True)
            subprocess.run([*g, "rm", "-rf", "-q", "."], check=True)
        for f in files:
            shutil.copyfile(folder / f, work / f)
        subprocess.run([*g, "add", *files], check=True)
        if subprocess.run([*g, "diff", "--cached", "--quiet"]).returncode == 0:
            print("the models branch already holds these files", flush=True)
            return
        message = (
            f"Models: {manifest['layout']['name']} and {manifest['reader']['name']} "
            f"(ONNX, manifest format {manifest['format']})"
        )
        who = identity(
            subprocess.run(
                [*git, "remote", "get-url", "origin"], capture_output=True, text=True, check=True
            ).stdout.strip()
        )
        subprocess.run([*g, "commit", "-q", "-m", message], check=True, env={**os.environ, **who})
        subprocess.run([*g, "push", "origin", "models"], check=True)
        print(subprocess.run([*g, "log", "--oneline", "-1"], capture_output=True, text=True).stdout)
    finally:
        subprocess.run([*git, "worktree", "remove", "--force", str(work)], check=True)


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
    a.add_argument("--publish", action="store_true", help="then publish it (step publish)")
    p = sub.add_parser("publish")
    p.add_argument("--models", required=True, type=Path)
    args = ap.parse_args(argv)
    if args.step == "snapshot":
        snapshot(args.run)
    elif args.step == "export":
        export(args.layout, args.reader, args.out)
    elif args.step == "publish":
        publish(args.models)
    else:
        chosen = snapshot(args.run)
        layout = args.layout or data_root() / LAYOUT
        name = re.sub(r"-(best|last)$", "", chosen["path"].stem)
        out = export(layout, chosen["path"], data_root() / "models" / f"layout-v1-{name}", chosen)
        if args.publish:
            publish(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
