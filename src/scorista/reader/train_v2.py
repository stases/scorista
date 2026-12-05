"""Train the second symbol reader (reader input version 2) on rendered pages, with the shared
trainer of the first reader.

    python -m scorista.reader.train_v2 --run-name <name> [--sets m1-quartets-v2[:weight] ...]
        [--mix clean=0.2,engraved_inked_full=0.5,engraved_inked_low=0.2,scan_low=0.1]
        [--model <weights>] [--sample-every N] [--epoch-strips N] [options of scorista.reader.train]

Runs live in `$SCORISTA_DATA/runs/reader-v2/<run name>`; stopping, resuming, atomic checkpoints,
the BatchNorm re-estimation (on training strips drawn with fixed seeds, damage included), the
half-of-best stop and the W&B sections are those of `scorista.reader.train`.

Data (`strips_v2`): strips cut on the fly from the rendered sets (`$SCORISTA_DATA/rendered/<set>`,
pages of `render_train` scores for training, of `render_validation` for validation, by
splits/quartets.tsv), damaged by a preset drawn from the mix for every sample from (seed, epoch,
position in the epoch). Several sets share an epoch by their weights. Ultralytics' augmentation
is off; the damage replaces it.

Ignore regions: Ultralytics 8.4.226 has none for detection training (only its COCO evaluation
skips crowd annotations). Here the classification loss of an anchor point inside an ignore
region that is not assigned to a target is masked (both heads), and validation drops detections
that lie mostly inside an ignore region (intersection over the detection's area >= IGNORE_IOA)
and match no target (IoU >= 0.5); `val*/ignored_detections` counts them.

Validation: `N_VAL` fixed strips of the validation pages, clean (`main/`, `val/`, `groups/`) and
with one fixed-seed damage draw per preset (`val_<preset>/`, and their mean in `main/damaged_*`).

Real scans: every REAL_EVERY epochs, and once after the last (on best.pt), the trainer submits
jobs/real_check.sbatch on a copy of the checkpoint, a job of its own; its results come back as
files (`scorista.reader.real_results`) that the trainer logs at the next epoch end (`real/*`,
by `real/epoch`). The check of best.pt ends after training; log it afterwards with
`python -m scorista.reader.train_v2 --log-real <run name>` (on delta, in the training env).

Initial weights: `--model` (default the first reader, `FIRST_READER`); every layer whose shape
matches is loaded, the detection head only when the class list is the same (otherwise it starts
from Ultralytics' initialisation). `--model yolo26s.pt` starts from the COCO weights. What was
loaded goes to the W&B config (`init_weights`).
"""

from __future__ import annotations

import hashlib
import json
import multiprocessing
import os
import sys
from copy import copy
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from scorista.reader import strips_v2 as sv
from scorista.reader import train as shared
from scorista.reader.diagnostics import (
    GROUPS_V2,
    PER_CLASS_COLUMNS,
    class_groups,
    group_scores,
    per_class_rows,
)
from scorista.reader.train_positions import ClassInfo

