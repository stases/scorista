"""The real-scan check of a symbol-reader checkpoint: the reader on the fixed staves of the
validation pages (`fixed_set.py`), compared with each page's MusicXML (`match.py`).

The checkpoint is copied before it is read (a live run overwrites its files). The class names
come from the checkpoint; their vocabulary is chosen from them (`classes.py`) and names no
pattern knows are listed in the result. The result is a small JSON (default
`$SCORISTA_DATA/derived/real_check/results/<checkpoint folder>/<checkpoint name>.json`); with
a W&B run id its numbers (`real/...`, with `real/epoch`) are also written to
`derived/real_check/to_log/<run id>/epoch_<E>.json`, which that run's trainer logs itself
(`scorista.reader.real_results`). A second process does not write to the run: tested on forge
(W&B 0.31.3, shared mode, not primary), it replaced the run's metric definitions and emptied
its summary.

    python scripts/real_check/check.py CHECKPOINT [--run-id ID] [--epoch E] [--out OUT.json]
        [--predictions PRED.json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fixed_set  # noqa: E402
import match  # noqa: E402
from classes import UNKNOWN, class_map  # noqa: E402


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_checkpoint(path: Path, data: Path):
    """A Reader on a private copy of the checkpoint, and the copy's SHA-256."""
    from scorista.reader.predict import Reader

    tmp = data / "tmp" / f"real_check-{os.environ.get('SLURM_JOB_ID', os.getpid())}.pt"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, tmp)
    try:
        return Reader(tmp), file_sha256(tmp)
    finally:
        tmp.unlink()


def run_check(checkpoint: Path, data: Path, predictions_out: Path | None = None) -> dict:
    t0 = time.time()
    pages = fixed_set.validation_pages(data)
    layouts = fixed_set.load_layout(data, pages)
    reader, digest = read_checkpoint(checkpoint, data)
    vocabulary, groups, unknown = class_map(reader.names.values())
    if unknown:
        print(f"unknown class names, not compared: {unknown}", flush=True)
    guarded = fixed_set.realguard_pages(pages)
    rows, bars, saved = [], [], {}
    from scorista.reader.predict import Staff

    for name, lay in layouts.items():
        if not lay["rows"]:
            continue
        expect = fixed_set.expected_for(data, pages, name)
        gray = fixed_set.realguard.read_real(
            pages[name].full, guarded, lambda f: Image.open(f).convert("L")
        )
        staves = [Staff.from_dict(s) for s in lay["read_staves"]]
        symbols = reader.read_page(gray, staves)
        for s in symbols:
            s["group"], s["token"] = groups[s["cls"]]
        page_rows, page_bars = match.frame_page(lay, expect, symbols)
        rows += page_rows
        bars += page_bars
        saved[name] = symbols
        print(f"{name}: {len(symbols)} symbols", flush=True)
    t_read = time.time() - t0
    result = {
        "checkpoint": {
            "path": str(checkpoint),
            "sha256": digest,
            "vocabulary": vocabulary,
            "classes": len(groups),
            "unknown_classes": unknown,
        },
        **match.summarize(rows, bars),
        "unknown_class_predictions": sum(s["group"] == UNKNOWN for r in rows for s in r["symbols"]),
        "pages": sum(bool(lay["rows"]) for lay in layouts.values()),
        "seconds": round(time.time() - t0),
        "seconds_reading": round(t_read),
    }
    result["set"] = {"pages": result.pop("pages"), **result["set"]}
    if predictions_out:
        fixed_set.write_json(predictions_out, saved)
    return result


def flat(d: dict, prefix: str) -> dict:
    """Numbers of a nested dict as {"prefix/a/b": value}."""
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out |= flat(v, f"{prefix}/{k}")
        elif isinstance(v, int | float) and not isinstance(v, bool):
            out[f"{prefix}/{k}"] = v
    return out


def write_for_trainer(result: dict, data: Path, run_id: str, epoch: int) -> Path:
    """The numbers, for the training run to log itself (`scorista.reader.real_results`)."""
    from scorista.reader.real_results import pending_file

    numbers = {k: v for k, v in flat(result, "real").items() if not k.startswith("real/checkpoint")}
    path = pending_file(data, run_id, epoch)
    fixed_set.write_json(path, {"epoch": epoch, "metrics": {"real/epoch": epoch, **numbers}})
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("checkpoint", type=Path)
    ap.add_argument("--run-id", default=None, help="W&B run whose trainer logs the numbers")
    ap.add_argument("--epoch", type=int, default=None, help="the checkpoint's epoch")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--predictions", type=Path, default=None, help="also write the symbols")
    args = ap.parse_args(argv)
    run_id = None if args.run_id in (None, "-") else args.run_id
    if run_id and args.epoch is None:
        ap.error("--epoch is needed with --run-id")
    data = fixed_set.data_root()
    ckpt = args.checkpoint.resolve()
    out = args.out or (data / fixed_set.FOLDER / "results" / ckpt.parent.name / f"{ckpt.stem}.json")
    result = run_check(ckpt, data, args.predictions)
    result["epoch"] = args.epoch
    fixed_set.write_json(out, result)
    print(json.dumps(result, indent=1))
    print(f"wrote {out}")
    if run_id:
        path = write_for_trainer(result, data, run_id, args.epoch)
        print(f"for W&B run {run_id}, epoch {args.epoch}: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
