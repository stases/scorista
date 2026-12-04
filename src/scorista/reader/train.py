"""Fine-tune a YOLO26 detector on one strip label set, logging to Weights & Biases.

    python -m scorista.reader.train --data <label-set folder> --run-name <name>
        [--model yolo26s.pt] [--epochs N] [--batch B] [--max-steps N]

The label-set folder is `classes/` or `positions/` of a strip dataset (layout in the converter's
`REPORT.json` next to it). The run lives in `$SCORISTA_DATA/runs/first-reader/<run-name>/`;
starting again with the same run name resumes from `weights/last.pt` and continues the same
W&B run. A "step" is one training batch (with batch >= 64 also one optimizer step).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import signal
import subprocess
import sys
import time
from collections import deque
from copy import copy
from pathlib import Path

from scorista.reader.diagnostics import (
    PER_CLASS_COLUMNS,
    class_counts,
    class_groups,
    group_scores,
    per_class_rows,
    position_bands,
)

WANDB_ENTITY = "ai_ecg"
WANDB_PROJECT = "scorista"
LOG_EVERY = 50  # steps between scalar logs
SAMPLE_EVERY = 1000  # steps between sample-image logs
N_SAMPLES = 6  # fixed strips per split in the sample logs
SAMPLE_SEED = 0
SAMPLE_SCORE_MIN = 0.25
PAD_VALUE = 114  # Ultralytics' letterbox grey

# Notation-safe augmentation: no flips, no mosaic/mixup/cutmix/copy-paste, small affine jitter
# (rotation, translation, scale) and brightness/contrast through the HSV value gain only.
AUGMENT = dict(
    fliplr=0.0,
    flipud=0.0,
    mosaic=0.0,
    close_mosaic=0,
    mixup=0.0,
    cutmix=0.0,
    copy_paste=0.0,
    degrees=1.0,
    translate=0.05,
    scale=0.1,
    shear=0.0,
    perspective=0.0,
    hsv_h=0.0,
    hsv_s=0.0,
    hsv_v=0.2,
    multi_scale=0.0,
)
IMGSZ = 1280
DEFAULT_BATCH = 64
DEFAULT_EPOCHS = 100


def data_root() -> Path:
    root = os.environ.get("SCORISTA_DATA")
    if not root:
        sys.exit("export SCORISTA_DATA first")
    return Path(root)


def setup_environment(run_dir: Path) -> Path:
    """Point Ultralytics, W&B and matplotlib at folders under $SCORISTA_DATA (before importing)."""
    ul_dir = data_root() / "weights" / "ultralytics"
    (ul_dir / "settings").mkdir(parents=True, exist_ok=True)
    os.environ["YOLO_CONFIG_DIR"] = str(ul_dir / "settings")
    os.environ["MPLCONFIGDIR"] = str(ul_dir / "settings" / "matplotlib")
    wandb_dir = run_dir / "wandb"
    wandb_dir.mkdir(parents=True, exist_ok=True)
    for var, sub in (
        ("WANDB_DIR", ""),
        ("WANDB_CACHE_DIR", "cache"),
        ("WANDB_DATA_DIR", "data"),
        ("WANDB_ARTIFACT_DIR", "artifacts"),
        ("WANDB_CONFIG_DIR", "config"),
    ):
        os.environ[var] = str(wandb_dir / sub)
    return ul_dir


# ---------------------------------------------------------------------------------------------
# Strips: native resolution, one fixed batch shape


def strip_classes():
    """Dataset, validator and trainer subclasses (defined here so importing needs no torch)."""
    import numpy as np
    from ultralytics.data.dataset import YOLODataset
    from ultralytics.models.yolo.detect import DetectionTrainer, DetectionValidator
    from ultralytics.utils import LOGGER
    from ultralytics.utils.metrics import smooth
    from ultralytics.utils.torch_utils import unwrap_model

    from scorista.reader.train_positions import match_strip

    class StripDataset(YOLODataset):
        """Strips at native resolution, all padded to one batch shape.

        Ultralytics resizes every image so that its long side equals imgsz, which would upscale
        strips narrower than 1280 px and change the staff-space scale. Here images are never
        resized (wider than imgsz is an error), and every batch has the same shape (the largest
        strip rounded up to the stride, 416 x 1280 for 400 x 1280 strips), so `rect=True` keeps
        shuffling and the affine augmentation works in that shape.
        """

        def set_rectangle(self):
            hw = np.array([x.pop("shape") for x in self.labels])
            h, w = (np.ceil(hw.max(0) / self.stride) * self.stride).astype(int)
            if max(h, w) > self.imgsz:
                raise ValueError(f"strips up to {hw.max(0)} px do not fit imgsz {self.imgsz}")
            self.batch_shapes = np.array([[h, w]])
            self.batch = np.zeros(len(self.labels), dtype=int)

        def load_image(self, i, rect_mode=True, resize_short=False):
            im = self._load_source(i)
            if im.ndim == 2:
                im = im[..., None]
            h0, w0 = im.shape[:2]
            if max(h0, w0) > self.imgsz:
                raise ValueError(f"{self.im_files[i]} is {w0}x{h0}, larger than imgsz {self.imgsz}")
            return im, (h0, w0), (h0, w0)

    class StripValidator(DetectionValidator):
        """Also scores noteheads for the positions label set (see train_positions) and keeps
        per-class counts (see diagnostics)."""

        notehead_meta = None  # {class id: ClassInfo}, set by the logger for the positions set

        def init_metrics(self, model):
            super().init_metrics(model)
            self.notehead_results = []
            self.class_counts = None

        def get_stats(self):
            stats = self.metrics.stats
            raw = {k: np.concatenate(stats[k], 0) for k in ("tp", "conf", "pred_cls", "target_cls")}
            out = super().get_stats()
            # Per-class true positives, false positives and false negatives under the rule of
            # Ultralytics' per-class precision and recall: same-class match at IoU 0.5, at the
            # one confidence that maximises the smoothed class-mean F1 curve.
            box = self.metrics.box
            i = smooth(box.f1_curve.mean(0), 0.1).argmax() if len(box.ap_class_index) else 0
            self.class_counts = class_counts(
                raw["tp"][:, 0].tolist(),
                raw["conf"].tolist(),
                raw["pred_cls"].astype(int).tolist(),
                raw["target_cls"].astype(int).tolist(),
                float(box.px[i]),
                len(self.names),
            )
            return out

        def update_metrics(self, preds, batch):
            super().update_metrics(preds, batch)
            if self.notehead_meta is None:
                return
            for si, pred in enumerate(preds):
                pbatch = self._prepare_batch(si, batch)  # boxes in the same (padded) frame as preds
                self.notehead_results += match_strip(
                    pbatch["bboxes"].tolist(),
                    pbatch["cls"].int().tolist(),
                    pred["bboxes"].tolist(),
                    pred["cls"].int().tolist(),
                    pred["conf"].tolist(),
                    self.notehead_meta,
                )

    class StripTrainer(DetectionTrainer):
        stopped_early = (
            False  # set when max-steps or a requeue signal stops the run; keeps it resumable
        )

        def check_resume(self, overrides):
            super().check_resume(overrides)
            if self.resume and "epochs" in overrides:  # Ultralytics ignores epochs on resume
                self.args.epochs = overrides["epochs"]

        def build_dataset(self, img_path, mode="train", batch=None):
            return StripDataset(
                img_path=img_path,
                imgsz=self.args.imgsz,
                batch_size=batch,
                augment=mode == "train",
                hyp=self.args,
                rect=True,
                cache=self.args.cache or None,
                single_cls=False,
                stride=max(int(unwrap_model(self.model).stride.max()), 32),
                pad=0.0,
                prefix=f"{mode}: ",
                task=self.args.task,
                classes=self.args.classes,
                data=self.data,
                fraction=self.args.fraction if mode == "train" else 1.0,
            )

        def get_validator(self):
            return StripValidator(
                self.test_loader,
                save_dir=self.save_dir,
                args=copy(self.args),
                _callbacks=self.callbacks,
            )

        def final_eval(self):
            if (
                self.stopped_early
            ):  # final_eval strips the optimizer from last.pt: skip to keep resuming
                LOGGER.info(
                    "Stopped early: last.pt keeps its optimizer state, no final validation."
                )
                return
            super().final_eval()

    return StripDataset, StripValidator, StripTrainer


# ---------------------------------------------------------------------------------------------
# Sample strips and inference


def read_labels(label_file: Path, w: int, h: int) -> list[tuple[int, list[float]]]:
    """YOLO label file -> [(class, [x1, y1, x2, y2] in pixels)]."""
    out = []
    if label_file.exists():
        for line in label_file.read_text().split("\n"):
            if line.strip():
                c, cx, cy, bw, bh = line.split()[:5]
                cx, cy, bw, bh = float(cx) * w, float(cy) * h, float(bw) * w, float(bh) * h
                out.append((int(c), [cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2]))
    return out


def label_path(image: Path) -> Path:
    parts = list(image.parts)
    i = len(parts) - 1 - parts[::-1].index("images")
    parts[i] = "labels"
    return Path(*parts).with_suffix(".txt")


def choose_samples(image_dir: Path, n: int = N_SAMPLES, seed: int = SAMPLE_SEED) -> list[Path]:
    """n strips drawn with a fixed seed from the quarter with the most labelled symbols."""
    images = sorted(p for p in image_dir.iterdir() if p.suffix.lower() in {".png", ".jpg"})
    counts = []
    for p in images:
        lf = label_path(p)
        counts.append(lf.read_text().count("\n") if lf.exists() else 0)
    order = sorted(range(len(images)), key=lambda i: (-counts[i], images[i].name))
    pool = sorted(order[: max(n, len(images) // 4)])
    return [images[i] for i in sorted(random.Random(seed).sample(pool, min(n, len(pool))))]


def eval_inference(model, images, end2end: bool, max_det: int):
    """Detections (score >= SAMPLE_SCORE_MIN) of `model` in eval mode on RGB uint8 strips.

    The strips are padded at the bottom/right to one stride-aligned shape, so the boxes are in
    each strip's own pixel frame. Every module's training flag is restored afterwards.
    """
    import numpy as np
    import torch
    from ultralytics.utils.nms import non_max_suppression

    stride = max(int(model.stride.max()), 32)
    h = max(im.shape[0] for im in images)
    w = max(im.shape[1] for im in images)
    h, w = math.ceil(h / stride) * stride, math.ceil(w / stride) * stride
    batch = np.full((len(images), h, w, 3), PAD_VALUE, dtype=np.uint8)
    for k, im in enumerate(images):
        batch[k, : im.shape[0], : im.shape[1]] = im
    device = next(model.parameters()).device
    x = torch.from_numpy(batch).to(device).permute(0, 3, 1, 2).float() / 255

    flags = [m.training for m in model.modules()]
    model.eval()
    try:
        with torch.no_grad(), torch.autocast(device.type, enabled=device.type == "cuda"):
            preds = model(x)
        out = non_max_suppression(preds, SAMPLE_SCORE_MIN, 0.7, max_det=max_det, end2end=end2end)
    finally:
        for m, f in zip(model.modules(), flags, strict=True):
            m.training = f
    return [o.float().cpu().numpy() for o in out]  # rows: x1 y1 x2 y2 score class


def training_flags(module) -> list[bool]:
    return [m.training for m in module.modules()]


# ---------------------------------------------------------------------------------------------
# W&B logging from Ultralytics callbacks


class WandbLogger:
    def __init__(
        self, run, names: dict[int, str], groups, meta, state_file: Path, state: dict, samples
    ):
        self.run = run
        self.names = names
        self.groups = groups  # {class id: symbol group}
        self.meta = meta  # notehead metadata for the positions set, else None
        self.state_file = state_file
        self.state = state
        self.step = state.get("global_step", 0)
        self.samples = samples  # {"val": [paths], "train": [paths]}
        self.max_steps = None
        self.stop_requested = False
        self.loss_window: deque = deque(maxlen=LOG_EVERY)
        self.window_images = 0
        self.window_time = 0.0
        self.t_last = None

    def log(self, data: dict):
        self.run.log({"trainer/global_step": self.step, **data})

    def save_state(self):
        self.state["global_step"] = self.step
        self.state_file.write_text(json.dumps(self.state, indent=2))

    # --- callbacks -------------------------------------------------------------------------

    def on_pretrain_routine_end(self, trainer):
        trainer.validator.notehead_meta = self.meta

    def on_train_start(self, trainer):
        if self.step == 0:
            self.log_samples(trainer, with_predictions=False)

    def on_train_epoch_start(self, trainer):
        self.t_last = time.perf_counter()  # time per step excludes validation and saving

    def on_train_batch_end(self, trainer):
        import torch

        now = time.perf_counter()
        self.window_time += now - self.t_last
        self.t_last = now
        self.window_images += trainer.batch_size
        self.step += 1
        self.loss_window.append({k: v.detach() for k, v in trainer.loss_items.items()})

        if self.step % LOG_EVERY == 0:
            terms = {
                k: torch.stack([d[k] for d in self.loss_window]).mean().item()
                for k in self.loss_window[0]
            }
            dev = trainer.device
            # Loss terms as Ultralytics reports them (for YOLO26 those of the one-to-one head),
            # each averaged over the last 50 steps; main/train_loss is their sum.
            data = {
                "main/train_loss": sum(terms.values()),
                **{f"train/{k}": v for k, v in terms.items()},
                "train/lr": trainer.optimizer.param_groups[0]["lr"],
                "train/images_per_second": self.window_images / self.window_time,
                "train/seconds_per_100_steps": 100 * self.window_time / LOG_EVERY,
                "train/epoch": trainer.epoch,
            }
            if dev.type == "cuda":
                data["train/gpu_mem_reserved_gb"] = torch.cuda.memory_reserved(dev) / 2**30
                data["train/gpu_mem_peak_gb"] = torch.cuda.max_memory_reserved(dev) / 2**30
            self.log(data)
            self.window_images, self.window_time = 0, 0.0

        if self.step % SAMPLE_EVERY == 0:
            before = training_flags(trainer.model)
            self.log_samples(trainer, with_predictions=True)
            assert training_flags(trainer.model) == before, (
                "sample inference changed training flags"
            )
            self.t_last = time.perf_counter()

        if (self.max_steps and self.step >= self.max_steps) or self.stop_requested:
            trainer.stop = True
            trainer.stopped_early = True

    def on_model_save(self, trainer):
        self.save_state()

    def on_fit_epoch_end(self, trainer):
        if trainer.epoch >= trainer.epochs or not trainer.metrics:  # final_eval's best.pt pass
            if trainer.metrics:
                self.run.summary.update(
                    {f"best/{k}": v for k, v in self.val_scalars(trainer).items()}
                )
            return
        if not any(k.startswith("metrics/") for k in trainer.metrics):
            return
        self.log(
            {**self.val_scalars(trainer), **self.group_scalars(trainer), **self.val_tables(trainer)}
        )

    # --- pieces ----------------------------------------------------------------------------

    def val_scalars(self, trainer) -> dict:
        m = trainer.metrics
        p, r = m["metrics/precision(B)"], m["metrics/recall(B)"]
        # Ultralytics reports mean precision and recall over classes at the single confidence
        # that maximises the class-mean F1 curve (smoothed), so F1 here is at that confidence.
        out = {
            "main/mAP50": m["metrics/mAP50(B)"],
            "main/mAP50-95": m["metrics/mAP50-95(B)"],
            "main/precision": p,
            "main/recall": r,
            "main/F1": 2 * p * r / (p + r) if p + r > 0 else 0.0,
            **{k: v for k, v in m.items() if k.startswith("val/")},
        }
        if self.meta is not None:
            from scorista.reader.train_positions import summarize

            s = summarize(trainer.validator.notehead_results)
            out |= {
                "main/notehead_position_accuracy": s["position_accuracy"],
                "main/ledger_position_accuracy": s["ledger_position_accuracy"],
                "main/notehead_recall": s["recall"],
                "val/in_staff_position_accuracy": s["in_staff_position_accuracy"],
            }
            self._positions_summary = s
        return out

    def group_scalars(self, trainer) -> dict:
        """Section `groups`: F1 and recall per symbol group, position accuracy per band."""
        out = {}
        for g, s in group_scores(*trainer.validator.class_counts, self.groups).items():
            out[f"groups/{g}_F1"] = s["F1"]
            out[f"groups/{g}_recall"] = s["recall"]
        if self.meta is not None:
            bands = position_bands(trainer.validator.notehead_results)
            for b, (ok, n) in bands.items():
                out[f"groups/position_accuracy_{b}"] = ok / n if n else float("nan")
            # Band sizes are fixed by the validation set: summary values, not curves.
            counts = {f"groups/position_count_{b}": n for b, (_, n) in bands.items()}
            self.run.summary.update(counts)
        return out

    def val_tables(self, trainer) -> dict:
        import wandb

        box = trainer.validator.metrics.box
        ap50 = {int(c): float(box.ap50[k]) for k, c in enumerate(box.ap_class_index)}
        rows = per_class_rows(self.names, self.groups, *trainer.validator.class_counts, ap50)
        out = {"val/per_class": wandb.Table(columns=PER_CLASS_COLUMNS, data=rows)}
        if self.meta is not None:
            s = self._positions_summary
            pos = wandb.Table(columns=["position", "correct", "references", "accuracy"])
            for v, (ok, n) in s["by_position"].items():
                pos.add_data(v, ok, n, ok / n)
            typ = wandb.Table(columns=["type", "correct", "references", "accuracy"])
            for v, (ok, n) in s["by_type"].items():
                typ.add_data(v, ok, n, ok / n)
            out |= {"val/position_accuracy_table": pos, "val/type_accuracy_table": typ}
        return out

    def log_samples(self, trainer, with_predictions: bool):
        import numpy as np
        import wandb
        from PIL import Image

        class_labels = {int(k): v for k, v in self.names.items()}
        data = {}
        for split, paths in self.samples.items():
            images = [np.asarray(Image.open(p).convert("RGB")) for p in paths]
            dets = None
            if with_predictions:
                ema = trainer.ema.ema
                dets = eval_inference(
                    ema, images, getattr(ema, "end2end", False), trainer.args.max_det
                )
            for k, (path, im) in enumerate(zip(paths, images, strict=True)):
                h, w = im.shape[:2]
                gt = [
                    box_entry(b, c, self.names[c])
                    for c, b in read_labels(label_path(Path(path)), w, h)
                ]
                boxes = {"ground_truth": {"box_data": gt, "class_labels": class_labels}}
                if dets is not None:
                    pred = [
                        box_entry(d[:4], int(d[5]), f"{self.names[int(d[5])]} {d[4]:.2f}", d[4])
                        for d in dets[k]
                    ]
                    boxes["predictions"] = {"box_data": pred, "class_labels": class_labels}
                data[f"samples/{split}_{k}"] = wandb.Image(im, boxes=boxes, caption=Path(path).stem)
        self.log(data)


def box_entry(xyxy, cls: int, caption: str, score: float | None = None) -> dict:
    e = {
        "position": {
            "minX": float(xyxy[0]),
            "minY": float(xyxy[1]),
            "maxX": float(xyxy[2]),
            "maxY": float(xyxy[3]),
        },
        "domain": "pixel",
        "class_id": int(cls),
        "box_caption": caption,
    }
    if score is not None:
        e["scores"] = {"score": float(score)}
    return e


# ---------------------------------------------------------------------------------------------


def git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True
        ).stdout.strip()
        return out + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def dataset_report(label_dir: Path) -> dict:
    f = label_dir.parent / "REPORT.json"
    if not f.exists():
        return {}
    report = json.loads(f.read_text())
    if len(json.dumps(report)) <= 20000:
        return report
    return {k: v for k, v in report.items() if isinstance(v, (int, float, str, bool))}


def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--data", required=True, type=Path, help="label-set folder with data.yaml")
    ap.add_argument("--run-name", required=True)
    ap.add_argument("--model", default="yolo26s.pt")
    ap.add_argument(
        "--epochs",
        type=int,
        default=None,
        help=f"default {DEFAULT_EPOCHS}, or enough for --max-steps",
    )
    ap.add_argument("--batch", type=int, default=DEFAULT_BATCH)
    ap.add_argument("--max-steps", type=int, default=None)
    ap.add_argument("--workers", type=int, default=None, help="default: Slurm CPUs - 1")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    label_dir = args.data.resolve()
    run_dir = data_root() / "runs" / "first-reader" / args.run_name
    run_dir.mkdir(parents=True, exist_ok=True)
    ul_dir = setup_environment(run_dir)
    commit = git_commit()

    import torch
    import ultralytics
    import wandb
    import yaml
    from ultralytics import YOLO, settings

    settings.update(
        {
            "wandb": False,  # all W&B logging comes from WandbLogger below
            "tensorboard": False,
            "clearml": False,
            "comet": False,
            "dvc": False,
            "mlflow": False,
            "raytune": False,
            "sync": False,
            "weights_dir": str(ul_dir),
            "runs_dir": str(run_dir.parent),
            "datasets_dir": str(label_dir.parent),
        }
    )
    _, _, StripTrainer = strip_classes()

    # Dataset file with an absolute path, kept in the run folder.
    spec = yaml.safe_load((label_dir / "data.yaml").read_text())
    spec["path"] = str(label_dir)
    data_yaml = run_dir / "data.yaml"
    data_yaml.write_text(yaml.safe_dump(spec, sort_keys=False))
    names = spec["names"]
    names = (
        dict(enumerate(names)) if isinstance(names, list) else {int(k): v for k, v in names.items()}
    )
    groups = class_groups(names)  # fails before training if a class has no symbol group
    meta = None
    if (label_dir / "meta.json").exists():
        from scorista.reader.train_positions import load_meta

        meta = load_meta(label_dir / "meta.json")
        if set(meta) != set(names):
            sys.exit("meta.json and data.yaml list different class ids")

    n_train = sum(1 for _ in (label_dir / spec["train"]).iterdir())
    epochs = args.epochs or DEFAULT_EPOCHS
    if args.max_steps and not args.epochs:
        epochs = math.ceil(args.max_steps / math.ceil(n_train / args.batch))
    workers = args.workers
    if workers is None:
        workers = max(1, int(os.environ.get("SLURM_CPUS_PER_TASK", "8")) - 1)

    state_file = run_dir / "scorista_state.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    last = run_dir / "weights" / "last.pt"
    resume = last.exists()
    if state.get("finished"):
        print(f"{args.run_name} has finished; nothing to resume.")
        return
    if resume and "wandb_run_id" not in state:
        sys.exit(f"{last} exists but {state_file} has no W&B run id")

    model_path = Path(args.model)
    if not resume and model_path.parent == Path(".") and not model_path.exists():
        model_path = ul_dir / model_path.name  # downloads there on first use

    samples = {
        split: [str(p) for p in choose_samples(label_dir / spec[split])]
        for split in ("val", "train")
    }
    gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"
    config = {
        "dataset": str(label_dir),
        "dataset_report": dataset_report(label_dir),
        "label_set": label_dir.name,
        "num_classes": len(names),
        "num_train_strips": n_train,
        "imgsz": IMGSZ,
        "batch_shape": "one fixed shape: tallest x widest strip rounded up to stride 32",
        "rect": True,
        "batch": args.batch,
        "epochs": epochs,
        "max_steps": args.max_steps,
        "augmentation": AUGMENT,
        "model": args.model,
        "ultralytics_version": ultralytics.__version__,
        "torch_version": torch.__version__,
        "git_commit": commit,
        "slurm_job_id": os.environ.get("SLURM_JOB_ID"),
        "gpu": gpu,
        "run_dir": str(run_dir),
        "sample_strips": {k: [Path(p).name for p in v] for k, v in samples.items()},
    }
    run_id = state.get("wandb_run_id")
    run = wandb.init(
        entity=WANDB_ENTITY,
        project=WANDB_PROJECT,
        name=args.run_name,
        id=run_id,
        resume="must" if run_id else None,
        tags=["smoke"] if args.run_name.startswith("smoke-") else None,
        dir=str(run_dir / "wandb"),
        config=config,
        allow_val_change=True,
    )
    if not run_id:
        state["wandb_run_id"] = run.id
        state_file.write_text(json.dumps(state, indent=2))
    run.define_metric("trainer/global_step")
    run.define_metric("*", step_metric="trainer/global_step")
    if resume:
        run.config.update(
            {"resumed_by_slurm_job": os.environ.get("SLURM_JOB_ID")}, allow_val_change=True
        )

    logger = WandbLogger(run, names, groups, meta, state_file, state, samples)
    logger.max_steps = args.max_steps

    def request_stop(signum, frame):  # sent by the job script before the time limit
        print(f"signal {signum}: stopping after this step, keeping last.pt resumable", flush=True)
        logger.stop_requested = True

    signal.signal(signal.SIGUSR1, request_stop)

    os.chdir(run_dir)  # anything Ultralytics writes relative to the working folder lands in the run
    yolo = YOLO(str(last if resume else model_path))
    for event in (
        "on_pretrain_routine_end",
        "on_train_start",
        "on_train_epoch_start",
        "on_train_batch_end",
        "on_model_save",
        "on_fit_epoch_end",
    ):
        yolo.add_callback(event, getattr(logger, event))

    common = dict(trainer=StripTrainer, data=str(data_yaml), epochs=epochs, workers=workers)
    if resume:
        yolo.train(resume=True, **common)
    else:
        yolo.train(
            **common,
            project=str(run_dir.parent),
            name=args.run_name,
            exist_ok=True,
            imgsz=IMGSZ,
            rect=True,
            batch=args.batch,
            patience=0,  # no early stopping
            plots=False,
            save_period=-1,  # keep only last.pt and best.pt
            seed=0,
            **AUGMENT,
        )
    trainer = yolo.trainer
    logger.save_state()
    if not trainer.stopped_early:
        state["finished"] = True
        logger.save_state()
    if torch.cuda.is_available():
        peak = torch.cuda.max_memory_reserved() / 2**30
        run.summary["peak_gpu_mem_reserved_gb"] = peak
        print(f"peak GPU memory reserved: {peak:.1f} GiB at batch {args.batch}")
    print(f"stopped at step {logger.step}; finished: {bool(state.get('finished'))}")
    run.finish()


if __name__ == "__main__":
    main()
