"""Run a detector checkpoint over one split and report what it confuses, misses and invents.

    python -m scorista.reader.diagnose --data <label-set folder> --weights <checkpoint.pt>
        [--split val] [--wandb-run-name <name>]

Strips are run at native resolution as in training (`scorista.reader.train.eval_inference`),
and predictions are matched to the references as described in `scorista.reader.confusions`.
With --wandb-run-name the lists are also logged as tables to a new W&B run of job type
`diagnose`; the run's files live in `$SCORISTA_DATA/runs/diagnose/<name>/`.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from scorista.reader.confusions import (
    IOU_MIN,
    SCORE_MIN,
    Counts,
    match_image,
    most_missed,
    most_spurious,
    overall,
    top_confusions,
)
from scorista.reader.train import (
    IMGSZ,
    SAMPLE_SCORE_MIN,
    WANDB_ENTITY,
    WANDB_PROJECT,
    data_root,
    eval_inference,
    git_commit,
    label_path,
    read_labels,
    setup_environment,
)

BATCH = 16  # strips per inference batch


def load_spec(label_dir: Path) -> tuple[dict, dict[int, str]]:
    import yaml

    spec = yaml.safe_load((label_dir / "data.yaml").read_text())
    names = spec["names"]
    names = (
        dict(enumerate(names)) if isinstance(names, list) else {int(k): v for k, v in names.items()}
    )
    return spec, names


def run_checkpoint(weights: Path, image_dir: Path, meta) -> tuple[Counts, list, int]:
    """Counts over all strips of `image_dir`, notehead results (positions set) and strip count."""
    import numpy as np
    import torch
    from PIL import Image
    from ultralytics import YOLO
    from ultralytics.cfg import DEFAULT_CFG

    from scorista.reader.train_positions import match_strip

    model = YOLO(str(weights)).model
    model.to("cuda" if torch.cuda.is_available() else "cpu")
    end2end = getattr(model, "end2end", False)
    max_det = DEFAULT_CFG.max_det  # training leaves it at the Ultralytics default

    paths = sorted(p for p in image_dir.iterdir() if p.suffix.lower() in {".png", ".jpg"})
    counts, notehead_results = Counts(), []
    for start in range(0, len(paths), BATCH):
        batch = paths[start : start + BATCH]
        images = [np.asarray(Image.open(p).convert("RGB")) for p in batch]
        for p, im in zip(batch, images, strict=True):
            if max(im.shape[:2]) > IMGSZ:
                raise ValueError(f"{p} is larger than the training size {IMGSZ}")
        dets = eval_inference(model, images, end2end, max_det)
        for p, im, d in zip(batch, images, dets, strict=True):
            refs = read_labels(label_path(p), im.shape[1], im.shape[0])
            ref_boxes, ref_classes = [b for _, b in refs], [c for c, _ in refs]
            pred = (d[:, :4].tolist(), d[:, 5].astype(int).tolist(), d[:, 4].tolist())
            match_image(ref_boxes, ref_classes, *pred, counts)
            if meta is not None:
                notehead_results += match_strip(ref_boxes, ref_classes, *pred, meta)
    return counts, notehead_results, len(paths)


def diagnostics_lines(counts: Counts, names: dict[int, str], notehead_results) -> list[str]:
    """Group scores and position bands from `scorista.reader.diagnostics`, when it exists.

    The per-class counts come from the class-agnostic matching of `confusions` (a true positive
    is a match of the right class), not from Ultralytics' per-class matching as in training.
    """
    try:
        from scorista.reader.diagnostics import class_groups, group_scores, position_bands
    except ImportError:
        return ["(scorista.reader.diagnostics is not available: no group scores or bands)"]
    n = max(names) + 1
    tp = [counts.matched[c, c] for c in range(n)]
    fp = [counts.predictions[c] - tp[c] for c in range(n)]
    fn = [counts.references[c] - tp[c] for c in range(n)]
    lines = ["Symbol groups (pooled precision, recall, F1, references):"]
    for g, s in group_scores(tp, fp, fn, class_groups(names)).items():
        lines.append(
            f"  {g}: {_pct(s['precision'])} {_pct(s['recall'])} {_pct(s['F1'])} {s['instances']}"
        )
    if notehead_results:
        lines += ["", "Notehead position accuracy by band (correct / references):"]
        for b, (ok, total) in position_bands(notehead_results).items():
            lines.append(f"  {b}: {ok} / {total} ({_pct(ok / total if total else math.nan)})")
    return lines


def _pct(x: float) -> str:
    return "  n/a" if math.isnan(x) else f"{100 * x:5.1f}%"


def format_report(counts: Counts, names: dict[int, str], header: str, extra: list[str]) -> str:
    o = overall(counts)
    lines = [
        header,
        f"IoU >= {IOU_MIN}, score >= {SCORE_MIN}; {o['references']} references, "
        f"{o['predictions']} predictions, {o['true_positives']} right-class matches",
        f"precision {_pct(o['precision'])}   recall {_pct(o['recall'])}   F1 {_pct(o['F1'])}",
        "",
        "Top confusions (true -> predicted, count, share of the true class):",
    ]
    lines += [
        f"  {names[r['true']]} -> {names[r['predicted']]}: {r['count']} ({_pct(r['share'])})"
        for r in top_confusions(counts)
    ] or ["  none"]
    lines += ["", "Most missed (count, share of the class's references):"]
    lines += [
        f"  {names[r['class']]}: {r['count']} ({_pct(r['share'])})" for r in most_missed(counts)
    ] or ["  none"]
    lines += ["", "Most spurious (count, share of the class's predictions):"]
    lines += [
        f"  {names[r['class']]}: {r['count']} ({_pct(r['share'])})" for r in most_spurious(counts)
    ] or ["  none"]
    if extra:
        lines += ["", *extra]
    return "\n".join(lines)


def wandb_tables(counts: Counts, names: dict[int, str]) -> dict:
    """{"val/top_confusions", "val/most_missed", "val/most_spurious": wandb.Table}."""
    import wandb

    confusions = wandb.Table(columns=["true", "predicted", "count", "share_of_true"])
    for r in top_confusions(counts):
        confusions.add_data(names[r["true"]], names[r["predicted"]], r["count"], r["share"])
    missed = wandb.Table(columns=["class", "missed", "share_of_references"])
    for r in most_missed(counts):
        missed.add_data(names[r["class"]], r["count"], r["share"])
    spurious = wandb.Table(columns=["class", "spurious", "share_of_predictions"])
    for r in most_spurious(counts):
        spurious.add_data(names[r["class"]], r["count"], r["share"])
    return {
        "val/top_confusions": confusions,
        "val/most_missed": missed,
        "val/most_spurious": spurious,
    }


def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--data", required=True, type=Path, help="label-set folder with data.yaml")
    ap.add_argument("--weights", required=True, type=Path)
    ap.add_argument("--split", default="val")
    ap.add_argument("--wandb-run-name", default=None, help="log to a new W&B run of this name")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if SCORE_MIN < SAMPLE_SCORE_MIN:
        raise ValueError("eval_inference drops predictions below SAMPLE_SCORE_MIN")
    label_dir, weights = args.data.resolve(), args.weights.resolve()
    run_dir = data_root() / "runs" / "diagnose" / (args.wandb_run_name or "local")
    setup_environment(run_dir)  # before importing Ultralytics and W&B

    spec, names = load_spec(label_dir)
    meta = None
    if (label_dir / "meta.json").exists():
        from scorista.reader.train_positions import load_meta

        meta = load_meta(label_dir / "meta.json")
    counts, notehead_results, n_strips = run_checkpoint(weights, label_dir / spec[args.split], meta)

    header = f"{weights} on {label_dir.name}/{args.split} ({n_strips} strips)"
    print(format_report(counts, names, header, diagnostics_lines(counts, names, notehead_results)))

    if args.wandb_run_name:
        import wandb

        run = wandb.init(
            entity=WANDB_ENTITY,
            project=WANDB_PROJECT,
            name=args.wandb_run_name,
            job_type="diagnose",
            dir=str(run_dir / "wandb"),
            config={
                "weights": str(weights),
                "dataset": str(label_dir),
                "split": args.split,
                "num_strips": n_strips,
                "iou_min": IOU_MIN,
                "score_min": SCORE_MIN,
                "git_commit": git_commit(),
            },
        )
        run.log(wandb_tables(counts, names))
        run.summary.update({f"val/{k}": v for k, v in overall(counts).items()})
        print(f"W&B run: {run.url}")
        run.finish()


if __name__ == "__main__":
    main()