RUN_ROOT = "reader-v2"
SETS = (("m1-quartets-v2", 1.0),)
FIRST_READER = "weights/first-reader/ds2-strips-positions-yolo26s-best-final.pt"  # in data root
BATCH = 32
N_VAL = 2000  # fixed validation strips, each validated clean and once per preset
VAL_PRESETS = ("engraved_inked_full", "engraved_inked_low", "scan_low")
VAL_SETS = ("clean", *VAL_PRESETS)
VAL_WORKERS = 4  # loader workers of each damaged validation set
SEED = 0  # training draws: (SEED, epoch, position in the epoch)
VAL_SEED = 1  # validation draws: (VAL_SEED, preset, strip)
BN_SEED = 2  # BatchNorm strips: (BN_SEED, strip), presets from the mix
IGNORE_IOA = 0.5
REAL_EVERY = 10  # epochs between real-scan checks (and one at the end, on best.pt)
REAL_CHECK_JOB = Path(__file__).resolve().parents[3] / "jobs" / "real_check.sbatch"
N_SAMPLES = 3  # logged sample strips per split
AUGMENT = {**shared.AUGMENT, "degrees": 0.0, "translate": 0.0, "scale": 0.0, "hsv_v": 0.0}
CODE = [
    Path(sv.__file__),
    Path(__file__),
    *sorted((Path(sv.__file__).parents[1] / "cells").glob("*.py")),
    *sorted((Path(sv.__file__).parents[1] / "damage").glob("*.py")),
    Path(sv.__file__).parents[1] / "scanaug.py",
]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def submit_real_check(weights: Path, run_dir: Path, run_id: str, epoch: int) -> None:
    """Copy `weights` beside the run's weights (`$SCORISTA_DATA/weights/reader-v2/<run>/`) and
    submit `jobs/real_check.sbatch <copy> <W&B run id> <epoch>`, the comparison of the real
    validation scans with their MusicXML, as a job of its own: training does not wait for it.
    Nothing happens while the job script does not exist; a failure is printed, never raised."""
    import shutil
    import subprocess
    from tempfile import NamedTemporaryFile

    script = REAL_CHECK_JOB
    if not script.exists():
        return
    try:
        folder = shared.data_root() / "weights" / RUN_ROOT / run_dir.name
        folder.mkdir(parents=True, exist_ok=True)
        prefix = f"epoch_{epoch:03d}_{weights.stem}_"
        with NamedTemporaryFile(dir=folder, prefix=prefix, suffix=".pt", delete=False) as snapshot:
            with weights.open("rb") as source:
                shutil.copyfileobj(source, snapshot)
        copy = Path(snapshot.name)
        logs = os.environ.get("SCORISTA_LOGS", str(Path.home() / "scorista-logs"))
        cmd = ["sbatch", "-o", f"{logs}/%x-%j.out", str(script), str(copy), run_id, str(epoch)]
        out = subprocess.run(cmd, cwd=script.parents[1], capture_output=True, text=True, timeout=60)
        print(f"real check for epoch {epoch}: {(out.stdout or out.stderr).strip()}", flush=True)
    except Exception as e:  # the check must never stop training
        print(f"real check for epoch {epoch} not submitted: {type(e).__name__}: {e}", flush=True)


def log_real_results(run, trainer_step: int) -> int:
    """Deliver pending epochs under the trainer's run lock.

    Reserve the W&B history step before sending. After an interruption, reuse that step or
    inspect its committed row before sending at a later step. Older jobs have no reservation.
    """
    from scorista.reader import real_results

    waiting = real_results.pending(shared.data_root(), run.id)
    history = None
    recorded = None
    done = 0
    for path, metrics in waiting:
        epoch = metrics["real/epoch"]
        reservation = path.with_suffix(".step")
        previous = json.loads(reservation.read_text())["step"] if reservation.exists() else None
        step = run.step
        if run.resumed or previous is not None:
            import wandb

            try:
                if history is None:
                    history = wandb.Api().run(run.path)
                if previous is None:
                    # An older trainer could have sent this file without saving a reservation.
                    if recorded is None:
                        recorded = {
                            row["real/epoch"]
                            for row in history.scan_history(
                                keys=["real/epoch", "real/noteheads/right_position"],
                                use_cache=False,
                            )
                        }
                    delivered = epoch in recorded
                else:
                    row = next(
                        iter(
                            history.scan_history(
                                min_step=previous, max_step=previous + 1, use_cache=False
                            )
                        ),
                        {},
                    )
                    if not row and previous < step:
                        print(
                            f"waiting for W&B history at step {previous} for epoch {epoch}",
                            flush=True,
                        )
                        continue
                    delivered = (
                        row.get("real/epoch") == epoch and "real/noteheads/right_position" in row
                    )
                    step = max(previous, step)
            except Exception as exc:
                print(f"real-scan results waiting for run history: {exc}", flush=True)
                return done
            if delivered:
                real_results.mark_logged(path)
                continue
        shared.write_json_atomic(reservation, {"step": step})
        run.log({"trainer/global_step": trainer_step, **metrics}, step=step, commit=True)
        real_results.mark_logged(path)
        done += 1
    return done


def notehead_meta(names: dict[int, str]) -> dict[int, ClassInfo]:
    """ClassInfo of every class: kind, type and position decoded from the name."""
    from scorista.reader.deepscores_strips import kind_of

    return {i: ClassInfo(n, *kind_of(n)) for i, n in names.items()}


def _iou(a: np.ndarray, b: np.ndarray, over_a: bool = False) -> np.ndarray:
    """Pairwise IoU of xyxy boxes (rows of a against rows of b), or intersection over the
    area of a."""
    lo = np.maximum(a[:, None, :2], b[None, :, :2])
    hi = np.minimum(a[:, None, 2:], b[None, :, 2:])
    inter = np.clip(hi - lo, 0, None).prod(-1)
    area_a = (a[:, 2:] - a[:, :2]).prod(-1)[:, None]
    if over_a:
        return inter / np.maximum(area_a, 1e-9)
    union = area_a + (b[:, 2:] - b[:, :2]).prod(-1)[None, :] - inter
    return inter / np.maximum(union, 1e-9)


