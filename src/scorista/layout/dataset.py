"""Rendered pages with layout boxes for the layout detector (YOLO format).

    python -m scorista.layout.dataset --out $SCORISTA_DATA/derived/layout_pages_v1 --workers 64

Scores: the string quartets of `splits/quartets.tsv` (`render_train`, `render_validation`),
songs of OpenScore Lieder and orchestral movements of the OpenScore Orchestra corpus. Songs
are split by score and orchestral movements by work, with a fixed seed, `VAL_SHARE` to
validation; the drawn split is written to `scores.tsv` in the dataset. A score of the quartet
split file whose split is not a render split is refused (`check_renderable`).

Each page is page `p` of a score rendered with its own `pagesettings.sample(seed)`; `p` is
drawn from the same seed. Red lyrics (the analysis annotations of the Orchestra corpus) are
removed first. Boxes come from `labels.page_boxes`.

Scale and damage. Training pages are stored clean (as PNG, and as raw uint8 arrays in `raw/`
for the loader), at the largest staff space a loader may draw for them (`STAFF_SPACE[1]`,
lowered so that the long side stays within `MAX_SIDE`), with `versions.K` prints of the same
page at that size (`scorista.layout.versions`: drawn again at 30 px per staff space, printed
with the print part of an engraved preset, reduced by area averaging); the loader picks clean
page or print (`versions.MIX`), scales it down and damages it (`scorista.scanaug`), moving the
boxes with the same map. Validation pages are stored as the model sees them, at a staff space
drawn uniform in `STAFF_SPACE` (same cap): clean in `images/val`; damaged with `scan_low` from
a fixed seed in `images/val_scan_low` (drawn so that no box is cut by the page edge and every
staff and barline keeps at least half its ink); and one fixed print per inked preset with its
geometry, as the loader makes them, in `images/val_inked_full` and `images/val_inked_low`
(labels whose ink vanished in the print dropped). The views of a page share the seed, so their
staff space is the same unless a draw was repeated.

Output: <out>/{data.yaml, meta.json, REPORT.json, scores.tsv, images/<view>, labels/<view>,
raw/train, versions/train}, views train, val, val_scan_low, val_inked_full, val_inked_low;
written into a temporary sibling folder that is renamed at the end. An existing destination is
refused.
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import math
import multiprocessing
import os
import random
import re
import tempfile
import time
import traceback
import zipfile
import zlib
from pathlib import Path

import numpy as np

from scorista import scanaug
from scorista.layout import versions
from scorista.layout.labels import CLASSES, ROLE_CLASS, page_boxes, short_staves

ROOT = Path(__file__).resolve().parents[3]
SPLIT_FILE = ROOT / "splits" / "quartets.tsv"
RENDER_SPLITS = {"render_train": "train", "render_validation": "val"}
SEED = 20261204
VAL_SHARE = 0.1
STAFF_SPACE = (7.0, 12.0)  # px
MAX_SIDE = 1920  # px; the training image size
ASPECT_MAX = scanaug.ASPECT_MAX  # the damage recipes stretch the width by up to this factor
TARGETS = {  # pages per split and kind
    "train": {"quartet": 1500, "song": 750, "orchestra": 750},
    "val": {"quartet": 150, "song": 75, "orchestra": 75},
}
SONG_PAGES = 2  # pages per song; quartets and movements share their target over all scores
VAL_DAMAGE = scanaug.ScanDamage(STAFF_SPACE, p_clean=0.0, preset="scan_low", seed=SEED)
VAL_PRINTED = {"val_inked_full": "engraved_inked_full", "val_inked_low": "engraved_inked_low"}
VIEWS = ("train", "val", "val_scan_low", *VAL_PRINTED)
INK_CHECKED = ("staff", "barline")
TASK_TIMEOUT = 600  # s; a page that takes longer (or whose worker died) is skipped


class Refused(Exception):
    """A score that must never be rendered for training or validation."""


def read_quartet_splits(path: Path = SPLIT_FILE) -> dict[str, dict]:
    with open(path, newline="") as f:
        return {r["score_id"]: r for r in csv.DictReader(f, delimiter="\t")}


def check_renderable(path: Path, quartets: dict[str, dict]) -> None:
    """Refuse a score that is a quartet of the split file outside the render splits, a file
    of the string quartet corpus that the split file does not list, or anything under the
    scanned-page folders."""
    path = Path(path)
    if {"legato_quartets", "legato_lieder", "imslp_scans", "real_pages"} & set(path.parts):
        raise Refused(f"{path} is a scanned-page source")
    row = quartets.get(path.stem)
    if row is not None and row["split"] not in RENDER_SPLITS:
        raise Refused(f"{path.stem} has split {row['split']}; it is never rendered")
    if row is None and "StringQuartets" in path.parts:
        raise Refused(f"{path.stem} is not in the quartet split file")


def red_lyrics_removed(path: Path, tmp: Path) -> tuple[Path, int]:
    """The score without lyrics coloured #FF0000 (written to `tmp` as .musicxml), and their
    number; the score itself when it has none."""
    from lxml import etree

    with zipfile.ZipFile(path) as z:
        name = re.search(r'full-path="([^"]+)"', z.read("META-INF/container.xml").decode())[1]
        data = z.read(name)
    if b"#FF0000" not in data.upper():
        return path, 0
    root = etree.fromstring(
        data, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
    )
    red = [e for e in root.iter("lyric") if (e.get("color") or "").upper() == "#FF0000"]
    for e in red:
        e.getparent().remove(e)
    if not red:
        return path, 0
    out = tmp / f"{path.stem}.musicxml"
    out.write_bytes(etree.tostring(root, xml_declaration=True, encoding="UTF-8"))
    return out, len(red)


def find_scores(openscore: Path, quartets: dict[str, dict]) -> list[dict]:
    """{kind, path, split} of every score used, quartets from the split file, songs split by
    score and orchestral movements by work (seeded)."""
    out = []
    for sid, row in sorted(quartets.items()):
        if row["split"] in RENDER_SPLITS:
            path = openscore / "StringQuartets/scores" / row["path"] / f"{sid}.mxl"
            out.append({"kind": "quartet", "path": path, "split": RENDER_SPLITS[row["split"]]})
    lieder = openscore / "Lieder/scores"
    songs = sorted(lieder.rglob("*.mxl"))
    orch_root = openscore / "Orchestra/data"
    movements = sorted(p for p in orch_root.rglob("*.mxl") if not p.stem.endswith("_melody"))
    for kind, paths, group in (
        ("song", songs, lambda p: str(p.relative_to(lieder))),
        ("orchestra", movements, lambda p: "/".join(p.relative_to(orch_root).parts[:2])),
    ):
        groups = sorted({group(p) for p in paths})
        random.Random(f"{SEED}/{kind}").shuffle(groups)
        val = set(groups[: round(VAL_SHARE * len(groups))])
        out += [
            {"kind": kind, "path": p, "split": "val" if group(p) in val else "train"} for p in paths
        ]
    return out


def plan_pages(scores: list[dict], targets: dict = TARGETS) -> list[dict]:
    """Page jobs {kind, split, path, k, seed} meeting the targets per split and kind."""
    jobs = []
    for split, kinds in targets.items():
        for kind, target in kinds.items():
            pool = [s["path"] for s in scores if s["kind"] == kind and s["split"] == split]
            random.Random(f"{SEED}/{split}/{kind}").shuffle(pool)
            per = SONG_PAGES if kind == "song" else max(1, math.ceil(target / max(len(pool), 1)))
            todo = [(p, k) for p in pool for k in range(per)][:target]
            for path, k in todo:
                seed = zlib.crc32(f"{path.name}/{k}".encode())
                jobs.append({"kind": kind, "split": split, "path": str(path), "k": k, "seed": seed})
    return jobs


def stored_staff_space(width: int, height: int, space: float) -> float:
    """The largest staff space (px) at which the page fits MAX_SIDE, at most STAFF_SPACE[1]."""
    fit = (MAX_SIDE - 2) * space / max(height, width * ASPECT_MAX)
    return min(STAFF_SPACE[1], fit)


def yolo_lines(boxes, keep, cls, width: int, height: int) -> str:
    lines = []
    for c, b, ok in zip(cls, boxes, keep, strict=True):
        if ok:
            cx, cy = (b[0] + b[2]) / 2 / width, (b[1] + b[3]) / 2 / height
            w, h = (b[2] - b[0]) / width, (b[3] - b[1]) / height
            lines.append(f"{c} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}")
    return "\n".join(lines) + ("\n" if lines else "")


def render_job(job: dict, out: Path, quartets: dict) -> dict:
    """Render, label, scale (and for validation damage) one page; write image and labels."""
    from scorista.damage import Recipe
    from scorista.damage.geometry import Scale
    from scorista.generator import layout, pagesettings, render, svglabels

    path = Path(job["path"])
    check_renderable(path, quartets)
    settings = pagesettings.sample(job["seed"])
    with tempfile.TemporaryDirectory() as tmp:
        src, red = red_lyrics_removed(path, Path(tmp))
        tk = pagesettings.load(src, settings)
        pages = tk.getPageCount()
        page_no = random.Random(job["seed"]).randint(1, pages)
        svg, zoom = pagesettings.draw(tk, page_no, settings)
        if pagesettings.overflow(svg, settings) > 1:
            r = pagesettings.render_page(src, settings, page_no)
            tk, page_no, svg, zoom, settings = r
        page = svglabels.parse_page(svg, zoom)
        lay = layout.page_layout(page, tk.getMEI(), settings)
    if not lay.systems:
        return {"status": "no_systems"}
    if not lay.fits:
        return {"status": "does_not_fit"}
    gray = np.asarray(render.rasterise(page.svg(), zoom).convert("L"))
    size, space = (lay.width, lay.height), lay.staff_space
    s_max = stored_staff_space(*size, space)
    rng = np.random.default_rng((SEED, job["seed"]))
    short = short_staves(page, space)
    cls, boxes = zip(*page_boxes(lay, short), strict=True)
    stem = path.stem.replace(" ", "_")
    name = f"{job['kind']}_{stem}_k{job['k']}_p{page_no:03d}"
    rejected = 0
    if job["split"] == "train":
        recipe = Recipe(size, space, (Scale(s_max),))
        views = {"train": (recipe, scanaug.apply(gray, recipe, rng))}
    else:
        damaged, rejected = val_scan_low(gray, size, space, s_max, cls, boxes, rng)
        target = next(s.target_staff_space for s in damaged[0].steps if isinstance(s, Scale))
        recipe = Recipe(size, space, (Scale(target),))
        views = {"val": (recipe, scanaug.apply(gray, recipe, rng))}
        if rejected < scanaug.DRAWS:
            views["val_scan_low"] = damaged
    for folder, (recipe, image) in views.items():
        mapped, keep = scanaug.map_boxes(recipe.geometry, boxes)
        h, w = image.shape
        write_png(out / "images" / folder / f"{name}.png", image)
        (out / "labels" / folder / f"{name}.txt").write_text(yolo_lines(mapped, keep, cls, w, h))
        if folder == "train":  # what the training loader reads (memory-mapped)
            np.save(out / "raw" / "train" / f"{name}.npy", image)
        if folder != "val_scan_low":
            counts = collections.Counter(CLASSES[c] for c, ok in zip(cls, keep, strict=True) if ok)
            clean = (recipe, w, h, keep)
    recipe, w, h, keep = clean
    target = next(s.target_staff_space for s in recipe.steps if isinstance(s, Scale))
    t0 = time.time()
    hi, f = versions.render_print(page.svg(), tk, page_no, settings, zoom)
    boxes_hi = np.asarray(boxes) * f
    printed = write_prints(out, job, name, hi, f, boxes_hi, size, space, s_max, cls, boxes)
    return {
        "status": "ok",
        "name": name,
        "kind": job["kind"],
        "split": job["split"],
        "score": str(path),
        "k": job["k"],
        "page": page_no,
        "pages": pages,
        "settings": settings,
        "refit": settings["staff_spaces_across"]
        != pagesettings.sample(job["seed"])["staff_spaces_across"],
        "red_lyrics_removed": red,
        "short_staves": sum(len(v) for v in short.values()),
        "ink_check_rejected_draws": rejected,
        "staff_space_render": space,
        "staff_space": target,
        "damaged_view": views["val_scan_low"][0].to_dict() if "val_scan_low" in views else None,
        "print_size": list(hi.shape[::-1]),
        "seconds_print": round(time.time() - t0, 2),
        **printed,
        "size": [w, h],
        "boxes": int(keep.sum()),
        "boxes_cut": int((~keep).sum()),
        "counts": dict(counts),
    }


def val_scan_low(gray, size, space, s_max, cls, boxes, rng):
    """((recipe, image), rejected draws): the `scan_low` view of a validation page, drawn up to
    `scanaug.DRAWS` times until every staff and barline keeps at least half its ink
    (`ink_ok`); the image is the one that passed (or the last draw)."""
    rejected = 0
    for _ in range(scanaug.DRAWS):
        recipe, _ = VAL_DAMAGE.draw_on_page(
            size, space, boxes, rng, max_staff_space=s_max / ASPECT_MAX
        )
        image = scanaug.apply(gray, recipe, rng)
        if ink_ok(gray, image, recipe, cls, boxes):
            break
        rejected += 1
    return (recipe, image), rejected


def write_png(path: Path, image: np.ndarray) -> None:
    """Write a PNG and read it back; raise if either fails or the pixels differ."""
    import cv2

    if not cv2.imwrite(str(path), image):
        raise OSError(f"could not write {path}")
    back = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if back is None or not np.array_equal(back, image):
        raise OSError(f"{path} does not read back as written")


def write_prints(out, job, name, hi, f, boxes_hi, size, space, s_max, cls, boxes) -> dict:
    """The prints of a page drawn at `versions.PRINT_STAFF_SPACE` (`hi`, `f` times the render's
    pixels, boxes `boxes_hi`), reduced to the stored page (staff space `s_max`) with the scale
    of its labels: for a training page `versions.K` prints, written to
    versions/train/<name>/<k>.png with their record (seed, print recipe, the label-file lines
    dropped and those with low ink) in `versions.record_path`; for a validation page one print
    per inked preset, with that preset's geometry drawn as the loader draws it from the page's
    seed (`VAL_PRINTED` views; dropped labels left out). Returns the dropped and low-ink labels
    per class and the validation views' recipes."""
    from scorista.damage import Recipe
    from scorista.damage.geometry import Scale

    stored = Recipe(size, space, (Scale(s_max),)).geometry
    w, h = stored.size
    scale = stored.scale_xy[1] / f
    mapped, keep = scanaug.map_boxes(stored, boxes)
    staff = versions.staff_boxes(cls, boxes_hi)
    dropped, low = collections.Counter(), collections.Counter()
    lines, redraws = [], []

    def flags(p):
        gone, weak = versions.ink_flags(cls, p["clean_ink"], p["printed_ink"])
        gone, weak = keep & gone, keep & weak
        dropped.update(CLASSES[c] for c, g in zip(cls, gone, strict=True) if g)
        low.update(CLASSES[c] for c, g in zip(cls, weak, strict=True) if g)
        lines.append(p["line"])
        redraws.append(p["redraws"])
        return gone, weak

    def summary():
        return {
            "dropped_labels": dict(dropped),
            "low_ink_labels": dict(low),
            "print_lines": lines,
            "print_redraws": redraws,
        }

    if job["split"] == "train":
        folder = out / "versions" / "train" / name
        folder.mkdir()
        record = []
        for k in range(versions.K):
            p = versions.print_page(hi, boxes_hi, staff, scale, (w, h), [SEED, job["seed"], k])
            write_png(folder / f"{k}.png", p["image"])
            gone, weak = flags(p)
            record.append(
                {
                    "seed": p["seed"],
                    "redraws": p["redraws"],
                    "line_thickness": p["line"],
                    "recipe": p["recipe"].to_dict(),
                    "dropped": yolo_lines(mapped, gone, cls, w, h).splitlines(),
                    "low_ink": yolo_lines(mapped, weak, cls, w, h).splitlines(),
                }
            )
        meta = {"staff_space": versions.PRINT_STAFF_SPACE, "size": [w, h], "prints": record}
        versions.record_path(folder).write_text(json.dumps(meta))
        return {**summary(), "print_views": None}
    views = {}
    for k, (view, preset) in enumerate(VAL_PRINTED.items()):
        p = versions.print_page(hi, boxes_hi, staff, scale, (w, h), [SEED, job["seed"], k])
        rng = np.random.default_rng((SEED, job["seed"]))  # the seed of the other views
        damage = versions.MIX_DAMAGE.damage(preset)
        image, moved, kept, recipe, fallback = scanaug.damage_page(
            damage, p["image"], mapped, s_max, rng
        )
        gone, _ = flags(p)
        kept &= keep & ~gone
        ih, iw = image.shape
        write_png(out / "images" / view / f"{name}.png", image)
        (out / "labels" / view / f"{name}.txt").write_text(yolo_lines(moved, kept, cls, iw, ih))
        views[view] = {
            "print_seed": p["seed"],
            "print": p["recipe"].to_dict(),
            "scan": recipe.to_dict(),
            "geometry_fallback": fallback,
        }
    return {**summary(), "print_views": views}


