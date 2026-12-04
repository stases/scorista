"""Run a detector checkpoint over one split and report what it confuses, misses and invents.

    python -m scorista.reader.diagnose --data <label-set folder> --weights <checkpoint.pt>
        [--split val] [--workers 3] [--wandb-run-name <name>]

The detections are those of the training validator (`StripValidator` of
`scorista.reader.train`, run standalone): the same strip dataset with centred padding to one
fixed shape, the one-to-many head, class-aware multi-label NMS at IoU 0.7 above confidence
0.001, at most 300 detections per strip. Of these, detections with score >= 0.25 are matched to
the references as described in `scorista.reader.confusions`. The checkpoint must carry exactly
the dataset's class names. With --wandb-run-name the lists are also logged as tables to a new
W&B run of job type `diagnose`; its files live in `$SCORISTA_DATA/runs/diagnose/<name>/`.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from scorista.reader.confusions import (
    IOU_MIN,
    SCORE_MIN,
    Counts,
    most_missed,
    most_spurious,
    overall,
    top_confusions,
)
from scorista.reader.train import (
    IMGSZ,
    WANDB_ENTITY,
    WANDB_PROJECT,
    confusion_tables,
    data_root,
    git_commit,
    read_names,
    setup_environment,
)

BATCH = 16  # strips per validation batch (the padded shape is fixed, so it does not matter)

WHAT_THIS_MEASURES = [
    "What this report measures, and how it differs from the training validation (main/ in W&B):",
    "  Same detections as the training validation, but only those with score >= "
    f"{SCORE_MIN}, matched to references regardless of class",
    f"  (greedy by descending score, IoU >= {IOU_MIN}, each reference at most once); counts "
    "are pooled over all symbols (micro averages).",
    "  A detection of the wrong class is a confusion here; there it is a false positive of its "
    "class and a miss of the true one.",
    "  The training validation matches within each class, sweeps all confidences above 0.001 "
    "for AP and reports class means of",
    "  precision and recall at the one confidence that maximises the mean-class F1, so its "
    "numbers differ from these.",
    "  Weights run in fp32 here; training validation runs the EMA under fp16 autocast.",
]


def load_spec(label_dir: Path) -> tuple[dict, dict[int, str]]:
    import yaml

    spec = yaml.safe_load((label_dir / "data.yaml").read_text())
    return spec, read_names(spec)


def check_names(model_names, data_names: dict[int, str], meta=None) -> None:
    """Raise ValueError unless the checkpoint, data.yaml and meta.json name the same classes."""
    model_names = {int(k): v for k, v in dict(model_names).items()}
    if model_names != data_names:
        diff = sorted(
            (k, model_names.get(k), data_names.get(k))
            for k in set(model_names) | set(data_names)
            if model_names.get(k) != data_names.get(k)
        )
        raise ValueError(
            f"checkpoint and dataset name {len(diff)} classes differently "
            f"(id, checkpoint, dataset): {diff[:10]}"
        )
    if meta is not None and {k: m.name for k, m in meta.items()} != data_names:
        raise ValueError("meta.json and data.yaml name the classes differently")


def checkpoint_names(weights: Path) -> dict:
    from ultralytics.utils.patches import torch_load

    ckpt = torch_load(weights, map_location="cpu")
    return dict((ckpt.get("ema") or ckpt.get("model")).names)


def run_checkpoint(weights: Path, data_yaml: Path, split: str, meta, workers: int, save_dir: Path):
    """The training validator, standalone, over one split: (its stats, confusion counts,
    notehead results, number of strips)."""
    from scorista.reader.train import strip_classes

    _, StripValidator, _, _ = strip_classes()
    args = dict(
        model=str(weights),
        data=str(data_yaml),
        split=split,
        task="detect",
        mode="val",
        imgsz=IMGSZ,
        batch=BATCH,
        rect=True,
        workers=workers,
        plots=False,
        save_json=False,
        verbose=False,
    )
    validator = StripValidator(args=args, save_dir=save_dir)
    validator.notehead_meta = meta
    stats = validator()
    return stats, validator.confusion_counts, validator.notehead_results, validator.seen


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


def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--data", required=True, type=Path, help="label-set folder with data.yaml")
    ap.add_argument("--weights", required=True, type=Path)
    ap.add_argument("--split", default="val")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--wandb-run-name", default=None, help="log to a new W&B run of this name")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    label_dir, weights = args.data.resolve(), args.weights.resolve()
    run_dir = data_root() / "runs" / "diagnose" / (args.wandb_run_name or "local")
    setup_environment(run_dir)  # before importing Ultralytics and W&B

    import yaml

    spec, names = load_spec(label_dir)
    meta = None
    if (label_dir / "meta.json").exists():
        from scorista.reader.train_positions import load_meta

        meta = load_meta(label_dir / "meta.json")
    try:
        check_names(checkpoint_names(weights), names, meta)
    except ValueError as e:
        raise SystemExit(f"{weights} does not belong to {label_dir}: {e}") from None
    data_yaml = run_dir / "data.yaml"
    data_yaml.write_text(yaml.safe_dump({**spec, "path": str(label_dir)}, sort_keys=False))
    stats, counts, notehead_results, n_strips = run_checkpoint(
        weights, data_yaml, args.split, meta, args.workers, run_dir / "val"
    )

    header = f"{weights} on {label_dir.name}/{args.split} ({n_strips} strips)"
    context = [
        "Training validator on the same detections: "
        + ", ".join(
            f"{k.removeprefix('metrics/').removesuffix('(B)')} {v:.4f}"
            for k, v in stats.items()
            if k.startswith("metrics/")
        ),
        "",
        *WHAT_THIS_MEASURES,
        "",
        *diagnostics_lines(counts, names, notehead_results),
    ]
    print(format_report(counts, names, header, context))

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
                "detections": "training validator (StripValidator), standalone, fp32",
                "git_commit": git_commit(),
            },
        )
        run.log(confusion_tables(counts, names))
        run.summary.update({f"val/{k}": v for k, v in overall(counts).items()})
        print(f"W&B run: {run.url}")
        run.finish()


if __name__ == "__main__":
    main()