def forgiven(det, det_cls, score, gt, gt_cls, ignore) -> np.ndarray:
    """The detections validation drops as lying in an ignore region: those with at least
    IGNORE_IOA of their area in one ignore box that are not the scored match of a target.
    Matching is the scored one: class-aware and one-to-one, by descending score, IoU >= 0.5.
    So a wrong-class detection or a duplicate on a target inside an ignore box is dropped too
    (it may belong to the ignored mark), and a matched detection always counts."""
    det_cls, gt_cls = np.ravel(det_cls), np.ravel(gt_cls)
    matched = np.zeros(len(det), bool)
    if len(gt):
        iou = _iou(det, gt)
        taken = np.zeros(len(gt), bool)
        for i in np.argsort(-np.asarray(score), kind="stable"):
            ok = (gt_cls == det_cls[i]) & ~taken & (iou[i] >= 0.5)
            if ok.any():
                j = int(np.argmax(np.where(ok, iou[i], -1)))
                taken[j] = matched[i] = True
    inside = _iou(det, ignore, over_a=True).max(1) >= IGNORE_IOA if len(ignore) else matched & False
    return inside & ~matched


def _page_strips(args):
    return sv.page_strips(*args)


def strips_of(folders: list[Path], split: str, workers: int) -> list[list[sv.StripRef]]:
    """The strips of every page, per page, in page order."""
    with multiprocessing.get_context("fork").Pool(workers) as pool:
        return pool.map(_page_strips, [(f, split) for f in folders], chunksize=16)


