"""Fine-tune a YOLO26 detector on one strip label set, logging to Weights & Biases.

    python -m scorista.reader.train --data <label-set folder> --run-name <name>
        [--model yolo26s.pt] [--epochs N] [--batch B] [--max-steps N] [--workers W]
        [--optimizer MuSGD] [--lr0 0.005] [--momentum 0.9] [--warmup-bias-lr 0.0] [--restart]

The label-set folder is `classes/` or `positions/` of a strip dataset (layout in the converter's
`REPORT.json` next to it). The run lives in `$SCORISTA_DATA/runs/first-reader/<run-name>/`. A "step"
is one training batch (with batch >= 64 also one optimizer step).

Run folder and resuming:
- `.lock` is held exclusively for the life of the process; a second process on the same run
  folder stops at once.
- `scorista_state.json` (written atomically) holds the status (`running`, `stopped`, `finished`),
  the dataset identity (hashes of `data.yaml` and of the ordered class names), the W&B run id,
  and the generation, epoch and step of the last published checkpoint. A finished run is never
  touched again; a run is resumed only with the same dataset identity.
- `weights/last.pt` and `weights/best.pt` are published atomically (temporary file, fsync,
  rename). Each carries the step, generation, W&B run id and dataset hashes in its
  `train_metrics`, so a checkpoint is self-describing even if the state file lags behind it.
- Starting again with the same run name resumes from a resumable `last.pt` (optimizer state
  present) and continues the same W&B run. Without one, an existing W&B history is not reused:
  `--restart` starts a new W&B run and moves the old weights aside.
- Stop request: create the file `STOP` in the run folder (the job script does so when Slurm
  sends USR1 before the time limit). Training finishes the current epoch, validates, publishes
  `last.pt` with its optimizer state, checks that it is resumable, deletes `STOP` and exits with
  status 75. `--max-steps` stops the same way at the end of the epoch that reaches the limit,
  unless that is the last epoch. Every stop is at an epoch end, so a resumed run continues with
  the next step and the next epoch, without gap or replay.
- Terminal stop: validation mAP50-95 below half of the best so far finishes the run
  (`stop_reason` in the W&B summary and the state file).

Each validation first re-estimates the BatchNorm running statistics of the EMA model on 640 fixed
training strips (validation transforms); validation, the best-checkpoint choice and `best.pt` use
the re-estimated statistics. `val/bn_drift_sd` is the largest distance, in stored running
standard deviations, between the stored running means and the re-measured ones: an early warning
for stale statistics.

What differs between detectors trained with this script is a `Task`: `READER` here, the layout
detector's in `scorista.layout.train`. A task can add scan damage drawn afresh for every
training image (`Task.damage`, a `scorista.scanaug.ScanDamage` or a
`scorista.layout.versions.VersionMix`; off for the reader).
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import math
import os
import random
import re
import subprocess
import sys
import time
from collections import deque
from copy import copy
from pathlib import Path
from typing import ClassVar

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
BN_STRIPS = 640  # training strips for the BatchNorm re-estimation before each validation
BN_BATCH = 16
HALF_BEST = 0.5  # stop for good when mAP50-95 falls below this share of the best so far

STATE_FILE = "scorista_state.json"
STOP_FILE = "STOP"
LOCK_FILE = ".lock"
EXIT_STOPPED = 75  # stopped with a resumable last.pt (stop request or step limit)
RUN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
META_PREFIX = "scorista_"  # keys this script adds to a checkpoint's train_metrics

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
# Optimizer of a fresh run. Ultralytics' `optimizer=auto` picks MuSGD at lr0 0.01 and builds it
# with momentum 0.9, but warmup then ramps momentum to args.momentum (0.937) while the log says
# 0.9. Explicit values make the run say what it does; warmup_bias_lr 0.0 keeps auto's bias warmup.
OPTIMIZER = dict(optimizer="MuSGD", lr0=0.005, momentum=0.9, warmup_bias_lr=0.0)


class Task:
    """What differs between the detectors this script trains; the defaults are the symbol
    reader's. A subclass may override the attributes and the hooks."""

    run_root = "first-reader"  # runs live in $SCORISTA_DATA/runs/<run_root>/<run name>
    imgsz = IMGSZ
    batch = DEFAULT_BATCH
    augment: ClassVar[dict] = AUGMENT
    max_det: int | None = None  # None: Ultralytics' default
    sample_every = SAMPLE_EVERY
    bn_images = BN_STRIPS
    group_section = True  # log the `groups` section
    damage = None  # drawn for every training image (ScanDamage or VersionMix), or None
    staff_spaces: dict | None = None  # {image stem: staff space px}, needed with `damage`
    keep_predictions = False  # the validator keeps each image's boxes (`StripValidator.kept`)
    received_every: int | None = None  # steps between dumps of training batches as received
    received_count = 16  # images per dump (the first 4 also go to W&B)
    notehead_positions = True  # a meta.json in the label set describes notehead positions

    def describe_data(self, label_dir: Path) -> tuple[dict, dict[int, str], dict, int, dict | None]:
        """(data.yaml contents, class names, dataset identity, training images, notehead
        metadata or None) of the label-set folder `label_dir`."""
        import yaml

        spec = yaml.safe_load((label_dir / "data.yaml").read_text())
        names = read_names(spec)
        identity = dataset_identity(label_dir, names)
        if self.damage is not None:  # a resume after a change of the damage code or ranges refuses
            identity["damage_version_sha256"] = sha256_text(json.dumps(self.damage.version()))
        meta = None
        if self.notehead_positions and (label_dir / "meta.json").exists():
            from scorista.reader.train_positions import load_meta

            meta = load_meta(label_dir / "meta.json")
            if {i: m.name for i, m in meta.items()} != names:
                raise SystemExit("meta.json and data.yaml list different classes")
        n_train = sum(1 for _ in (label_dir / spec["train"]).iterdir())
        return spec, names, identity, n_train, meta

    def trainer_class(self):
        """The Ultralytics trainer class (StripTrainer, or a subclass of it)."""
        return strip_classes()[2]

    def batch_scalars(self, records: list[dict]) -> dict:
        """Section `train`: scalars from the per-image records of the batches since the last
        log (batch key `damage`)."""
        return damage_scalars(records)

    def setup(self, label_dir: Path, spec: dict) -> None:
        """Called once before training, after the run folder is checked."""

    def groups(self, names: dict[int, str]) -> dict[int, str]:
        return class_groups(names)

    def samples(self, label_dir: Path, spec: dict) -> dict:
        """{split: [image path, or (caption, RGB uint8 array[, references as (class, xyxy)])]}."""
        return {
            split: [str(p) for p in choose_samples(label_dir / spec[split])]
            for split in ("val", "train")
        }

    def on_validation(self, trainer, logger) -> dict:
        """Extra scalars to log after each training validation."""
        return {}

    def config(self) -> dict:
        """Extra W&B config."""
        return {}