def expected_files(r: dict) -> list[str]:
    """Paths (relative to the dataset) that a page written by `render_job` must have."""
    name = r["name"]
    if r["split"] == "train":
        views = ["train"]
        prints = [f"versions/train/{name}/{k}.png" for k in range(versions.K)]
        extra = [f"raw/train/{name}.npy", f"versions/train/{name}.json", *prints]
    else:
        views = ["val", *VAL_PRINTED] + (["val_scan_low"] if r["damaged_view"] else [])
        extra = []
    return [
        f"{d}/{v}/{name}.{e}" for v in views for d, e in (("images", "png"), ("labels", "txt"))
    ] + extra


def check_complete(root: Path, ok: list[dict]) -> int:
    """Before a build is published: every page in `ok` has all its files, and a training
    page's record lists `versions.K` prints (each print was read back when written); files of
    pages that did not finish are removed. Returns the number of files removed; raises
    SystemExit naming the first missing file."""
    expected = set()
    for r in ok:
        files = expected_files(r)
        for rel in files:
            if not (root / rel).is_file():
                raise SystemExit(f"{root / rel} is missing; the build is not published")
        if r["split"] == "train":
            record = root / f"versions/train/{r['name']}.json"
            n = len(json.loads(record.read_text())["prints"])
            if n != versions.K:
                raise SystemExit(f"{record} lists {n} prints, not {versions.K}")
        expected.update(files)
    removed = 0
    for top in ("images", "labels", "raw", "versions"):
        for path in sorted((root / top).rglob("*"), reverse=True):
            rel = str(path.relative_to(root))
            if path.is_file() and rel not in expected:
                path.unlink()
                removed += 1
            elif path.is_dir() and path.parent.name == "train" and top == "versions":
                if not any(path.iterdir()):
                    path.rmdir()
    return removed