class ReaderV2Task(shared.Task):
    run_root = RUN_ROOT
    batch = BATCH
    augment = AUGMENT
    received_every = 2 * shared.SAMPLE_EVERY

    def __init__(self, sets=SETS, mix=sv.MIX, epoch_strips=None):
        self.sets = [(name, float(w)) for name, w in sets]
        self.mix = dict(mix)
        self.epoch_strips = epoch_strips  # only the first strips of every epoch (smoke runs)
        self.loaders = {}  # damaged validation loaders, built at the first validation
        self.real_metric_defined = False
        if set(self.mix) - set(VAL_SETS):
            raise SystemExit(f"mix {self.mix}: presets are clean and {VAL_PRESETS}")
        try:
            sv.check_weights(self.mix.values(), [None] * len(self.mix), "mix")
            sv.check_weights(self.weights, [None] * len(self.sets), "set")
        except ValueError as e:
            raise SystemExit(str(e)) from None

    # --- data ----------------------------------------------------------------------------------

    def describe_data(self, label_dir: Path):
        root = shared.data_root() / "rendered"
        workers = max(1, min(16, multiprocessing.cpu_count()))
        self.train_pages, self.val = [], []
        manifests = []
        for name, _ in self.sets:
            folder = root / name
            per_page = strips_of(sv.set_pages(folder, "train"), "train", workers)
            self.train_pages.append(per_page)
            val = [
                r for page in strips_of(sv.set_pages(folder, "val"), "val", workers) for r in page
            ]
            self.val += val
            manifests.append(sha256((folder / "manifest.jsonl").read_bytes()))
        # One flat index over all sets; epoch_order hands out indices into it.
        self.train, offset, self.page_index = [], 0, []
        for per_page in self.train_pages:
            pages = []
            for strips in per_page:
                pages.append(list(range(offset, offset + len(strips))))
                self.train += strips
                offset += len(strips)
            self.page_index.append(pages)
        pick = np.random.default_rng(VAL_SEED).choice(
            len(self.val), min(N_VAL, len(self.val)), False
        )
        self.val = sorted((self.val[i] for i in pick), key=lambda r: (r.page, r.staff, r.piece))
        self.epoch_length = len(sv.epoch_order(self.page_index, self.weights, SEED, 0))
        if self.epoch_strips:
            self.epoch_length = min(self.epoch_length, self.epoch_strips)
        names = dict(enumerate(sv.CLASSES))
        self.meta = notehead_meta(names)
        data = {"sets": self.sets, "manifests": manifests, "mix": self.mix, "n_val": len(self.val)}
        data["epoch_strips"] = self.epoch_length
        identity = {
            "data_sha256": sha256(json.dumps(data, sort_keys=True).encode()),
            "vocabulary_sha256": shared.sha256_text(json.dumps(list(sv.CLASSES))),
            "code_sha256": sha256(b"".join(p.name.encode() + p.read_bytes() for p in CODE)),
        }
        # Ultralytics checks that train and val exist; the datasets ignore these paths.
        spec = {"train": str(label_dir), "val": str(label_dir), "names": names}
        print(
            f"{len(self.train)} training strips on {sum(map(len, self.page_index))} pages, "
            f"{len(self.val)} validation strips; epoch of {self.epoch_length}",
            flush=True,
        )
        return spec, names, identity, self.epoch_length, self.meta

    @property
    def weights(self):
        return [w for _, w in self.sets]

    def trainer_class(self):
        return v2_classes(self).V2Trainer

    def groups(self, names: dict[int, str]) -> dict[int, str]:
        return class_groups(names, GROUPS_V2)

    def samples(self, label_dir: Path, spec: dict) -> dict:
        """Fixed strips: clean validation strips, one damaged per validation preset, and
        training strips with the mix, each with its references."""
        ids = {n: i for i, n in enumerate(sv.CLASSES)}
        rng = np.random.default_rng(shared.SAMPLE_SEED)
        out = {"val": [], "val_damaged": [], "train": []}
        val = [self.val[i] for i in rng.choice(len(self.val), N_SAMPLES, replace=False)]
        train = [self.train[i] for i in rng.choice(len(self.train), N_SAMPLES, replace=False)]
        jobs = [("val", r, "clean") for r in val]
        jobs += [("val_damaged", r, p) for r, p in zip(val, VAL_PRESETS, strict=False)]
        jobs += [("train", r, sv.draw_preset(rng, self.mix)) for r in train]
        for split, ref, preset in jobs:
            s = sv.make_strip(sv.Page.load(ref.page), ref, preset, rng, ids)
            caption = f"{Path(ref.page).parent.parent.parent.name} {ref.staff}:{ref.piece} {preset}"
            rgb = np.repeat(s.image[:, :, None], 3, axis=2)
            out[split].append((caption, rgb, [(ids[n], b) for n, b in s.targets]))
        return out

    # --- logging -------------------------------------------------------------------------------

    def batch_scalars(self, records: list[dict]) -> dict:
        """Section `train`: presets drawn, scan staff space, targets and ignore regions per
        reason, summed over the strips since the last log; for the inked presets the share of
        strips drawn again for heavy staff lines, the share still above the bound, and the
        staff-line thickness (median, thickest tenth)."""
        out = {
            f"train/strips_{p}": sum(r["preset"] == p for r in records) / len(records)
            for p in self.mix
        }
        for key in sv.COUNTS:
            out[f"train/{key}"] = sum(r["counts"][key] for r in records)
        inked = [r for r in records if r["preset"] in sv.versions.PRINTED]
        if inked:
            lines = np.array([r["line"] for r in inked], float)
            out["train/inked_redraw_share"] = float(np.mean([r["redraws"] > 0 for r in inked]))
            out["train/inked_heavy_share"] = float(np.mean(lines > sv.versions.MAX_LINE))
            out["train/inked_line_p50"] = float(np.nanmedian(lines))
            out["train/inked_line_p90"] = float(np.nanpercentile(lines, 90))
        space = np.array([r["staff_space"] for r in records])
        out["train/scan_staff_space_p05"] = float(np.percentile(space, 5))
        out["train/scan_staff_space_p95"] = float(np.percentile(space, 95))
        return out

    def config(self) -> dict:
        return {
            "rendered_sets": self.sets,
            "damage_mix": self.mix,
            "cut": {
                "staff_space_px": sv.PARAMS.staff_space,
                "margin_staff_spaces": sv.PARAMS.vertical_margin,
                "max_width": sv.PARAMS.max_width,
                "overlap": sv.PARAMS.overlap,
                "min_visible": sv.PARAMS.min_visible,
            },
            "ink_kept_min": sv.INK_KEPT_MIN,
            "strips_per_page_run": sv.GROUP,
            "training_strips": len(self.train),
            "validation_strips": len(self.val),
            "validation_presets": list(VAL_SETS),
            "ignore": "classification loss masked at unassigned anchor points inside ignore "
            f"boxes; validation drops detections with IoA >= {IGNORE_IOA} in an ignore box "
            "that match no target",
            "seeds": {"train": SEED, "validation": VAL_SEED, "batchnorm": BN_SEED},
        }

    def on_validation(self, trainer, logger) -> dict:
        """Each damaged validation set through the same validator: section `val_<preset>`, and
        the mean over presets in `main/damaged_*`. Every REAL_EVERY epochs the real-scan check
        is submitted on a copy of this epoch's checkpoint (`submit_real_check`)."""
        import wandb

        if not self.real_metric_defined:
            logger.run.define_metric("real/*", step_metric="real/epoch")
            self.real_metric_defined = True
        log_real_results(logger.run, logger.step)
        if (trainer.epoch + 1) % REAL_EVERY == 0:
            last = logger.run_dir / "weights" / "last.pt"
            submit_real_check(last, logger.run_dir, logger.run.id, trainer.epoch + 1)

        from scorista.reader.train_positions import summarize

        out = {"val/ignored_detections": trainer.validator.ignored}
        means = {}
        for preset in VAL_PRESETS:
            if preset not in self.loaders:
                self.loaders[preset] = trainer.validation_loader(preset)
            v = trainer.get_validator()
            v.dataloader, v.notehead_meta = self.loaders[preset], self.meta
            m = v(trainer=trainer)
            p, r = m["metrics/precision(B)"], m["metrics/recall(B)"]
            s = summarize(v.notehead_results)
            scalars = {
                "mAP50": m["metrics/mAP50(B)"],
                "mAP50-95": m["metrics/mAP50-95(B)"],
                "precision": p,
                "recall": r,
                "F1": 2 * p * r / (p + r) if p + r > 0 else 0.0,
                "notehead_position_accuracy": s["position_accuracy"],
                "notehead_recall": s["recall"],
                "ignored_detections": v.ignored,
            }
            for g, gs in group_scores(*v.class_counts, logger.groups).items():
                scalars[f"{g}_F1"], scalars[f"{g}_recall"] = gs["F1"], gs["recall"]
            box = v.metrics.box
            ap50 = {int(c): float(box.ap50[k]) for k, c in enumerate(box.ap_class_index)}
            ap = {int(c): float(box.all_ap[k].mean()) for k, c in enumerate(box.ap_class_index)}
            rows = per_class_rows(logger.names, logger.groups, *v.class_counts, ap50, ap)
            out |= {f"val_{preset}/{k}": x for k, x in scalars.items()}
            out[f"val_{preset}/per_class"] = wandb.Table(columns=PER_CLASS_COLUMNS, data=rows)
            for k in ("mAP50-95", "F1", "notehead_position_accuracy"):
                means.setdefault(k, []).append(scalars[k])
        out |= {f"main/damaged_{k}": float(np.mean(v)) for k, v in means.items()}
        return out


