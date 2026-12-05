"""Render many scores of the split file into one set of score folders.

    python -m scorista.generator.batch select --seed S --train K --validation K > LIST
    python -m scorista.generator.batch render LIST --set NAME --base-seed N --samples K \\
        [--damage PRESET ...] [--px-per-space P] [--real-validation] [--workers W] \\
        [--task I --tasks N]
    python -m scorista.generator.batch manifest --set NAME

LIST has one score per line: its id and its split, tab-separated (as in splits/quartets.tsv).
`render` writes `$SCORISTA_DATA/rendered/<set>/<score id>/source.mei` (the score with fixed
ids) and one folder per variant, `<score id>/s<seed>` for each layout sample and
`<score id>/s<seed>-<preset>` for each damage preset, all pages. Task I of N takes every N-th
score and renders W scores at a time. A variant whose folder exists is complete (folders are
renamed into place only when valid) and is skipped. A failed variant is recorded with its error
and the others go on. `--px-per-space` rasterises every page at that many pixels per staff
space (`pagesettings.draw`; by default pages are 2480 px wide); it is recorded in each page's
settings and in set.json, and a set holds one resolution. Each score's record
(`<score id>/record.json`: per variant its settings, counts or error) is rewritten after every
variant, and `manifest` (also run at the end of every task) joins all records into
`<set>/manifest.jsonl`.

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
import shutil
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


def set_folder(name: str, root: Path | None = None) -> Path:
    """The folder of a set: one plain name under `$SCORISTA_DATA/rendered`, not a link."""
    root = Path(root or data_root() / "rendered")
    if not name or Path(name).name != name or name.startswith(".") or "/" in name:
        raise PermissionError(f"set name {name!r}: one plain folder name")
    folder = root / name
    if folder.is_symlink() or folder.resolve().parent != root.resolve():
        raise PermissionError(f"set {name!r} resolves outside {root}")
    return folder


def guard(rows: list, set_dir: Path, real_validation: bool, table: dict, px_per_space=None) -> None:
    """Refuse the whole list if any score may not be rendered into this set. The set's splits
    and resolution (`px_per_space`, None for 2480 px wide pages) are recorded in set.json under
    a lock; a set that holds scores but no set.json, or another resolution, is refused, since
    what it holds cannot be told or would be mixed."""
    splits = set()
    for sid, split in rows:
        if sid not in table or table[sid][0] != split:
            raise PermissionError(
                f"{sid}: listed as {split!r}, the split file says {table.get(sid)}"
            )
        write.check_split(split, real_validation)
        splits.add(split)
    set_dir.mkdir(parents=True, exist_ok=True)
    with open(set_dir / ".set.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        record = set_dir / "set.json"
        if record.exists():
            known = json.loads(record.read_text())
            splits |= set(known["splits"])
            if known.get("px_per_space") != px_per_space:
                raise PermissionError(
                    f"set {set_dir.name} is rendered at px_per_space "
                    f"{known.get('px_per_space')}, not {px_per_space}"
                )
        elif any(p.is_dir() and not p.name.startswith(".") for p in set_dir.iterdir()):
            raise PermissionError(f"set {set_dir.name} holds scores but no set.json")
        if "real_validation" in splits and splits != {"real_validation"}:
            raise PermissionError(
                f"set {set_dir.name}: real_validation scores never go into a set with "
                f"{sorted(splits)}"
            )
        tmp = record.with_suffix(".tmp")
        out = {"splits": sorted(splits)}
        if px_per_space is not None:
            out["px_per_space"] = px_per_space
        tmp.write_text(json.dumps(out) + "\n")
        tmp.replace(record)


def corpus_file(sid: str, table: dict, folder: Path) -> Path:
    """A copy of a score's corpus file in its folder, after its bytes are checked against the
    pinned SHA256SUMS (a link or a changed file under the corpus path is refused)."""
    rel = Path(*SCORES.parts[1:]) / table[sid][1] / f"{sid}.mxl"
    data = (data_root() / "openscore" / rel).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if write.corpus_checksums().get(digest) != str(rel):
        raise PermissionError(f"{sid}: the corpus file does not match its pinned checksum")
    copy = folder / f"{sid}.mxl"
    copy.write_bytes(data)
    return copy


FILES = ("page.png", "page.json", "layout.json", "symbols.json", "text.json", "truth.json")


def page_settings(seed: int, px_per_space=None) -> dict:
    """The page settings of layout seed `seed`, at `px_per_space` when it is given."""
    settings = pagesettings.sample(seed)
    return settings if px_per_space is None else {**settings, "px_per_space": px_per_space}


def complete(folder: Path, rec: dict | None) -> bool:
    """A variant is complete when its record has no error and the folder holds every page it
    names with every file."""
    if not rec or "error" in rec or not (folder / "score.json").is_file():
        return False
    pages = [p for p in (folder / "pages").glob("[0-9][0-9][0-9][0-9]")]
    files = (*FILES, "events.json")
    return len(pages) == rec["pages"] and all((p / f).is_file() for p in pages for f in files)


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


def render_score(
    sid, split, set_dir, base, samples, damage, real_validation, table, px_per_space=None
) -> dict:
    """Render the variants of one score that are not complete, under the score's lock; a
    variant folder without a complete record is rebuilt, and abandoned temporary folders are
    removed."""
    folder = set_dir / sid
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _render_score(
            sid, split, folder, base, samples, damage, real_validation, table, px_per_space
        )


def _render_score(
    sid, split, folder, base, samples, damage, real_validation, table, px_per_space=None
) -> dict:
    for tmp in folder.glob(".*.tmp-*"):
        shutil.rmtree(tmp, ignore_errors=True)
    path = folder / "record.json"
    record = json.loads(path.read_text()) if path.exists() else {"score": sid, "split": split}
    record.setdefault("variants", {})
    src = None
    for name, seed, preset in variants(sid, base, samples, damage):
        if complete(folder / name, record["variants"].get(name)):
            continue
        shutil.rmtree(folder / name, ignore_errors=True)
        try:
            if src is None:
                src = source.prepare(corpus_file(sid, table, folder), folder / "source.mei")
            record["variants"][name] = write.write_score(
                src,
                folder / name,
                page_settings(seed, px_per_space),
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
                done = complete(rec.parent / name, v)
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
    r.add_argument(
        "--px-per-space", type=float, help="pixels per staff space (default: 2480 px wide)"
    )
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
    set_dir = set_folder(args.set)
    if args.cmd == "manifest":
        print(manifest(set_dir))
        return 0
    table = split_table()
    rows = read_list(args.list)
    guard(rows, set_dir, args.real_validation, table, args.px_per_space)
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
            args.px_per_space,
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