def ink_ok(clean, damaged, recipe, cls, boxes) -> bool:
    """Whether a damaged page keeps at least `scanaug.INK_FLOOR` of the ink under every staff
    and barline box (against the same geometry without the pixel steps)."""
    if len(recipe.steps) == 1:
        return True
    reference = scanaug.warp(clean, recipe.geometry)
    mapped, _ = scanaug.map_boxes(recipe.geometry, boxes)
    sel = [k for k, c in enumerate(cls) if CLASSES[c] in INK_CHECKED]
    kept = scanaug.ink_kept(damaged, reference, mapped[sel])
    return bool(np.all(np.nan_to_num(kept, nan=1.0) >= scanaug.INK_FLOOR))


def _work(args) -> dict:
    import cv2

    cv2.setNumThreads(1)
    job, out, quartets = args
    t0 = time.time()
    try:
        res = render_job(job, out, quartets)
    except Refused:
        raise
    except Exception as e:  # a page that fails is skipped and counted
        res = {
            "status": "failed",
            "error": f"{type(e).__name__}: {e}",
            "trace": traceback.format_exc(limit=3),
        }
    return {**res, "job": job, "seconds": round(time.time() - t0, 2)}


def report(results: list[dict], scores: list[dict], seconds: float) -> dict:
    ok = [r for r in results if r["status"] == "ok"]
    rep = {"seconds": round(seconds), "jobs": len(results), "pages": len(ok)}
    rep["skipped"] = dict(collections.Counter(r["status"] for r in results if r["status"] != "ok"))
    rep["failures"] = [
        {"score": r["job"]["path"], "k": r["job"]["k"], "error": r.get("error", r["status"])}
        for r in results
        if r["status"] != "ok"
    ][:50]
    rep["scores"] = {
        f"{s}/{k}": sum(1 for x in scores if x["split"] == s and x["kind"] == k)
        for s in ("train", "val")
        for k in ("quartet", "song", "orchestra")
    }
    for split in ("train", "val"):
        rs = [r for r in ok if r["split"] == split]
        if not rs:
            continue
        boxes = collections.Counter()
        for r in rs:
            boxes.update(r["counts"])
        top = max(rs, key=lambda r: r["boxes"])
        rep[split] = {
            "pages": dict(collections.Counter(r["kind"] for r in rs)),
            "damaged_views": sum(r["damaged_view"] is not None for r in rs),
            "boxes_per_class": {c: boxes.get(c, 0) for c in CLASSES},
            "boxes_cut_at_page_edge": sum(r["boxes_cut"] for r in rs),
            "max_boxes_per_page": top["boxes"],
            "max_boxes_page": top["name"],
            "staff_space_px": [
                min(r["staff_space"] for r in rs),
                max(r["staff_space"] for r in rs),
            ],
            "below_min_staff_space": sum(r["staff_space"] < STAFF_SPACE[0] - 1e-6 for r in rs),
            "max_width": max(r["size"][0] for r in rs),
            "max_height": max(r["size"][1] for r in rs),
            "refitted": sum(r["refit"] for r in rs),
            "pages_with_short_staves": sum(r["short_staves"] > 0 for r in rs),
            "ink_check_rejected_draws": sum(r["ink_check_rejected_draws"] for r in rs),
            "ink_check_no_damaged_view": sum(
                r["ink_check_rejected_draws"] == scanaug.DRAWS for r in rs
            ),
            "red_lyrics_removed_pages": sum(r["red_lyrics_removed"] > 0 for r in rs),
            "seconds_per_page_median": float(np.median([r["seconds"] for r in rs])),
            "seconds_print_median": float(np.median([r["seconds_print"] for r in rs])),
            "prints": sum(len(r["print_redraws"]) for r in rs),
            "prints_redrawn": sum(n > 0 for r in rs for n in r["print_redraws"]),
            "print_redraws": sum(sum(r["print_redraws"]) for r in rs),
            "prints_above_line_bound": sum(
                x > versions.MAX_LINE for r in rs for x in r["print_lines"]
            ),
            "print_line_thickness_p10_p50_p90": [
                float(np.nanpercentile([x for r in rs for x in r["print_lines"]], q))
                for q in (10, 50, 90)
            ],
            "print_pixels_max": max(r["print_size"][0] * r["print_size"][1] for r in rs),
            **{
                f"{key}_per_class": dict(
                    sum((collections.Counter(r[key]) for r in rs), collections.Counter())
                )
                for key in ("dropped_labels", "low_ink_labels")
            },
        }
    return rep