READER = Task()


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
# Run folder: name, lock, atomic files, dataset identity, resume decision (no torch)


def check_run_name(name: str) -> str:
    """The run name must be one path component of letters, digits, '.', '_' and '-'."""
    if not RUN_NAME.fullmatch(name) or name in {".", ".."}:
        raise ValueError(
            f"run name {name!r}: use one path component of letters, digits, '.', '_', '-', "
            "starting with a letter or digit"
        )
    return name


def resolve_model(model: str, ul_dir: Path) -> str:
    """An existing local file as an absolute path (the trainer changes the working folder later);
    a bare name such as yolo26s.pt as a file in the Ultralytics weights folder (downloaded there
    on first use); a path with a folder that does not exist is an error."""
    path = Path(model)
    if path.exists():
        return str(path.resolve())
    if path.parent != Path("."):
        raise FileNotFoundError(f"model {model} does not exist")
    return str(ul_dir / path.name)


def initial_model(model: str, ul_dir: Path, resume: bool) -> str | None:
    """The initial weights of a fresh run (`resolve_model`); None for a resumed run, which
    continues from its last.pt, so its initial weights need not exist any more."""
    return None if resume else resolve_model(model, ul_dir)


def fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish_file(tmp: Path, final: Path) -> None:
    """Make `tmp` durable and move it over `final` in one rename (same folder)."""
    with open(tmp, "rb+") as f:
        os.fsync(f.fileno())
    os.replace(tmp, final)
    fsync_dir(final.parent)


def write_json_atomic(path: Path, data: dict) -> None:
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    publish_file(tmp, path)


