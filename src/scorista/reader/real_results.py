"""Results of the real-scan check (`jobs/real_check.sbatch`) waiting for their training run.

The check runs as a job of its own and does not write to the training run's W&B history: a
second writer on the forge host (W&B 0.31.3, shared mode, not primary) replaced the run's
metric definitions and emptied its summary. It writes one file per checked epoch instead,
`$SCORISTA_DATA/derived/real_check/to_log/<run id>/epoch_<E>.json` =
`{"epoch": E, "metrics": {"real/epoch": E, "real/...": number}}`.
The trainer reserves a history step before logging and keeps a .logged receipt after delivery.
On resume it checks the run's history before sending a pending epoch again.

`run.define_metric("real/*", step_metric="real/epoch")` in the trainer plots them by epoch.
"""

from __future__ import annotations

import fcntl
import json
from contextlib import contextmanager
from pathlib import Path

from scorista.reader.train import fsync_dir

FOLDER = "derived/real_check/to_log"
LOGGED = ".logged"


def pending_file(data: Path, run_id: str, epoch: int) -> Path:
    return Path(data) / FOLDER / run_id / f"epoch_{epoch:03d}.json"


def pending(data: Path, run_id: str) -> list[tuple[Path, dict]]:
    """(file, metrics) of every result for the run not yet logged, by epoch."""
    folder = Path(data) / FOLDER / run_id
    return [
        (f, json.loads(f.read_text())["metrics"])
        for f in sorted(folder.glob("epoch_*.json"))
        if not receipt(f).exists()
    ]


@contextmanager
def handoff_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with (path.parent / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def receipt(path: Path) -> Path:
    return path.with_name(path.name + LOGGED)


def mark_logged(path: Path) -> None:
    with handoff_lock(path):
        path.rename(receipt(path))
        fsync_dir(path.parent)