def git_commit() -> str:
    import subprocess

    def git(*a):
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()

    return git("rev-parse", "HEAD") + ("-dirty" if git("status", "--porcelain", "-uno") else "")


def build(out: Path, workers: int, openscore: Path, targets: dict = TARGETS) -> dict:
    out = Path(out)
    if out.exists():
        raise SystemExit(f"{out} exists; a dataset is never replaced")
    tmp = out.with_name(f"{out.name}.tmp-{os.getpid()}")
    for sub in VIEWS:
        (tmp / "images" / sub).mkdir(parents=True)
        (tmp / "labels" / sub).mkdir(parents=True)
    (tmp / "raw" / "train").mkdir(parents=True)
    (tmp / "versions" / "train").mkdir(parents=True)
    quartets = read_quartet_splits()
    scores = find_scores(openscore, quartets)
    for s in scores:  # every score is checked before anything is rendered
        check_renderable(s["path"], quartets)
    jobs = plan_pages(scores, targets)
    print(f"{len(scores)} scores, {len(jobs)} pages planned, {workers} workers", flush=True)
    t0 = time.time()
    results = []
    with multiprocessing.get_context("forkserver").Pool(workers, maxtasksperchild=20) as pool:
        pending = [(j, pool.apply_async(_work, ((j, tmp, quartets),))) for j in jobs]
        for i, (job, res) in enumerate(pending):
            try:
                results.append(res.get(timeout=TASK_TIMEOUT))
            except multiprocessing.TimeoutError:
                results.append({"status": "timeout", "job": job, "seconds": TASK_TIMEOUT})
            if (i + 1) % 200 == 0:
                done = collections.Counter(r["status"] for r in results)
                print(f"{i + 1}/{len(jobs)} {dict(done)} {time.time() - t0:.0f}s", flush=True)
        pool.terminate()
    ok = [r for r in results if r["status"] == "ok"]
    rep = report(results, scores, time.time() - t0)
    rep["files_of_unfinished_pages_removed"] = check_complete(tmp, ok)
    with open(tmp / "scores.tsv", "w") as f:
        f.write("kind\tsplit\tscore\tpages_rendered\n")
        n = collections.Counter(r["score"] for r in ok)
        for s in scores:
            rel = s["path"].relative_to(openscore)
            f.write(f"{s['kind']}\t{s['split']}\t{rel}\t{n.get(str(s['path']), 0)}\n")
    names = dict(enumerate(CLASSES))
    (tmp / "data.yaml").write_text(
        "".join(f"{v}: images/{v}\n" for v in VIEWS)
        + "names:\n"
        + "".join(f"  {i}: {n}\n" for i, n in names.items())
    )
    meta = {
        "classes": list(CLASSES),
        "staff_space_range": list(STAFF_SPACE),
        "max_side": MAX_SIDE,
        "seed": SEED,
        "text_classes": {role: ROLE_CLASS[role] for role in ROLE_CLASS},
        "conventions": [
            "boxes are upright: on a tilted or bent page a staff, bar or system box encloses "
            "the tilted object and can be up to about twice the staff height; the exact lines "
            "come from a later line fit",
            "the first bar of a system starts at the system's start line and holds clef and "
            "key signature; a courtesy signature after the last barline is outside the last bar",
            "the line that joins the staves at the start of a system is a barline",
            "dynamics and directions are one class, text_expression; runs on one line less "
            "than half a staff space apart are one box",
            "staves of fewer than five lines get a staff box of four staff spaces about their "
            "lines, and bars",
            "ending brackets are not labelled (the generator does not return them); their "
            "number is text_other",
            "validation pages are stored clean (images/val, at a drawn staff space) and, at the "
            "same staff space, damaged with scan_low (images/val_scan_low) when every staff and "
            "barline keeps at least half its ink (else the draw is repeated, at most 5 times, "
            "then the page has no scan_low view)",
            "training pages have versions.K prints (versions/train), printed at 30 px per staff "
            "space and reduced to the stored page by area averaging with the labels' scale; a "
            "print has the page's labels except the text labels whose ink it erased completely "
            "(listed as dropped in its record); structural labels are always kept, those with "
            f"less than {versions.LOW_INK} of their ink are listed as low_ink",
            "images/val_inked_full and images/val_inked_low: one print per page and preset "
            "with that preset's geometry, drawn as the loader draws it; dropped labels left out",
        ],
        "damage": {
            "training": versions.MIX_DAMAGE.describe(),
            "version": versions.MIX_DAMAGE.version(),
            "val_scan_low": VAL_DAMAGE.describe(),
            "git_commit": git_commit(),
            "note": "validation views are baked once with fixed seeds; training damage is drawn "
            "in the loader (versions.MIX_DAMAGE)",
        },
        "staff_space": {r["name"]: r["staff_space"] for r in ok},
        "pages": {
            r["name"]: {k: v for k, v in r.items() if k not in ("status", "job", "counts")}
            for r in ok
        },
    }
    (tmp / "meta.json").write_text(json.dumps(meta))
    (tmp / "REPORT.json").write_text(json.dumps(rep, indent=1))
    tmp.rename(out)
    return rep


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=int(os.environ.get("SLURM_CPUS_PER_TASK", "1")))
    ap.add_argument(
        "--scale", type=float, default=1.0, help="share of the page targets (for a small test)"
    )
    args = ap.parse_args(argv)
    data = os.environ.get("SCORISTA_DATA")
    if not data:
        raise SystemExit("export SCORISTA_DATA first")
    targets = {
        s: {k: max(1, round(n * args.scale)) for k, n in kinds.items()}
        for s, kinds in TARGETS.items()
    }
    rep = build(args.out, args.workers, Path(data) / "openscore", targets)
    print(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
