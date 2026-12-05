"""Results of the real-scan check (`jobs/real_check.sbatch`) waiting for their training run.

The check runs as a job of its own and does not write to the training run's W&B history: a
second writer on the forge host (W&B 0.31.3, shared mode, not primary) replaced the run's
metric definitions and emptied its summary. It writes one file per checked epoch instead,
`$SCORISTA_DATA/derived/real_check/to_log/<run id>/epoch_<E>.json` =
`{"epoch": E, "metrics": {"real/epoch": E, "real/...": number}}`, and the trainer logs it:

    for path, metrics in pending(data_root, run.id):
        run.log({"trainer/global_step": step, **metrics})
        mark_logged(path)

`run.define_metric("real/*", step_metric="real/epoch")` in the trainer plots them by epoch.
"""

from __future__ import annotations

import json
from pathlib import Path

FOLDER = "derived/real_check/to_log"
LOGGED = ".logged"


def pending_file(data: Path, run_id: str, epoch: int) -> Path:
    return Path(data) / FOLDER / run_id / f"epoch_{epoch:03d}.json"


def pending(data: Path, run_id: str) -> list[tuple[Path, dict]]:
    """(file, metrics) of every result for the run not yet logged, by epoch."""
    folder = Path(data) / FOLDER / run_id
    return [(f, json.loads(f.read_text())["metrics"]) for f in sorted(folder.glob("epoch_*.json"))]


def mark_logged(path: Path) -> None:
    path.rename(path.with_name(path.name + LOGGED))
