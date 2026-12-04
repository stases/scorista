"""Render many scores of the split file into one set of score folders.

    python -m scorista.generator.batch select --seed S --train K --validation K > LIST
    python -m scorista.generator.batch render LIST --set NAME --base-seed N --samples K \\
        [--damage PRESET ...] [--real-validation] [--workers W] [--task I --tasks N]
    python -m scorista.generator.batch manifest --set NAME

LIST has one score per line: its id and its split, tab-separated (as in splits/quartets.tsv).
`render` writes `$SCORISTA_DATA/rendered/<set>/<score id>/source.mei` (the score with fixed
ids) and one folder per variant, `<score id>/s<seed>` for each layout sample and
`<score id>/s<seed>-<preset>` for each damage preset, all pages. Task I of N takes every N-th
score and renders W scores at a time. A variant whose folder exists is complete (folders are
renamed into place only when valid) and is skipped. A failed variant is recorded with its error
and the others go on. Each score's record (`<score id>/record.json`: per variant its settings,
counts or error) is rewritten after every variant, and `manifest` (also run at the end of every
task) joins all records into `<set>/manifest.jsonl`.

The split guard: a score whose split is `real_test_sealed` or `excluded` is never rendered,
whatever the list says; a `real_validation` score only with `--real-validation`, and only into
a set that holds nothing else (`<set>/set.json` records the set's splits). The split of every
listed score must match splits/quartets.tsv.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import multiprocessing
import os
import random
import sys
import traceback
from pathlib import Path

from . import pagesettings, source, write

SCORES = Path("openscore") / "StringQuartets" / "scores"
TRAINING = ("render_train", "render_validation")


def data_root() -> Path:
    return Path(os.environ["SCORISTA_DATA"])


def split_table(path: Path = write.SPLITS_FILE) -> dict:
    """score id -> (split, path of its folder under the corpus)."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines()[1:]:
        cols = line.split("\t")
        out[cols[0]] = (cols[1], cols[3])
    return out


def select(seed: int, counts: dict, table: dict | None = None) -> list:
    """(score id, split) of `counts[split]` scores per split, drawn with `seed`."""
    table = table or split_table()
    out = []
    for split, k in counts.items():
        ids = sorted(i for i, (s, _) in table.items() if s == split)
        out += [(i, split) for i in random.Random(f"{seed}/{split}").sample(ids, k)]
    return out


def read_list(path: Path) -> list:
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            sid, split = line.split("\t")[:2]
            rows.append((sid, split))
    return rows


def guard(rows: list, set_dir: Path, real_validation: bool, table: dict) -> None:
    """Refuse the whole list if any score may not be rendered into this set."""
    splits = set()
    for sid, split in rows:
        if sid not in table or table[sid][0] != split:
            raise PermissionError(
                f"{sid}: listed as {split!r}, the split file says {table.get(sid)}"
            )
        write.check_split(split, real_validation)
        splits.add(split)
    record = set_dir / "set.json"
    if record.exists():
        splits |= set(json.loads(record.read_text())["splits"])
    if "real_validation" in splits and splits != {"real_validation"}:
        raise PermissionError(
            f"set {set_dir.name}: real_validation scores never go into a set with {sorted(splits)}"
        )
    set_dir.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({"splits": sorted(splits)}) + "\n")


def layout_seed(base: int, score_id: str, k: int) -> int:
    """The seed of layout sample k of a score: a function of the base seed, score and k."""
    return int(hashlib.sha256(f"{base}/{score_id}/{k}".encode()).hexdigest()[:8], 16)


def variants(score_id: str, base: int, samples: int, damage: list) -> list:
    """(variant name, layout seed, damage preset or None) of a score."""
    out = []
    for k in range(samples):
        seed = layout_seed(base, score_id, k)
        out.append((f"s{seed}", seed, None))
        out += [(f"s{seed}-{preset}", seed, preset) for preset in damage]
    return out


def render_score(sid, split, set_dir, base, samples, damage, real_validation, table) -> dict:
    folder = set_dir / sid
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "record.json"
    record = json.loads(path.read_text()) if path.exists() else {"score": sid, "split": split}
    record.setdefault("variants", {})
    src = None
    for name, seed, preset in variants(sid, base, samples, damage):
        if (folder / name).exists():
            continue
        try:
            if src is None:
                corpus = data_root() / SCORES / table[sid][1] / f"{sid}.mxl"
                src = source.prepare(corpus, folder / "source.mei")
            record["variants"][name] = write.write_score(
                src,
                folder / name,
                pagesettings.sample(seed),
                split,
                score_id=sid,
                variant=name,
                damage=preset and (preset, seed),
                allow_real_validation=real_validation,
            )
        except Exception as e:  # recorded; the other variants and scores go on
            record["variants"][name] = {
                "error": f"{type(e).__name__}: {e}",
                "traceback": traceback.format_exc(limit=8),
                "seed": seed,
                "damage": preset,
            }
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, indent=1) + "\n")
        tmp.replace(path)
    return record


def manifest(set_dir: Path) -> Path:
    """Join the records of a set into manifest.jsonl, one line per variant."""
    out = set_dir / "manifest.jsonl"
    with open(set_dir / ".manifest.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lines = []
        for rec in sorted(set_dir.glob("*/record.json")):
            r = json.loads(rec.read_text())
            for name, v in sorted(r["variants"].items()):
                done = (rec.parent / name).exists() and "error" not in v
                lines.append(json.dumps({"score": r["score"], "variant": name, "done": done, **v}))
        tmp = out.with_suffix(".tmp")
        tmp.write_text("".join(line + "\n" for line in lines))
        tmp.replace(out)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("select")
    s.add_argument("--seed", type=int, required=True)
    s.add_argument("--train", type=int, default=0)
    s.add_argument("--validation", type=int, default=0)
    r = sub.add_parser("render")
    r.add_argument("list", type=Path)
    r.add_argument("--set", required=True)
    r.add_argument("--base-seed", type=int, required=True)
    r.add_argument("--samples", type=int, default=1)
    r.add_argument("--damage", nargs="*", default=[])
    r.add_argument("--real-validation", action="store_true")
    r.add_argument("--workers", type=int, default=1, help="scores rendered at the same time")
    r.add_argument("--task", type=int, default=0)
    r.add_argument("--tasks", type=int, default=1)
    m = sub.add_parser("manifest")
    m.add_argument("--set", required=True)
    args = ap.parse_args(argv)

    if args.cmd == "select":
        counts = {"render_train": args.train, "render_validation": args.validation}
        for sid, split in select(args.seed, {k: v for k, v in counts.items() if v}):
            print(f"{sid}\t{split}")
        return 0
    set_dir = data_root() / "rendered" / args.set
    if args.cmd == "manifest":
        print(manifest(set_dir))
        return 0
    table = split_table()
    rows = read_list(args.list)
    guard(rows, set_dir, args.real_validation, table)
    jobs = [
        (
            sid,
            split,
            set_dir,
            args.base_seed,
            args.samples,
            args.damage,
            args.real_validation,
            table,
        )
        for sid, split in rows[args.task :: args.tasks]
    ]
    failed = 0
    with multiprocessing.Pool(args.workers) as pool:
        for rec in pool.imap_unordered(_render, jobs):
            bad = [n for n, v in rec["variants"].items() if "error" in v]
            failed += len(bad)
            print(f"{rec['score']}: {len(rec['variants'])} variants, {len(bad)} failed", flush=True)
    manifest(set_dir)
    return 0 if not failed else 1


def _render(job) -> dict:
    return render_score(*job)


if __name__ == "__main__":
    sys.exit(main())