def v2_classes(task: ReaderV2Task):
    """Dataset, validator and trainer of the second reader (defined here: torch on demand)."""
    import torch
    import torch.nn.functional as F
    from ultralytics.data import build_dataloader
    from ultralytics.data.dataset import YOLODataset
    from ultralytics.nn.tasks import DetectionModel
    from ultralytics.utils import LOGGER
    from ultralytics.utils.loss import E2ELoss, v8DetectionLoss
    from ultralytics.utils.tal import make_anchors
    from ultralytics.utils.torch_utils import intersect_dicts

    _, StripValidator, StripTrainer, _ = shared.strip_classes()
    ids = {n: i for i, n in enumerate(sv.CLASSES)}
    shape = (sv.INPUT_HEIGHT, sv.INPUT_WIDTH)

    class RenderedStrips(YOLODataset):
        """Strips made on the fly (strips_v2.make_strip), one batch shape (416 x 1280, the strip
        in the middle as in inference). Training draws (SEED, epoch, slot) from MixSampler; a
        copy without augmentation (the BatchNorm view) draws (BN_SEED, index) with the mix; a
        validation set draws (VAL_SEED, preset, index) with its one preset."""

        def __init__(self, refs, preset=None, **kwargs):
            self.refs, self.preset = refs, preset
            self.epoch = self.slot = None
            self.pages = {}  # the pages this worker read last, oldest first
            sv.widen_texture_cache()
            super().__init__(img_path="", **kwargs)

        def get_img_files(self, img_path):
            return [f"{r.page}/{r.staff}:{r.piece}" for r in self.refs]

        def get_labels(self):
            empty = dict(
                shape=shape,
                cls=np.zeros((0, 1), np.float32),
                bboxes=np.zeros((0, 4), np.float32),
                segments=[],
                keypoints=None,
                normalized=True,
                bbox_format="xywh",
            )
            return [{**empty, "im_file": f} for f in self.im_files]

        def set_rectangle(self):
            self.batch_shapes = np.array([shape])
            self.batch = np.zeros(len(self.labels), dtype=int)

        def build_transforms(self, hyp):
            """Validation transforms always (LetterBox, a no-op at the batch shape, and Format):
            Ultralytics' augmentation would rescale strips and filter thin boxes."""
            augment, self.augment = self.augment, False
            try:
                return super().build_transforms(hyp)
            finally:
                self.augment = augment

        def __getitem__(self, index):
            if isinstance(index, tuple):  # (index, epoch, slot) from MixSampler
                index, self.epoch, self.slot = index
            return super().__getitem__(index)

        def get_image_and_label(self, index):
            ref = self.refs[index]
            if self.preset is not None:
                rng = np.random.default_rng([VAL_SEED, VAL_SETS.index(self.preset), index])
                preset = self.preset
            else:
                if self.augment and self.epoch is None:
                    raise RuntimeError("training strips need (epoch, slot) from MixSampler")
                seed = [SEED, self.epoch, self.slot] if self.augment else [BN_SEED, index]
                rng = np.random.default_rng(seed)
                preset = sv.draw_preset(rng, task.mix)
            page = self.pages.pop(ref.page, None) or sv.Page.load(ref.page)
            self.pages[ref.page] = page  # a batch holds about batch / GROUP pages
            while len(self.pages) > max(2, self.batch_size // sv.GROUP + 2):
                self.pages.pop(next(iter(self.pages)))
            s = sv.make_strip(page, ref, preset, rng, ids)
            h, w = shape
            b = np.array([box for _, box in s.targets], np.float32).reshape(-1, 4)
            xywh = np.column_stack([(b[:, :2] + b[:, 2:]) / 2, b[:, 2:] - b[:, :2]])
            label = {
                **self.labels[index],
                "cls": np.array([[ids[n]] for n, _ in s.targets], np.float32).reshape(-1, 1),
                "bboxes": (xywh / [w, h, w, h]).astype(np.float32),
                "img": np.repeat(s.image[:, :, None], 3, axis=2),
                "ori_shape": shape,
                "resized_shape": shape,
                "ratio_pad": (1.0, 1.0),
                "rect_shape": self.batch_shapes[0],
                "ignore": np.array(s.ignore, np.float32).reshape(-1, 4),
                "damage": {**s.record, "counts": s.counts},
            }
            label.pop("shape")
            return self.update_labels_info(label)

    class MixSampler(torch.utils.data.Sampler):
        """`strips_v2.epoch_order` per epoch, yielding (index, epoch, slot). The first pass is
        epoch `first_epoch()`, read when the loader starts (after a resume has set it); every
        further pass is the next epoch. Runs stop only at epoch ends."""

        def __init__(self, first_epoch, block):
            self.first_epoch, self.block, self.epoch = first_epoch, block, None

        def __len__(self):
            return task.epoch_length

        def __iter__(self):
            self.epoch = self.first_epoch() if self.epoch is None else self.epoch + 1
            order = sv.epoch_order(task.page_index, task.weights, SEED, self.epoch, self.block)
            for slot, i in enumerate(order[: task.epoch_length]):
                yield i, self.epoch, slot

    def ignore_mask(feats, strides, ignore, device) -> torch.Tensor:
        """(batch, anchors) True where an anchor point lies inside an ignore box of its image."""
        points, stride = make_anchors(feats, strides, 0.5)
        xy = points * stride  # input pixels
        mask = torch.zeros(len(ignore), len(xy), dtype=torch.bool, device=device)
        for i, boxes in enumerate(ignore):
            if len(boxes):
                b = torch.as_tensor(boxes, device=device, dtype=xy.dtype)
                inside = (xy[None, :, :] >= b[:, None, :2]) & (xy[None, :, :] <= b[:, None, 2:])
                mask[i] = inside.all(-1).any(0)
        return mask

    class MaskedBCE(torch.nn.Module):
        """BCE with logits (no reduction) that is zero at the anchor points in `mask` that the
        assigner did not make foreground (`fg`): no penalty for what lies in an ignore region,
        and every assigned point keeps its loss, also with a target score of zero."""

        mask = None  # (batch, anchors) inside an ignore box
        fg = None  # (batch, anchors) the assigner's foreground mask of this call

        def forward(self, pred, target):
            loss = F.binary_cross_entropy_with_logits(pred, target, reduction="none")
            if self.mask is None:
                return loss
            return loss.masked_fill((self.mask & ~self.fg)[..., None], 0.0)

    class IgnoringLoss(v8DetectionLoss):
        """v8DetectionLoss whose classification loss skips ignore regions (batch key
        `ignore`: per image an array of xyxy boxes in input pixels). The normalisation by the
        sum of target scores is Ultralytics' own."""

        def __init__(self, model, tal_topk=10, tal_topk2=None):
            super().__init__(model, tal_topk, tal_topk2)
            self.bce = MaskedBCE()
            # the assigner's foreground mask (its fourth output) reaches the BCE of the same call;
            # a bound method, so that a deep copy (the EMA model's criterion) hooks its own copy
            self.assigner.register_forward_hook(self._foreground)

        def _foreground(self, _module, _inputs, out):
            self.bce.fg = out[3].bool()

        def loss(self, preds, batch):
            ignore = batch.get("ignore")
            if ignore is not None and any(len(b) for b in ignore):
                self.bce.mask = ignore_mask(preds["feats"], self.stride, ignore, self.device)
            try:
                return super().loss(preds, batch)
            finally:
                self.bce.mask = self.bce.fg = None

    def install_criterion(model) -> None:
        """The masked criterion, keeping the one-to-many weight schedule of the one it
        replaces (a resume builds Ultralytics' own first)."""
        old = getattr(model, "criterion", None)
        new = E2ELoss(model, loss_fn=IgnoringLoss)
        if old is not None:
            new.updates, new.o2m, new.o2o = old.updates, old.o2m, old.o2o
        model.criterion = new

    class V2Validator(StripValidator):
        ignored = 0  # detections dropped as lying in an ignore region

        def build_dataset(self, img_path, mode="val", batch=None):
            raise RuntimeError("the second reader's validators get their loader from the trainer")

        def init_metrics(self, model):
            super().init_metrics(model)
            self.ignored = 0

        def update_metrics(self, preds, batch):
            kept = []
            for si, pred in enumerate(preds):
                if len(batch["ignore"][si]) and len(pred["bboxes"]):
                    gt = self._prepare_batch(si, batch)
                    drop = forgiven(
                        pred["bboxes"].float().cpu().numpy(),
                        pred["cls"].cpu().numpy(),
                        pred["conf"].float().cpu().numpy(),
                        gt["bboxes"].float().cpu().numpy(),
                        gt["cls"].cpu().numpy(),
                        np.asarray(batch["ignore"][si]),
                    )
                    self.ignored += int(drop.sum())
                    keep = torch.as_tensor(~drop, device=pred["bboxes"].device)
                    pred = {k: v[keep] for k, v in pred.items()}
                kept.append(pred)
            super().update_metrics(kept, batch)

    class V2Trainer(StripTrainer):
        def build_dataset(self, img_path, mode="train", batch=None):
            refs, preset = (task.train, None) if mode == "train" else (task.val, "clean")
            return self.strips(refs, preset, mode, batch)

        def strips(self, refs, preset, mode, batch):
            return RenderedStrips(
                refs,
                preset,
                data=self.data,
                imgsz=self.args.imgsz,
                batch_size=batch,
                augment=mode == "train",
                hyp=self.args,
                rect=True,
                cache=None,
                stride=32,
                pad=0.0,
                prefix=f"{mode}: ",
                task=self.args.task,
            )

        def get_dataloader(self, dataset_path, batch_size=16, rank=0, mode="train"):
            loader = super().get_dataloader(dataset_path, batch_size, rank, mode)
            if mode == "train":
                # The workers start on the first iteration; until then the index sampler can
                # be replaced by one that hands each sample its epoch and slot.
                assert loader.iterator is None
                loader.batch_sampler.sampler.sampler = MixSampler(lambda: self.epoch, batch_size)
            return loader

        def validation_loader(self, preset):
            ds = self.strips(task.val, preset, "val", self.batch_size * 2)
            return build_dataloader(ds, self.batch_size * 2, VAL_WORKERS, shuffle=False, rank=-1)

        def get_validator(self):
            return V2Validator(
                self.test_loader,
                save_dir=self.save_dir,
                args=copy(self.args),
                _callbacks=self.callbacks,
            )

        def get_model(self, cfg=None, weights=None, verbose=True):
            """Every tensor of `weights` whose name and shape match, the detection head only
            when the class names are the same."""
            model = DetectionModel(cfg, nc=self.data["nc"], ch=self.data["channels"], verbose=False)
            model.names = self.data["names"]
            if weights:
                src = (
                    (weights.get("ema") or weights["model"])
                    if isinstance(weights, dict)
                    else weights
                )
                same = {int(k): v for k, v in dict(src.names).items()} == dict(model.names)
                head = f"model.{len(model.model) - 1}."
                sd = {
                    k: v
                    for k, v in src.float().state_dict().items()
                    if same or not k.startswith(head)
                }
                loaded = intersect_dicts(sd, model.state_dict())
                model.load_state_dict(loaded, strict=False)
                report = {
                    "source": str(self.args.model),
                    "tensors_loaded": len(loaded),
                    "tensors_in_model": len(model.state_dict()),
                    "head": "loaded" if same else "re-initialised (class list differs)",
                }
                LOGGER.info(f"initial weights: {report}")
                if not self.args.resume:
                    import wandb

                    if wandb.run is not None:
                        wandb.run.config.update({"init_weights": report}, allow_val_change=True)
            return model

        def set_model_attributes(self):
            super().set_model_attributes()
            install_criterion(self.model)

        def resume_training(self, ckpt):
            super().resume_training(ckpt)
            install_criterion(self.model)

    return SimpleNamespace(
        RenderedStrips=RenderedStrips,
        MixSampler=MixSampler,
        V2Validator=V2Validator,
        V2Trainer=V2Trainer,
        ignore_mask=ignore_mask,
        MaskedBCE=MaskedBCE,
        IgnoringLoss=IgnoringLoss,
        install_criterion=install_criterion,
    )


def log_real_after(run_name: str) -> int:
    """Log the real-scan checks that finished after a run ended (the one on best.pt) into its
    W&B run, holding the run folder's lock so that no trainer writes at the same time."""
    import wandb

    run_dir = shared.data_root() / "runs" / RUN_ROOT / shared.check_run_name(run_name)
    lock = shared.acquire_lock(run_dir)  # noqa: F841 (held until the process exits)
    state = shared.read_state(run_dir / shared.STATE_FILE)
    shared.setup_environment(run_dir)
    run = wandb.init(
        entity=shared.WANDB_ENTITY,
        project=shared.WANDB_PROJECT,
        id=state["wandb_run_id"],
        resume="must",
        dir=str(run_dir / "wandb"),
    )
    run.define_metric("real/*", step_metric="real/epoch")
    step = state.get("global_step", 0)
    done = log_real_results(run, step)
    run.finish()
    print(f"logged {done} real-scan results into {run.id}")
    return 0


def parse_sets(values: list[str]) -> list[tuple[str, float]]:
    out = []
    for v in values:
        name, _, w = v.partition(":")
        out.append((name, float(w) if w else 1.0))
    return out


def parse_mix(value: str) -> dict[str, float]:
    return {k: float(p) for k, p in (item.split("=") for item in value.split(","))}


def main(argv=None) -> int:
    """Options besides the shared ones (whose --data is replaced by --sets)."""
    import argparse

    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--sets", nargs="+", default=[f"{n}:{w}" for n, w in SETS])
    ap.add_argument("--mix", default=",".join(f"{k}={v}" for k, v in sv.MIX.items()))
    ap.add_argument("--sample-every", type=int, default=None)
    ap.add_argument("--epoch-strips", type=int, default=None, help="shorter epochs (smoke runs)")
    ap.add_argument("--log-real", metavar="RUN", help="only log the run's finished real checks")
    ours, rest = ap.parse_known_args(sys.argv[1:] if argv is None else argv)
    if ours.log_real:
        return log_real_after(ours.log_real)
    task = ReaderV2Task(parse_sets(ours.sets), parse_mix(ours.mix), ours.epoch_strips)
    if ours.sample_every:
        task.sample_every = ours.sample_every
        task.received_every = 2 * ours.sample_every
    if "--model" not in rest:
        rest += ["--model", str(shared.data_root() / FIRST_READER)]
    data = shared.data_root() / "rendered" / task.sets[0][0]
    status = shared.main(["--data", str(data), *rest], task)
    run_dir = (
        shared.data_root() / "runs" / RUN_ROOT / shared.parse_args(["--data", "-", *rest]).run_name
    )
    state = shared.read_state(run_dir / shared.STATE_FILE)
    best = run_dir / "weights" / "best.pt"
    if (
        status == 0
        and state.get("status") == "finished"
        and best.exists()
        and not state.get("real_check_final")
    ):
        submit_real_check(best, run_dir, state["wandb_run_id"], state["checkpoint"]["epoch"] + 1)
        shared.write_json_atomic(run_dir / shared.STATE_FILE, {**state, "real_check_final": True})
    return status


if __name__ == "__main__":
    sys.exit(main())
