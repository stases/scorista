"""Fine-tune YOLO26 on rendered layout pages, with the shared trainer of the symbol reader.

    python -m scorista.layout.train --data $SCORISTA_DATA/derived/layout_pages_v0 \\
        --run-name <name> [options of scorista.reader.train]

Runs live in `$SCORISTA_DATA/runs/layout/<run name>`; stopping, resuming, checkpoints, the
BatchNorm re-estimation and the half-of-best stop are those of `scorista.reader.train`.

What differs from the reader (`LayoutTask`): pages in one batch shape up to `IMGSZ`; a version
of the page (clean or printed) and scan damage drawn for every training page in the loader
(`DAMAGE`, `scorista.layout.versions.VersionMix`; seeds from (seed, page, epoch)), which
replaces Ultralytics' augmentation; with `--clean` only a random staff space
(`scanaug.ScanDamage` with `p_clean` 1); training batches dumped as received every 1000 steps;
`max_det` above the most boxes on a dataset page; three count scores (`scorista.layout.counts`)
after every validation on the rendered validation pages (`main/`) and every `REAL_EVERY` epochs
on the 70 real validation scans (`real/`), with validation on each damaged view of the
validation pages (`val_scan_low/`, `val_inked_full/`, `val_inked_low/`); samples of 4 rendered
and 4 real pages every `SAMPLE_EVERY` steps; no `groups` section.
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

from scorista import scanaug
from scorista.layout import counts, real, versions
from scorista.reader import train as shared

IMGSZ = 1920
BATCH = 16
SAMPLE_EVERY = 500
BN_IMAGES = 256
REAL_EVERY = 2  # epochs between count scores on the real scans (from the first)
REAL_BATCH = 4
MAX_DET_MARGIN = 1.5
DAMAGE = versions.MIX_DAMAGE
DAMAGED_VIEWS = ("val_scan_low", "val_inked_full", "val_inked_low")
AUGMENT = {**shared.AUGMENT, "degrees": 0.0, "translate": 0.0, "scale": 0.0, "hsv_v": 0.0}


class LayoutTask(shared.Task):
    run_root = "layout"
    imgsz = IMGSZ
    batch = BATCH
    augment = AUGMENT
    sample_every = SAMPLE_EVERY
    bn_images = BN_IMAGES
    group_section = False
    damage = DAMAGE
    keep_predictions = True
    notehead_positions = False
    received_every = 2 * SAMPLE_EVERY

    def setup(self, label_dir: Path, spec: dict) -> None:
        meta = json.loads((label_dir / "meta.json").read_text())
        report = json.loads((label_dir / "REPORT.json").read_text())
        baked = meta["damage"].get("version")  # none in sets built before the version mix
        if baked != DAMAGE.version():
            raise SystemExit(
                f"the validation pages were damaged by another damage version ({baked}) than "
                f"training would use ({DAMAGE.version()}); rebuild the dataset"
            )
        self.staff_spaces = meta["staff_space"]
        self.meta = meta
        self.damaged = {v: label_dir / spec[v] for v in DAMAGED_VIEWS}
        self.damaged_loaders = {}
        self.most_boxes = max(report[s]["max_boxes_per_page"] for s in ("train", "val"))
        self.max_det = 100 * math.ceil(MAX_DET_MARGIN * self.most_boxes / 100)
        self.real = real.load(shared.data_root())
        print(f"{len(self.real)} real validation pages; max_det {self.max_det}", flush=True)

    def groups(self, names: dict[int, str]) -> dict[int, str]:
        return {c: "text" if n.startswith("text_") else "structure" for c, n in names.items()}

    def samples(self, label_dir: Path, spec: dict) -> dict:
        """4 fixed rendered validation pages (a quartet, a song and an orchestral page, clean,
        and a damaged quartet) and 4 fixed real pages."""
        import cv2

        pages = self.meta["pages"]
        picks = []
        for kind, folder in (
            ("quartet", spec["val"]),
            ("song", spec["val"]),
            ("orchestra", spec["val"]),
            ("quartet", spec["val_inked_full"]),
        ):
            cands = sorted(
                label_dir / folder / f"{n}.png"
                for n, p in pages.items()
                if p["kind"] == kind and (label_dir / folder / f"{n}.png").exists()
            )
            if cands:
                picks.append(str(random.Random(shared.SAMPLE_SEED).choice(cands)))
        reals = random.Random(shared.SAMPLE_SEED).sample(self.real, 4)
        return {
            "rendered": picks,
            "real": [(name, cv2.cvtColor(g, cv2.COLOR_GRAY2RGB)) for name, g, _ in reals],
        }

    def on_validation(self, trainer, logger) -> dict:
        kept = trainer.validator.kept
        pred = [counts.page_counts(p) for p, _ in kept]
        true = [counts.page_counts(t) for _, t in kept]
        out = {f"main/{k}": v for k, v in counts.count_scores(pred, true).items()}
        if trainer.epoch % REAL_EVERY == 0:
            out |= {f"real/{k}": v for k, v in self.real_scores(trainer).items()}
            for view in DAMAGED_VIEWS:
                out |= {f"{view}/{k}": v for k, v in self.damaged_scores(trainer, view).items()}
        return out

    def damaged_scores(self, trainer, view: str) -> dict:
        """The training validation on a damaged view of the validation pages."""
        if view not in self.damaged_loaders:
            self.damaged_loaders[view] = trainer.get_dataloader(
                str(self.damaged[view]), trainer.batch_size * 2, rank=-1, mode="val"
            )
        v = trainer.get_validator()
        v.dataloader, v.keep_predictions = self.damaged_loaders[view], True
        m = v(trainer=trainer)
        p, r = m["metrics/precision(B)"], m["metrics/recall(B)"]
        pred = [counts.page_counts(d) for d, _ in v.kept]
        true = [counts.page_counts(t) for _, t in v.kept]
        return {
            "mAP50": m["metrics/mAP50(B)"],
            "mAP50-95": m["metrics/mAP50-95(B)"],
            "precision": p,
            "recall": r,
            "F1": 2 * p * r / (p + r) if p + r > 0 else 0.0,
            **counts.count_scores(pred, true),
        }

    def real_scores(self, trainer) -> dict:
        import cv2

        ema = trainer.ema.ema
        ema.set_head_attr(max_det=self.max_det)  # the one-to-one head keeps its top max_det
        end2end = getattr(ema, "end2end", False)
        pred = []
        for i in range(0, len(self.real), REAL_BATCH):
            chunk = [
                cv2.cvtColor(g, cv2.COLOR_GRAY2RGB) for _, g, _ in self.real[i : i + REAL_BATCH]
            ]
            for d in shared.eval_inference(ema, chunk, end2end, self.max_det):
                d = d[d[:, 4].argsort()[::-1]]
                pred.append(counts.page_counts([(int(r[5]), tuple(r[:4])) for r in d]))
        return counts.count_scores(pred, [t for _, _, t in self.real])

    def config(self) -> dict:
        return {
            "dataset_damage": self.meta["damage"],
            "damage_in_training": self.damage.describe(),
            "rescale_staff_space_px": list(self.damage.staff_space),
            "max_det_from": f"{MAX_DET_MARGIN} x the most boxes on a page ({self.most_boxes})",
            "real_pages": len(self.real),
            "real_staff_space_px": real.STAFF_SPACE,
            "real_every_epochs": REAL_EVERY,
            "count_scores": "systems_exact: share of pages with the right number of systems; "
            "staves_exact: share of true systems with the right number of staff rows (on pages "
            "with the right number of systems); bars_exact: share of true staff rows with the "
            "right number of bars (in systems with the right number of staves); detections "
            f"with score >= {shared.SAMPLE_SCORE_MIN}",
        }


def main(argv=None) -> int:
    """Options besides the shared ones: `--clean` trains on clean pages (the random staff
    space only, no print, no other damage step); `--sample-every N` logs samples every N
    steps and dumps received batches every 2N (for smoke runs; default SAMPLE_EVERY)."""
    argv = list(sys.argv[1:] if argv is None else argv)
    task = LayoutTask()
    if "--clean" in argv:
        argv.remove("--clean")
        task.damage = scanaug.ScanDamage(DAMAGE.staff_space, p_clean=1.0, seed=DAMAGE.seed)
    if "--sample-every" in argv:
        i = argv.index("--sample-every")
        task.sample_every = int(argv[i + 1])
        task.received_every = 2 * task.sample_every
        del argv[i : i + 2]
    return shared.main(argv, task)


if __name__ == "__main__":
    sys.exit(main())