def read_state(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError as e:  # cannot come from this script, which writes atomically
        raise SystemExit(f"{path} is not valid JSON ({e}); inspect it by hand") from e


def acquire_lock(run_dir: Path):
    """Hold an exclusive lock on the run folder for the life of the process."""
    f = open(run_dir / LOCK_FILE, "a")  # noqa: SIM115 (kept open on purpose)
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        raise SystemExit(f"another process holds {run_dir / LOCK_FILE}; not starting") from None
    return f


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def read_names(spec: dict) -> dict[int, str]:
    names = spec["names"]
    if isinstance(names, list):
        return dict(enumerate(names))
    return {int(k): v for k, v in names.items()}


def dataset_identity(label_dir: Path, names: dict[int, str]) -> dict:
    """Hashes of the label set's data.yaml and of its ordered class names (the vocabulary)."""
    return {
        "data_yaml_sha256": sha256_text((label_dir / "data.yaml").read_text()),
        "vocabulary_sha256": sha256_text(json.dumps([names[i] for i in sorted(names)])),
    }


def checkpoint_meta(train_metrics: dict | None) -> dict:
    """The keys this script stored in a checkpoint, without their prefix."""
    return {
        k.removeprefix(META_PREFIX): v
        for k, v in (train_metrics or {}).items()
        if k.startswith(META_PREFIX)
    }


def plan_start(
    state: dict, ckpt: dict | None, identity: dict, names: dict[int, str], restart: bool
) -> dict:
    """Decide how a run starts: {"kind": "fresh" | "resume" | "restart", ...}.

    `ckpt` describes weights/last.pt if it exists: {"resumable": bool, "meta": checkpoint_meta,
    "names": {id: name}, "epoch": int}. Raises SystemExit (with the reason) for every case that
    needs a person: another dataset, a checkpoint that does not match the state or the dataset,
    or an existing W&B history without a resumable checkpoint (unless `restart`).
    """
    saved = state.get("dataset")
    if saved and saved != identity:
        raise SystemExit(
            f"the run was trained on another dataset (state {saved}, now {identity}); "
            "use a new run name"
        )
    if ckpt is not None and ckpt["resumable"]:
        meta = ckpt["meta"]
        if restart:
            raise SystemExit("--restart is only for runs without a resumable last.pt")
        missing = {"step", "generation", "wandb_run_id"} - set(meta)
        if missing:
            raise SystemExit(f"last.pt lacks {sorted(missing)}: written by an older version")
        ckpt_identity = {k: meta.get(k) for k in identity}
        if ckpt_identity != identity:
            raise SystemExit(f"last.pt was trained on another dataset ({ckpt_identity})")
        if ckpt["names"] != names:
            raise SystemExit("last.pt has other class names than the dataset")
        if state.get("wandb_run_id") not in (None, meta["wandb_run_id"]):
            raise SystemExit(
                f"last.pt belongs to W&B run {meta['wandb_run_id']}, the state file to "
                f"{state['wandb_run_id']}"
            )
        return {
            "kind": "resume",
            "step": int(meta["step"]),
            "generation": int(meta["generation"]),
            "wandb_run_id": meta["wandb_run_id"],
            "epoch": ckpt["epoch"],
        }
    if state.get("wandb_run_id") or ckpt is not None:
        if not restart:
            what = "a last.pt without optimizer state" if ckpt else "no last.pt"
            raise SystemExit(
                f"the run has a W&B history ({state.get('wandb_run_id')}) but {what}; resuming "
                "would replay its steps. Pass --restart to start over in a new W&B run."
            )
        return {"kind": "restart", "step": 0, "generation": 0, "wandb_run_id": None}
    return {"kind": "fresh", "step": 0, "generation": 0, "wandb_run_id": None}


def half_best_stop(score: float, best: float | None) -> bool:
    """True when `score` is below HALF_BEST of `best` (equality continues)."""
    return best is not None and math.isfinite(score) and score < HALF_BEST * best


# ---------------------------------------------------------------------------------------------
# BatchNorm re-estimation of the EMA model


def recalibrate_bn(model, dataset, device, n: int = BN_STRIPS, batch_size: int = BN_BATCH) -> float:
    """Re-estimate the BatchNorm running statistics of `model` on `n` fixed strips of `dataset`.

    The strips are a fixed-seed sample of the dataset sorted by file name, so every call sees the
    same ones; dataset items must already carry the validation transforms. The new statistics are
    exact averages over the batches (momentum n_batch / n_seen). Returns the largest distance, in
    the old running standard deviations, between old and new running means. Every module's
    training flag and every BatchNorm momentum are restored.
    """
    import torch
    from torch.nn.modules.batchnorm import _BatchNorm

    ordered = sorted(range(len(dataset)), key=dataset.im_files.__getitem__)
    indices = random.Random(SAMPLE_SEED).sample(ordered, min(n, len(ordered)))
    flags = [(m, m.training) for m in model.modules()]
    norms = [
        (m, m.momentum)
        for m in model.modules()
        if isinstance(m, _BatchNorm) and m.track_running_stats
    ]
    old = [(m.running_mean.clone(), (m.running_var + m.eps).sqrt()) for m, _ in norms]
    try:
        model.eval()
        for m, _ in norms:
            m.reset_running_stats()
            m.train()
        with torch.no_grad():
            for start in range(0, len(indices), batch_size):
                ids = indices[start : start + batch_size]
                x = torch.stack([dataset[i]["img"] for i in ids])
                for m, _ in norms:
                    m.momentum = len(ids) / (start + len(ids))
                model(x.to(device, dtype=torch.float32).div_(255))
    finally:
        for m, momentum in norms:
            m.momentum = momentum
        for m, training in flags:
            m.training = training
    drift = 0.0
    for (m, _), (mean, sd) in zip(norms, old, strict=True):
        drift = max(drift, float(((mean - m.running_mean).abs() / sd).max()))
    return drift


def validation_view(train_dataset, val_dataset):
    """A shallow copy of the training dataset that yields strips with validation transforms."""
    ds = copy(train_dataset)
    ds.augment = False
    ds.transforms = val_dataset.transforms
    return ds


# ---------------------------------------------------------------------------------------------
# Strips: native resolution, one fixed batch shape


def strip_classes():
    """Dataset, validator and trainer subclasses (defined here so importing needs no torch)."""
    from copy import deepcopy

    import numpy as np
    import torch
    from ultralytics.data.dataset import YOLODataset
    from ultralytics.models.yolo.detect import DetectionTrainer, DetectionValidator
    from ultralytics.utils import LOGGER
    from ultralytics.utils.metrics import smooth
    from ultralytics.utils.torch_utils import strip_optimizer, unwrap_model

    from scorista.reader.confusions import Counts, match_image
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

        damage = None  # Task.damage, for the training dataset (and its BatchNorm view)
        staff_spaces = None  # {image stem: staff space px} of the stored pages, with damage
        epoch = None  # the epoch of the sample being made, from EpochSampler

        def __init__(self, *args, damage=None, staff_spaces=None, **kwargs):
            self.damage, self.staff_spaces = damage, staff_spaces
            super().__init__(*args, **kwargs)

        def build_transforms(self, hyp):
            """With damage the training transforms are those of validation (padding to the
            batch shape, never scaling down, then Format): Ultralytics' augmentation would
            filter thin boxes and rescale pages; the damage step does all of it."""
            if self.damage is None or not self.augment:
                return super().build_transforms(hyp)
            self.augment = False
            try:
                return super().build_transforms(hyp)
            finally:
                self.augment = True

        def __getitem__(self, index):
            if isinstance(index, tuple):  # (index, epoch) from EpochSampler
                index, self.epoch = index
            return super().__getitem__(index)

        def get_image_and_label(self, index):
            """With damage: the stored page, read from its raw array (`raw/` next to `images/`,
            memory-mapped; no cache, no Ultralytics image buffer), scaled and damaged by a
            recipe drawn from (damage seed, index, epoch) in training and from (damage seed,
            index) in other views (the BatchNorm re-estimation), its boxes moved by the same
            map. The batch shape holds the page, so nothing after this step rescales it."""
            if self.damage is None:
                return super().get_image_and_label(index)
            seed = [self.damage.seed, index]
            if self.augment:
                if self.epoch is None:
                    raise RuntimeError("training damage needs the epoch from EpochSampler")
                seed.append(self.epoch)
            label = deepcopy(self.labels[index])
            label.pop("shape", None)
            image = Path(self.im_files[index])
            raw = np.load(raw_path(image), mmap_mode="r")
            space = self.staff_spaces[image.stem]
            label = damage_label(label, raw, image, self.damage, space, seed)
            label["rect_shape"] = rect = self.batch_shapes[self.batch[index]]
            assert label["img"].shape[0] <= rect[0] and label["img"].shape[1] <= rect[1]
            return self.update_labels_info(label)

        def load_image(self, i, rect_mode=True, resize_short=False):
            im = self._load_source(i)
            if im.ndim == 2:
                im = im[..., None]
            h0, w0 = im.shape[:2]
            if max(h0, w0) > self.imgsz:
                raise ValueError(f"{self.im_files[i]} is {w0}x{h0}, larger than imgsz {self.imgsz}")
            return im, (h0, w0), (h0, w0)

    def strip_dataset(
        img_path, args, data, stride, mode, batch=None, fraction=1.0, damage=None, staff_spaces=None
    ):
        return StripDataset(
            damage=damage,
            staff_spaces=staff_spaces,
            img_path=img_path,
            imgsz=args.imgsz,
            batch_size=batch,
            augment=mode == "train",
            hyp=args,
            rect=True,
            cache=args.cache or None,
            single_cls=False,
            stride=stride,
            pad=0.0,
            prefix=f"{mode}: ",
            task=args.task,
            classes=args.classes,
            data=data,
            fraction=fraction,
        )

    def damage_label(label, raw, image, damage, staff_space: float, seed) -> dict:
        """Fill a YOLO label dict (normalised xywh boxes) with the damaged page and its moved
        boxes (`damage.sample` of the stored page `raw` at path `image`). Recipes never cut a
        box (`ScanDamage.draw_on_page`) and never enlarge the page beyond its stored size."""
        import cv2

        from scorista import scanaug

        rng = np.random.default_rng(seed)
        gray, boxes, keep, recipe, record = damage.sample(
            raw, image, label["cls"], label["bboxes"], staff_space, rng
        )
        H, W = gray.shape
        xywh = np.column_stack([(boxes[:, :2] + boxes[:, 2:]) / 2, boxes[:, 2:] - boxes[:, :2]])
        label["bboxes"] = (xywh / [W, H, W, H])[keep].astype(np.float32)
        label["cls"] = label["cls"][keep]
        label["img"] = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        label["ori_shape"] = label["resized_shape"] = (H, W)
        label["ratio_pad"] = (1.0, 1.0)
        scale = next(s for s in recipe.steps if isinstance(s, scanaug.Scale))
        label["damage"] = {
            "seed": list(seed),
            "staff_space": scale.target_staff_space,
            "clean": record["version"] == "clean",
            "scale_only": len(recipe.steps) == 1,
            "geometry_fallback": record["fallback"],
            "version": record["version"],
            "boxes_dropped": int((~keep).sum()),
        }
        return label

    class StripValidator(DetectionValidator):
        """Detection validation on strips, plus: notehead position results for the positions
        label set (see train_positions), per-class counts (see diagnostics) and class-agnostic
        confusion counts at score >= 0.25 (see confusions), all from the same detections.

        Used standalone (scorista.reader.diagnose) it builds the same StripDataset as training
        validation, so preprocessing and postprocessing are those of training validation.
        """

        notehead_meta = None  # {class id: ClassInfo}, set for the positions set
        keep_predictions = False  # keep (detections, references) per image in `kept`

        def build_dataset(self, img_path, mode="val", batch=None):
            stride = max(int(self.stride.max() if hasattr(self.stride, "max") else self.stride), 32)
            return strip_dataset(img_path, self.args, self.data, stride, "val", batch)

        def init_metrics(self, model):
            super().init_metrics(model)
            self.notehead_results = []
            self.class_counts = None
            self.confusion_counts = Counts()
            self.kept = []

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
            for si, pred in enumerate(preds):
                pbatch = self._prepare_batch(si, batch)  # boxes in the same (padded) frame as preds
                refs = (pbatch["bboxes"].tolist(), pbatch["cls"].int().tolist())
                dets = (pred["bboxes"].tolist(), pred["cls"].int().tolist(), pred["conf"].tolist())
                match_image(*refs, *dets, self.confusion_counts)
                if self.keep_predictions:  # [(class, box)], detections by descending score
                    order = sorted(range(len(dets[2])), key=lambda k: -dets[2][k])
                    self.kept.append(
                        (
                            [
                                (dets[1][k], dets[0][k])
                                for k in order
                                if dets[2][k] >= SAMPLE_SCORE_MIN
                            ],
                            [(c, b) for b, c in zip(*refs, strict=True)],
                        )
                    )
                if self.notehead_meta is not None:
                    self.notehead_results += match_strip(*refs, *dets, self.notehead_meta)

    class StripTrainer(DetectionTrainer):
        stopped_early = False  # by a stop request or the step limit: last.pt stays resumable
        hooks = None  # the WandbLogger: checkpoint metadata and state file
        task = READER
        last_batch_len = 0
        bn_drift = float("nan")

        def check_resume(self, overrides):
            super().check_resume(overrides)
            if self.resume and "epochs" in overrides:  # Ultralytics ignores epochs on resume
                self.args.epochs = overrides["epochs"]

        def build_dataset(self, img_path, mode="train", batch=None):
            stride = max(int(unwrap_model(self.model).stride.max()), 32)
            fraction = self.args.fraction if mode == "train" else 1.0
            damage = {}
            if mode == "train" and self.task.damage is not None:
                a = self.args  # set off so that the run config says what happens
                assert not (a.degrees or a.translate or a.scale or a.shear or a.perspective)
                assert not (a.mosaic or a.mixup or a.cutmix or a.fliplr or a.flipud)
                assert not (a.cache or a.multi_scale or a.hsv_v or a.close_mosaic)
                damage = {"damage": self.task.damage, "staff_spaces": self.task.staff_spaces}
            return strip_dataset(
                img_path, self.args, self.data, stride, mode, batch, fraction, **damage
            )

        def get_dataloader(self, dataset_path, batch_size=16, rank=0, mode="train"):
            loader = super().get_dataloader(dataset_path, batch_size, rank, mode)
            if mode == "train" and self.task.damage is not None:
                # The workers start on the loader's first iteration; until then its index
                # sampler can be replaced by one that hands each sample its epoch.
                assert loader.iterator is None
                loader.batch_sampler.sampler.sampler = EpochSampler(
                    len(loader.dataset), self.task.damage.seed, lambda: self.epoch
                )
            return loader

        def get_validator(self):
            return StripValidator(
                self.test_loader,
                save_dir=self.save_dir,
                args=copy(self.args),
                _callbacks=self.callbacks,
            )

        def preprocess_batch(self, batch):
            batch = super().preprocess_batch(batch)
            self.last_batch_len = batch["img"].shape[0]
            self.last_batch = batch  # what the model receives (for the dumps)
            return batch

        def validate(self):
            # The EMA's BatchNorm statistics can go stale while its weights stay good (measured on
            # the collapsed classes run: mAP50-95 0.002 -> 0.805 after re-estimation). Re-estimate
            # them here, before the parent validates, picks the best fitness and saves this EMA.
            self.bn_drift = recalibrate_bn(
                self.ema.ema,
                validation_view(self.train_loader.dataset, self.test_loader.dataset),
                self.device,
                n=self.task.bn_images,
                batch_size=min(BN_BATCH, self.batch_size),
            )
            return super().validate()

        def save_model(self):
            """Ultralytics' checkpoint, written to temporary files and published atomically.

            The parent serialises in memory and writes last.pt and best.pt with write_bytes; here
            it writes to temporary paths, which are then fsynced and renamed over the real ones
            (best.pt first, then last.pt). The checkpoint carries this script's metadata in
            train_metrics; the state file is updated after both renames.
            """
            meta = self.hooks.checkpoint_meta(self) if self.hooks else {}
            final_last, final_best, metrics = self.last, self.best, self.metrics
            tag = f".tmp-{os.getpid()}"
            tmp_last = final_last.with_name(final_last.name + tag)
            tmp_best = final_best.with_name(final_best.name + tag)
            self.last, self.best = tmp_last, tmp_best
            self.metrics = {**metrics, **{META_PREFIX + k: v for k, v in meta.items()}}
            try:
                super().save_model()
                if tmp_best.exists():
                    publish_file(tmp_best, final_best)
                publish_file(tmp_last, final_last)
            finally:
                self.last, self.best, self.metrics = final_last, final_best, metrics
                for f in (tmp_last, tmp_best):
                    f.unlink(missing_ok=True)
            if self.hooks:
                self.hooks.checkpoint_published(self, meta)
            return True

        def final_eval(self):
            if self.stopped_early:  # stripping the optimizer would make last.pt unresumable
                LOGGER.info("Stopped early: last.pt keeps its optimizer state; no final validation")
                return
            if self.hooks:
                self.hooks.run_finished(self)  # terminal before last.pt loses its optimizer
            # As the parent, but each stripped checkpoint is published atomically.
            ckpt = strip_atomically(self.last) if self.last.exists() else {}
            if self.best.exists():
                strip_atomically(self.best, updates={"train_results": ckpt.get("train_results")})
                LOGGER.info(f"\nValidating {self.best}...")
                self.validator.args.plots = self.args.plots
                self.validator.args.compile = False
                self.metrics = self.validator(model=self.best)
                self.metrics.pop("fitness", None)
                self.epoch += 1  # as the parent: log best metrics past the last epoch
                self.run_callbacks("on_fit_epoch_end")
                self.epoch -= 1

    class EpochSampler(torch.utils.data.Sampler):
        """A permutation per epoch seeded by (seed, epoch), yielding (index, epoch). The first
        pass is epoch `first_epoch()`, read when the loader starts (after a resume has set
        it); every further pass is the next epoch. Runs stop only at epoch ends, so a resumed
        run sees the samples an uninterrupted run would."""

        def __init__(self, n: int, seed: int, first_epoch):
            self.n, self.seed, self.first_epoch, self.epoch = n, seed, first_epoch, None

        def __len__(self):
            return self.n

        def __iter__(self):
            self.epoch = self.first_epoch() if self.epoch is None else self.epoch + 1
            g = torch.Generator().manual_seed(self.seed * 1_000_003 + self.epoch)
            for i in torch.randperm(self.n, generator=g).tolist():
                yield i, self.epoch

    def strip_atomically(path: Path, updates: dict | None = None) -> dict:
        tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
        out = strip_optimizer(path, s=str(tmp), updates=updates)
        if tmp.exists():
            publish_file(tmp, path)
        return out

    return StripDataset, StripValidator, StripTrainer, strip_dataset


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


def raw_path(image: Path) -> Path:
    """images/<split>/<name>.png -> raw/<split>/<name>.npy (the stored page as a raw array)."""
    parts = list(image.parts)
    i = len(parts) - 1 - parts[::-1].index("images")
    parts[i] = "raw"
    return Path(*parts).with_suffix(".npy")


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


def eval_inference(model, images, end2end: bool, max_det: int, conf: float = SAMPLE_SCORE_MIN):
    """Detections (score >= `conf`) of `model` in eval mode on RGB uint8 strips.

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
        out = non_max_suppression(preds, conf, 0.7, max_det=max_det, end2end=end2end)
    finally:
        for m, f in zip(model.modules(), flags, strict=True):
            m.training = f
    return [o.float().cpu().numpy() for o in out]  # rows: x1 y1 x2 y2 score class


def training_flags(module) -> list[bool]:
    return [m.training for m in module.modules()]


# ---------------------------------------------------------------------------------------------
# W&B logging from Ultralytics callbacks


class WandbLogger:
    """Logs from Ultralytics callbacks and keeps the run's state file.

    `step` counts training batches over the whole run (W&B x-axis `trainer/global_step`); it is
    stored in every checkpoint, and every stop happens at an epoch end, so a resumed run
    continues with the next step.
    """

    def __init__(
        self,
        run,
        names,
        groups,
        meta,
        run_dir: Path,
        state: dict,
        samples,
        start: dict,
        task=READER,
    ):
        self.run = run
        self.task = task
        self.names = names
        self.groups = groups  # {class id: symbol group}
        self.meta = meta  # notehead metadata for the positions set, else None
        self.run_dir = run_dir
        self.state_file = run_dir / STATE_FILE
        self.stop_file = run_dir / STOP_FILE
        self.state = state
        self.step = start["step"]
        self.generation = start["generation"]
        self.samples = samples  # Task.samples
        self.max_steps = None
        self.stop_requested = False
        self.stop_reason = None
        self.loss_window: deque = deque(maxlen=LOG_EVERY)
        self.damage_window: deque = deque(maxlen=LOG_EVERY * 64)  # per-sample damage records
        self.window_images = 0
        self.window_time = 0.0
        self.t_last = None

    def log(self, data: dict):
        self.run.log({"trainer/global_step": self.step, **data})
        if self.step > self.state.get("last_logged_step", -1):
            self.state["last_logged_step"] = self.step
            self.save_state()

    def save_state(self):
        self.state["global_step"] = self.step
        write_json_atomic(self.state_file, self.state)

    # --- checkpoint hooks (called by StripTrainer) ------------------------------------------

    def checkpoint_meta(self, trainer) -> dict:
        return {
            "step": self.step,
            "generation": self.generation + 1,
            "wandb_run_id": self.run.id,
            **self.state["dataset"],
        }

    def checkpoint_published(self, trainer, meta: dict):
        self.generation = meta["generation"]
        self.state["checkpoint"] = {
            "generation": self.generation,
            "epoch": trainer.epoch,
            "step": self.step,
            "best_fitness": float(trainer.best_fitness or 0.0),
        }
        self.save_state()

    def run_finished(self, trainer):
        self.state["status"] = "finished"
        if self.stop_reason:
            self.state["stop_reason"] = self.stop_reason
        self.save_state()

    # --- callbacks -------------------------------------------------------------------------

    def on_pretrain_routine_end(self, trainer):
        trainer.validator.notehead_meta = self.meta
        trainer.validator.keep_predictions = self.task.keep_predictions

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
        n = trainer.last_batch_len
        self.window_images += n
        self.step += 1
        # trainer.loss is the objective that is backpropagated: the weighted sum of the
        # one-to-many and one-to-one head losses, each a sum over its terms times the batch
        # length. Divided by the batch length it is the total loss per image.
        self.loss_window.append(
            (trainer.loss.detach() / n, {k: v.detach() for k, v in trainer.loss_items.items()})
        )
        self.damage_window.extend(trainer.last_batch.get("damage", ()))
        every = self.task.received_every
        if every and (self.step == 1 or self.step % every == 0):
            self.log_received(trainer)

        if self.step % LOG_EVERY == 0:
            total = torch.stack([t for t, _ in self.loss_window]).mean().item()
            terms = {
                k: torch.stack([d[k] for _, d in self.loss_window]).mean().item()
                for k in self.loss_window[0][1]
            }
            dev = trainer.device
            criterion = getattr(trainer.model, "criterion", None)
            data = {
                "main/train_loss": total,
                # Ultralytics' loss items are those of the one-to-one head only.
                **{f"train/o2o_{k}": v for k, v in terms.items()},
                "train/lr": trainer.optimizer.param_groups[0]["lr"],
                "train/images_per_second": self.window_images / self.window_time,
                "train/seconds_per_100_steps": 100 * self.window_time / LOG_EVERY,
                "train/epoch": trainer.epoch,
            }
            if criterion is not None and hasattr(criterion, "o2m"):
                data["train/o2m_loss_weight"] = criterion.o2m
            if self.damage_window:
                data |= self.task.batch_scalars(list(self.damage_window))
                self.damage_window.clear()
            if dev.type == "cuda":
                data["train/gpu_mem_reserved_gb"] = torch.cuda.memory_reserved(dev) / 2**30
                data["train/gpu_mem_peak_gb"] = torch.cuda.max_memory_reserved(dev) / 2**30
            self.log(data)
            self.window_images, self.window_time = 0, 0.0

        if self.step % self.task.sample_every == 0:
            before = training_flags(trainer.model)
            self.log_samples(trainer, with_predictions=True)
            assert training_flags(trainer.model) == before, (
                "sample inference changed training flags"
            )
            self.t_last = time.perf_counter()

        if not self.stop_requested and self.stop_file.exists():
            print(
                f"step {self.step}: {self.stop_file} found; stopping at the end of this epoch",
                flush=True,
            )
            self.stop_requested = True

    def on_train_epoch_end(self, trainer):
        """Stop requests and the step limit take effect here, after a complete epoch."""
        if trainer.epoch + 1 >= trainer.epochs:
            return  # the last epoch: the run finishes anyway
        if self.stop_requested or self.stop_file.exists():
            self.stop_requested, self.stop_reason = True, "stop request"
        elif self.max_steps and self.step >= self.max_steps:
            self.stop_reason = "step limit"
        else:
            return
        print(f"step {self.step}: {self.stop_reason}; saving a resumable last.pt", flush=True)
        trainer.stop = True
        trainer.stopped_early = True

    def on_fit_epoch_end(self, trainer):
        if not trainer.validator.training or not trainer.metrics:  # final_eval's best.pt pass
            if trainer.metrics:
                self.run.summary.update(
                    {f"best/{k}": v for k, v in self.val_scalars(trainer).items()}
                )
            return
        if not any(k.startswith("metrics/") for k in trainer.metrics):
            return
        data = {**self.val_scalars(trainer), **self.val_tables(trainer)}
        if self.task.group_section:
            data |= self.group_scalars(trainer)
        self.log(data | self.task.on_validation(trainer, self))
        # mAP50-95 of the re-estimated EMA, compared after this epoch's checkpoint was saved.
        score = trainer.metrics["metrics/mAP50-95(B)"]
        if half_best_stop(score, trainer.best_fitness):
            trainer.stop = True
            trainer.stopped_early = False  # terminal: finalise and mark finished
            self.stop_reason = (
                f"mAP50-95 {score:.4f} below half of the best {float(trainer.best_fitness):.4f}"
            )
            self.run.summary.update({"stop_reason": self.stop_reason})
            print(f"step {self.step}: {self.stop_reason}; finishing the run", flush=True)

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
            # validation losses are those of the one-to-one head (Ultralytics' loss items)
            **{
                "val/o2o_" + k.removeprefix("val/"): v for k, v in m.items() if k.startswith("val/")
            },
        }
        if trainer.validator.training:
            out["val/bn_drift_sd"] = trainer.bn_drift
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

        v = trainer.validator
        box = v.metrics.box
        ap50 = {int(c): float(box.ap50[k]) for k, c in enumerate(box.ap_class_index)}
        ap = {int(c): float(box.all_ap[k].mean()) for k, c in enumerate(box.ap_class_index)}
        rows = per_class_rows(self.names, self.groups, *v.class_counts, ap50, ap)
        out = {"val/per_class": wandb.Table(columns=PER_CLASS_COLUMNS, data=rows)}
        out |= confusion_tables(v.confusion_counts, self.names)
        if self.meta is not None:
            s = self._positions_summary
            pos = wandb.Table(columns=["position", "correct", "references", "accuracy"])
            for k, (ok, n) in s["by_position"].items():
                pos.add_data(k, ok, n, ok / n)
            typ = wandb.Table(columns=["type", "correct", "references", "accuracy"])
            for k, (ok, n) in s["by_type"].items():
                typ.add_data(k, ok, n, ok / n)
            out |= {"val/position_accuracy_table": pos, "val/type_accuracy_table": typ}
        return out

    def log_received(self, trainer):
        """The training batch exactly as the model received it (after damage, padding and
        Format), with its boxes: the first `received_count` images as PNGs with a JSON of their
        damage records under the dump folder, and the first 4 to W&B (`samples/received_k`)."""
        import numpy as np
        import wandb
        from PIL import Image

        batch = trainer.last_batch
        out = received_dir(self.run_dir) / f"step_{self.step:07d}"
        out.mkdir(parents=True, exist_ok=True)
        imgs = (batch["img"][: self.task.received_count] * 255).round().byte().cpu().numpy()
        idx, cls, xywh = (batch[k].cpu().numpy() for k in ("batch_idx", "cls", "bboxes"))
        records, data = [], {}
        class_labels = {int(k): v for k, v in self.names.items()}
        for k, im in enumerate(imgs):
            im = np.ascontiguousarray(im.transpose(1, 2, 0)[..., ::-1])  # CHW BGR -> HWC RGB
            h, w = im.shape[:2]
            sel = idx == k
            boxes = [
                (int(c), [(x - bw / 2) * w, (y - bh / 2) * h, (x + bw / 2) * w, (y + bh / 2) * h])
                for c, (x, y, bw, bh) in zip(cls[sel].ravel(), xywh[sel], strict=True)
            ]
            name = Path(batch["im_file"][k]).stem
            draw_boxes(Image.fromarray(im), boxes, self.names).save(out / f"{k:02d}_{name}.png")
            damage = batch["damage"][k] if "damage" in batch else None
            records.append({"image": name, "boxes": len(boxes), "damage": damage})
            if k < 4:
                gt = [box_entry(b, c, self.names[c]) for c, b in boxes]
                data[f"samples/received_{k}"] = wandb.Image(
                    im,
                    boxes={"ground_truth": {"box_data": gt, "class_labels": class_labels}},
                    caption=f"{name} {json.dumps(damage)}",
                )
        (out / "records.json").write_text(json.dumps(records, indent=1))
        self.log(data)

    def log_samples(self, trainer, with_predictions: bool):
        import numpy as np
        import wandb
        from PIL import Image

        class_labels = {int(k): v for k, v in self.names.items()}
        data = {}
        for split, entries in self.samples.items():
            paths = [e if isinstance(e, str) else None for e in entries]
            images = [
                np.asarray(Image.open(e).convert("RGB")) if isinstance(e, str) else e[1]
                for e in entries
            ]
            dets = None
            if with_predictions:
                ema = trainer.ema.ema
                dets = eval_inference(
                    ema, images, getattr(ema, "end2end", False), trainer.args.max_det
                )
            for k, (path, im) in enumerate(zip(paths, images, strict=True)):
                h, w = im.shape[:2]
                boxes = {}
                refs = read_labels(label_path(Path(path)), w, h) if path is not None else None
                if path is None and len(entries[k]) == 3:
                    refs = entries[k][2]
                if refs is not None:
                    gt = [box_entry(b, c, self.names[c]) for c, b in refs]
                    boxes["ground_truth"] = {"box_data": gt, "class_labels": class_labels}
                if dets is not None:
                    pred = [
                        box_entry(d[:4], int(d[5]), f"{self.names[int(d[5])]} {d[4]:.2f}", d[4])
                        for d in dets[k]
                    ]
                    boxes["predictions"] = {"box_data": pred, "class_labels": class_labels}
                caption = Path(path).stem if path is not None else entries[k][0]
                data[f"samples/{split}_{k}"] = wandb.Image(im, boxes=boxes or None, caption=caption)
        self.log(data)


def received_dir(run_dir: Path) -> Path:
    """Where training batches are dumped: $SCORISTA_LOGS/received/<run root>/<run name>, so
    that they can be opened from the login node; else <run folder>/received."""
    logs = os.environ.get("SCORISTA_LOGS")
    if logs:
        return Path(logs) / "received" / run_dir.parent.name / run_dir.name
    return run_dir / "received"


def damage_scalars(records: list[dict]) -> dict:
    """Section `train`: the damage drawn for the samples since the last log."""
    import numpy as np

    space = np.array([r["staff_space"] for r in records])
    return {
        "train/damage_staff_space_p05": float(np.percentile(space, 5)),
        "train/damage_staff_space_p50": float(np.percentile(space, 50)),
        "train/damage_staff_space_p95": float(np.percentile(space, 95)),
        "train/damage_clean_share": float(np.mean([r["clean"] for r in records])),
        "train/damage_fallback_share": float(np.mean([r["geometry_fallback"] for r in records])),
        **{
            f"train/damage_share_{v}": float(np.mean([r["version"] == v for r in records]))
            for v in sorted({r["version"] for r in records})
        },
        "train/damage_boxes_dropped": int(sum(r["boxes_dropped"] for r in records)),
    }


PALETTE = [
    (230, 25, 75),
    (60, 180, 75),
    (0, 130, 200),
    (245, 130, 48),
    (145, 30, 180),
    (70, 200, 200),
    (240, 50, 230),
    (150, 150, 0),
    (0, 128, 128),
    (170, 110, 40),
    (128, 0, 0),
    (0, 0, 128),
    (128, 128, 128),
    (255, 165, 0),
    (0, 100, 0),
]


def draw_boxes(image, boxes, names: dict[int, str]):
    """`image` (PIL) with [(class, xyxy)] drawn, one colour per class, and a legend."""
    from PIL import Image, ImageDraw

    img = image.convert("RGB")
    d = ImageDraw.Draw(img)
    for c, b in boxes:
        d.rectangle([float(v) for v in b], outline=PALETTE[c % len(PALETTE)], width=1)
    legend = Image.new("RGB", (200, img.height), "white")
    ld = ImageDraw.Draw(legend)
    for i, (c, name) in enumerate(sorted(names.items())):
        ld.rectangle([6, 8 + 18 * i, 20, 20 + 18 * i], outline=PALETTE[c % len(PALETTE)], width=3)
        ld.text((26, 8 + 18 * i), name, fill=PALETTE[c % len(PALETTE)])
    out = Image.new("RGB", (img.width + legend.width, img.height), "white")
    out.paste(img, (0, 0))
    out.paste(legend, (img.width, 0))
    return out


def confusion_tables(counts, names: dict[int, str]) -> dict:
    """{"val/top_confusions", "val/most_missed", "val/most_spurious": wandb.Table} from the
    class-agnostic matching of `confusions` (score >= 0.25, IoU >= 0.5)."""
    import wandb

    from scorista.reader.confusions import most_missed, most_spurious, top_confusions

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


def default_workers() -> int:
    """Training loader workers. Validation starts twice as many, so a third of the CPUs keeps
    validation (2x) plus the main process within the allocation."""
    return max(1, int(os.environ.get("SLURM_CPUS_PER_TASK", "6")) // 3)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--data", required=True, type=Path, help="label-set folder with data.yaml")
    ap.add_argument("--run-name", required=True)
    ap.add_argument("--model", default="yolo26s.pt", help="weights file or Ultralytics name")
    ap.add_argument(
        "--epochs",
        type=int,
        default=None,
        help=f"default {DEFAULT_EPOCHS} (fresh runs), or enough for --max-steps",
    )
    ap.add_argument("--batch", type=int, default=None, help="fresh runs only; default: the task's")
    ap.add_argument("--max-steps", type=int, default=None)
    ap.add_argument("--workers", type=int, default=None, help="default: Slurm CPUs // 3")
    for key, value in OPTIMIZER.items():
        ap.add_argument(
            "--" + key.replace("_", "-"),
            type=type(value),
            default=value,
            help=f"fresh runs only (a resumed run keeps its own); default {value}",
        )
    ap.add_argument(
        "--restart",
        action="store_true",
        help="start over in a new W&B run when the run has no resumable last.pt",
    )
    return ap.parse_args(argv)


def read_checkpoint(path: Path) -> dict:
    """What plan_start needs to know about a checkpoint (loads it on the CPU)."""
    from ultralytics.utils.patches import torch_load

    ckpt = torch_load(path, map_location="cpu")
    model = ckpt.get("ema") or ckpt.get("model")
    names = getattr(model, "names", None) or {}
    return {
        "resumable": ckpt.get("epoch", -1) >= 0 and ckpt.get("optimizer") is not None,
        "epoch": ckpt.get("epoch", -1),
        "meta": checkpoint_meta(ckpt.get("train_metrics")),
        "names": {int(k): v for k, v in dict(names).items()},
        "batch": (ckpt.get("train_args") or {}).get("batch"),
        "epochs": (ckpt.get("train_args") or {}).get("epochs"),
    }


def main(argv=None, task: Task = READER) -> int:
    args = parse_args(argv)
    if args.batch is None:
        args.batch = task.batch
    try:
        check_run_name(args.run_name)
    except ValueError as e:
        raise SystemExit(str(e)) from None
    label_dir = args.data.resolve()
    ul_dir = data_root() / "weights" / "ultralytics"
    run_dir = data_root() / "runs" / task.run_root / args.run_name
    run_dir.mkdir(parents=True, exist_ok=True)
    lock = acquire_lock(run_dir)  # noqa: F841 (held until the process exits)

    # Nothing in the run folder is rewritten before these checks.
    state_file = run_dir / STATE_FILE
    state = read_state(state_file)
    if state.get("status") == "finished":
        print(
            f"{args.run_name} has finished ({state.get('stop_reason', 'all epochs')}); "
            "nothing to resume."
        )
        return 0
    spec, names, identity, n_train, meta = task.describe_data(label_dir)
    if state.get("dataset") not in (None, identity):  # checked again in plan_start
        raise SystemExit(f"the run was trained on another dataset ({state['dataset']})")
    commit = git_commit()

    setup_environment(run_dir)
    import torch
    import ultralytics
    import wandb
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
    StripTrainer = task.trainer_class()

    last = run_dir / "weights" / "last.pt"
    ckpt = read_checkpoint(last) if last.exists() else None
    start = plan_start(state, ckpt, identity, names, args.restart)
    resume = start["kind"] == "resume"
    model_path = initial_model(args.model, ul_dir, resume)  # before the working folder changes
    if start["kind"] == "restart":
        old = run_dir / "weights"
        if old.exists():
            old.rename(run_dir / f"weights.abandoned-{time.strftime('%Y%m%d-%H%M%S')}")
        previous = state.get("previous_wandb_run_ids", []) + [state.get("wandb_run_id")]
        state = {"previous_wandb_run_ids": [i for i in previous if i]}
    replayed = None
    if resume and state.get("last_logged_step", 0) > start["step"]:
        # A crash after the last checkpoint: W&B already holds these steps once.
        replayed = [start["step"] + 1, state["last_logged_step"]]
        print(f"W&B holds steps up to {replayed[1]}; steps {replayed} will be logged again")
    state |= {"dataset": identity, "status": "running", "global_step": start["step"]}
    state.pop("stop_reason", None)
    state["last_logged_step"] = start["step"]

    # Dataset file with an absolute path, kept in the run folder.
    import yaml

    spec["path"] = str(label_dir)
    data_yaml = run_dir / "data.yaml"
    tmp = run_dir / f".data.yaml.tmp-{os.getpid()}"
    tmp.write_text(yaml.safe_dump(spec, sort_keys=False))
    publish_file(tmp, data_yaml)

    groups = task.groups(names)  # fails before training if a class has no group
    batch = ckpt["batch"] if resume else args.batch
    steps_per_epoch = math.ceil(n_train / batch)
    epochs = args.epochs
    if args.max_steps and not epochs:
        epochs = math.ceil(args.max_steps / steps_per_epoch)
    if not epochs and not resume:
        epochs = DEFAULT_EPOCHS
    workers = args.workers if args.workers is not None else default_workers()

    task.setup(label_dir, spec)
    samples = task.samples(label_dir, spec)
    gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"
    config = {
        "dataset": str(label_dir),
        "dataset_identity": identity,
        "dataset_report": dataset_report(label_dir),
        "label_set": label_dir.name,
        "num_classes": len(names),
        "num_train_strips": n_train,
        "imgsz": task.imgsz,
        "batch_shape": "one fixed shape: tallest x widest strip rounded up to stride 32",
        "rect": True,
        "batch": batch,
        "epochs": epochs,
        "max_steps": args.max_steps,
        "workers": workers,
        "augmentation": task.augment,
        "scan_damage": task.damage.describe() if task.damage is not None else None,
        "max_det": task.max_det,
        "optimizer": {k: getattr(args, k) for k in OPTIMIZER},
        "bn_reestimation": f"EMA BatchNorm statistics re-estimated on {task.bn_images} fixed "
        "training images before every validation",
        "main/train_loss": "backpropagated objective per image (one-to-many and one-to-one "
        f"heads, weighted), mean of the last {LOG_EVERY} steps",
        "model": model_path,
        "ultralytics_version": ultralytics.__version__,
        "torch_version": torch.__version__,
        "git_commit": commit,
        "slurm_job_id": os.environ.get("SLURM_JOB_ID"),
        "gpu": gpu,
        "run_dir": str(run_dir),
        "sample_strips": {
            k: [Path(e).name if isinstance(e, str) else e[0] for e in v] for k, v in samples.items()
        },
        **task.config(),
    }
    run = wandb.init(
        entity=WANDB_ENTITY,
        project=WANDB_PROJECT,
        name=args.run_name,
        id=start["wandb_run_id"],
        resume="must" if resume else None,
        tags=["smoke"] if args.run_name.startswith("smoke-") else None,
        dir=str(run_dir / "wandb"),
        config=None if resume else config,
        allow_val_change=True,
    )
    state["wandb_run_id"] = run.id
    write_json_atomic(state_file, state)
    run.define_metric("trainer/global_step")
    run.define_metric("*", step_metric="trainer/global_step")
    if resume:
        resumes = run.config.get("resumes", []) + [
            {
                "slurm_job_id": os.environ.get("SLURM_JOB_ID"),
                "restart_count": os.environ.get("SLURM_RESTART_COUNT"),
                "from_step": start["step"],
                "from_epoch": start["epoch"],
                "git_commit": commit,
                "replayed_steps": replayed,
            }
        ]
        run.config.update({"resumes": resumes}, allow_val_change=True)

    logger = WandbLogger(run, names, groups, meta, run_dir, state, samples, start, task)
    logger.max_steps = args.max_steps
    StripTrainer.hooks = logger
    StripTrainer.task = task
    if (run_dir / STOP_FILE).exists():
        print(f"{run_dir / STOP_FILE} exists: the run stops at the end of its first epoch")

    os.chdir(run_dir)  # anything Ultralytics writes relative to the working folder lands in the run
    yolo = YOLO(str(last if resume else model_path))
    for event in (
        "on_pretrain_routine_end",
        "on_train_start",
        "on_train_epoch_start",
        "on_train_batch_end",
        "on_train_epoch_end",
        "on_fit_epoch_end",
    ):
        yolo.add_callback(event, getattr(logger, event))

    common = dict(trainer=StripTrainer, data=str(data_yaml), workers=workers)
    if epochs:
        common["epochs"] = epochs
    if resume:
        yolo.train(resume=True, **common)
    else:
        yolo.train(
            **common,
            project=str(run_dir.parent),
            name=args.run_name,
            exist_ok=True,
            imgsz=task.imgsz,
            rect=True,
            batch=args.batch,
            patience=0,  # no early stopping
            plots=False,
            save_period=-1,  # keep only last.pt and best.pt
            seed=0,
            **{k: getattr(args, k) for k in OPTIMIZER},
            **({"max_det": task.max_det} if task.max_det else {}),
            **task.augment,
        )
    trainer = yolo.trainer
    if torch.cuda.is_available():
        peak = torch.cuda.max_memory_reserved() / 2**30
        run.summary["peak_gpu_mem_reserved_gb"] = peak
        print(f"peak GPU memory reserved: {peak:.1f} GiB at batch {batch}")

    if trainer.stopped_early:
        # Confirm that the published last.pt is the resumable checkpoint of this step.
        saved = read_checkpoint(last)
        ok = saved["resumable"] and saved["meta"].get("step") == logger.step
        ok = ok and saved["meta"].get("generation") == logger.generation
        if not ok:
            raise SystemExit(f"{last} is not the resumable checkpoint of step {logger.step}")
        state["status"] = "stopped"
        state["stop_reason"] = logger.stop_reason
        logger.save_state()
        if logger.stop_reason == "stop request":
            (run_dir / STOP_FILE).unlink(missing_ok=True)
        print(f"stopped at step {logger.step} ({logger.stop_reason}); last.pt is resumable")
        run.finish()
        return EXIT_STOPPED
    (run_dir / STOP_FILE).unlink(missing_ok=True)
    print(f"finished at step {logger.step} ({logger.stop_reason or 'all epochs'})")
    run.finish()
    return 0


if __name__ == "__main__":
    sys.exit(main())
