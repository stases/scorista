"""The work of real_pages.py once the allowed works are fixed. See real_pages.py for the outputs."""

import csv
import datetime
import hashlib
import json
import math
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
import pagematch as pm
import pymupdf
import staffgeom
from allowlist import Allowed, find_pdf, legato_pages
from lookimages import side_by_side, system_crops
from pagegeom import apply, compose, describe, format_affine, pair_pages, resize_map, summary
from pdfimages import extract

COLUMNS = [
    "work",
    "imslp_file",
    "legato_file",
    "pdf_page",
    "image",
    "width",
    "height",
    "source_bits",
    "png_bits",
    "dpi",
    "extraction",
    "render_iou",
    "staff_space_px",
    "staff_space_runs_px",
    "line_thickness_px",
    "n_lines",
    "n_staves",
    "lines_outside_staves",
    "skew_deg",
    "skew_spread_deg",
    "bend_px_median",
    "bend_px_max",
    "bend_space_max",
    "inlier_frac_min",
    "pairing",
    "match_score",
    "best_wrong_score",
    "best_wrong_pdf_page",
    "best_wrong_legato_page",
    "ecc",
    "affine",
    "scale_x",
    "scale_y",
    "rotation_deg",
    "shear",
    "legato_box_in_page",
    "tile_resid_n",
    "tile_resid_rms_px",
    "tile_resid_max_px",
    "line_resid_n",
    "line_resid_median_px",
    "line_resid_p95_px",
    "legato_size",
    "legato_levels",
    "legato_frac_0_255",
    "pixel_corr",
    "ink_missing_in_legato",
    "ink_extra_in_legato",
]


def _init() -> None:
    cv2.setNumThreads(1)


def _gray(path: Path) -> np.ndarray:
    a = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if a is None:
        raise OSError(f"cannot read {path}")
    return a


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def extract_task(task: tuple) -> dict:
    """Write one PDF page as PNG; return its facts and its coarse view for the score matrix."""
    pdf, index, png = task
    with pymupdf.open(pdf) as doc:
        gray, facts = extract(doc, index)
    png.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(png), gray, [cv2.IMWRITE_PNG_COMPRESSION, 6])
    if not np.array_equal(_gray(png), gray):
        raise OSError(f"{png} does not read back equal")
    return {**facts, "coarse": pm.coarse(gray)}


def score_row(task: tuple) -> list[tuple[float, tuple]]:
    small4, fulls4 = task
    return [pm.coarse_score(small4, f4) for f4 in fulls4]


def page_task(task: dict) -> dict:
    """Fine map, residuals, pixel comparison and staff geometry for one claimed page pair."""
    full = _gray(task["png"])
    stats, staves = staffgeom.measure(full)
    row = dict(stats)
    if task.get("legato") is None:
        return row
    small = _gray(task["legato"])
    mid = pm.resize_w(full, small.shape[1])
    arg = task["arg"] or (1.0, 0, 0, 0, 0)
    w0 = pm.initial_warp(arg, small.shape[1], mid.shape[1])
    try:
        ecc, w = pm.refine(small, mid, w0)
    except cv2.error:
        ecc, w = float("nan"), w0.astype(float)
    m = compose(resize_map(full.shape[::-1], mid.shape[::-1]), w)  # LEGATO px -> full px
    shape = describe(m)
    warped = pm.warp_to_small(mid, w, small.shape)
    shifts = pm.tile_shifts(small, warped) * full.shape[1] / mid.shape[1]
    mag = np.hypot(shifts[:, 0], shifts[:, 1])
    hs, ws = small.shape
    box = apply(m, [(-0.5, -0.5), (ws - 0.5, hs - 0.5)]).ravel()
    to_small = np.linalg.inv(np.vstack([m, [0, 0, 1]]))[:2]
    off = staffgeom.line_offsets(
        small, staves, to_small, stats["staff_space_px"] / shape["scale_y"]
    )
    dy = np.abs(off) * shape["scale_y"]
    nan = float("nan")
    row.update(
        ecc=ecc,
        affine=format_affine(m),
        **shape,
        legato_box_in_page=" ".join(f"{v:.1f}" for v in box),
        tile_resid_n=len(mag),
        tile_resid_rms_px=float(np.sqrt((mag**2).mean())) if len(mag) else nan,
        tile_resid_max_px=float(mag.max()) if len(mag) else nan,
        line_resid_n=len(dy),
        line_resid_median_px=float(np.median(dy)) if len(dy) else nan,
        line_resid_p95_px=float(np.percentile(dy, 95)) if len(dy) else nan,
        legato_size=f"{ws}x{hs}",
        **pm.pixel_comparison(small, warped),
    )
    if task.get("look"):
        look = Path(task["look"])
        look.mkdir(parents=True, exist_ok=True)
        stem = task["stem"]
        side_by_side(small, warped, look / f"{stem}_side.png", stem)
        system_crops(
            full,
            staves,
            stats["staff_space_px"],
            look / f"{stem}_systems.png",
            look / f"{stem}_zoom.png",
        )
    return row


def _fmt(v) -> str:
    if isinstance(v, float):
        return "" if math.isnan(v) else f"{v:.6g}"
    return "" if v is None else str(v)


def run(allowed: Allowed, data: Path, look: Path | None, jobs: int, quiet: bool) -> int:
    def say(*a):
        if not quiet:
            print(*a, flush=True)

    scans, legato = data / "imslp_scans", data / "legato_quartets"
    out = data / "real_pages" / allowed.split
    pages = legato_pages(allowed, legato)
    pdfs = {w: find_pdf(allowed, scans, w) for w in allowed.works}
    counts = {}
    for w, pdf in pdfs.items():
        with pymupdf.open(pdf) as doc:
            counts[w] = doc.page_count
    tasks = [
        (pdfs[w], i, out / allowed.name(w) / f"page-{i + 1:03d}.png")
        for w in allowed.works
        for i in range(counts[w])
    ]
    rows, failures = [], 0
    with Pool(jobs, initializer=_init) as pool:
        done = pool.map(extract_task, tasks)
        facts = {(t[0], t[1]): f for t, f in zip(tasks, done, strict=True)}
        print(f"extracted {len(tasks)} pages", flush=True)
        page_jobs = []
        for w in allowed.works:
            name, entries = allowed.name(w), pages[w]
            fulls4 = [facts[(pdfs[w], i)].pop("coarse") for i in range(counts[w])]
            smalls4 = [pm.coarse(_gray(legato / e["image_imslp"])) for e in entries]
            matrix = pool.map(score_row, [(s4, fulls4) for s4 in smalls4])
            S = np.array([[v for v, _ in r] for r in matrix])
            corr = out / "correspondence"
            corr.mkdir(parents=True, exist_ok=True)
            with open(corr / f"{name}.tsv", "w") as f:
                f.write(
                    "legato_page\\pdf_page\t"
                    + "\t".join(str(j + 1) for j in range(counts[w]))
                    + "\n"
                )
                for e, r in zip(entries, S, strict=False):
                    f.write(f"{e['page']}\t" + "\t".join(_fmt(float(v)) for v in r) + "\n")
            pairs, unpaired = pair_pages(S, [e["page"] for e in entries])
            n = counts[w]
            look_pages = {1, (n + 1) // 2, n} if look else set()
            for i in range(n):
                p = i + 1
                base = {
                    "work": name,
                    "imslp_file": w,
                    "pdf_page": p,
                    "image": f"real_pages/{allowed.split}/{name}/page-{p:03d}.png",
                    **{
                        k: facts[(pdfs[w], i)][k]
                        for k in ("width", "height", "source_bits", "png_bits")
                    },
                    "dpi": round(facts[(pdfs[w], i)]["dpi_x"], 1),
                    "extraction": "embedded image, decoded without resampling",
                    "render_iou": facts[(pdfs[w], i)]["render_agree"],
                }
                job = {"png": out / name / f"page-{p:03d}.png", "base": base}
                if i in pairs:
                    k, how = pairs[i]
                    e = entries[k]
                    wrong_pdf = [(S[k, j], j + 1) for j in range(n) if j != i]
                    wrong_leg = [(S[kk, i], ee["page"]) for kk, ee in enumerate(entries) if kk != k]
                    bw, bwp = max(wrong_pdf) if wrong_pdf else (float("nan"), "")
                    bl, blp = max(wrong_leg) if wrong_leg else (float("nan"), "")
                    base.update(
                        legato_file=e["filename"],
                        pairing=how,
                        match_score=float(S[k, i]),
                        best_wrong_score=float(max(bw, bl)),
                        best_wrong_pdf_page=bwp,
                        best_wrong_legato_page=blp,
                    )
                    job.update(
                        legato=legato / e["image_imslp"],
                        arg=matrix[k][i][1],
                        look=look if p in look_pages else None,
                        stem=f"{name}_p{p:03d}",
                    )
                page_jobs.append(job)
            renumbered = sum(how == "content" for _, how in pairs.values())
            failures += len(unpaired)
            print(
                f"{name}: {len(pairs)} pairs, {renumbered} paired by content, "
                f"{len(unpaired)} LEGATO pages unpaired",
                flush=True,
            )
            if unpaired:
                say(f"{name}: unpaired LEGATO pages {unpaired}")
        results = pool.map(page_task, page_jobs)
    for job, r in zip(page_jobs, results, strict=False):
        rows.append({**job["base"], **r})
    for r in rows:
        if "match_score" in r and not r["match_score"] > r["best_wrong_score"]:
            failures += 1
            say(f"{r['work']} p{r['pdf_page']}: claimed partner is not the best match")
    with open(out / "pages.tsv", "w", newline="") as f:
        wr = csv.writer(f, delimiter="\t", lineterminator="\n")
        wr.writerow(COLUMNS)
        for r in rows:
            wr.writerow([_fmt(r.get(c)) for c in COLUMNS])
    meta = {
        "date": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "split": allowed.split,
        "pdfs": {
            w: {"file": p.name, "sha256": _sha(p), "pages": counts[w]} for w, p in pdfs.items()
        },
        "pixel_convention": "pixel centres at integer coordinates; affine: LEGATO px to page px",
        "pymupdf": pymupdf.VersionBind,
        "opencv": cv2.__version__,
    }
    (out / "run.json").write_text(json.dumps(meta, indent=1) + "\n")
    files = sorted(p for p in out.rglob("*") if p.is_file() and p.name != "SHA256SUMS")
    with open(out / "SHA256SUMS", "w") as f:
        for p in files:
            f.write(f"{_sha(p)}  {p.relative_to(out)}\n")
    print(f"wrote {len(rows)} pages of {len(pdfs)} works; checks failed: {failures}", flush=True)
    if not quiet:
        report(rows)
    return 1 if failures else 0


def report(rows: list[dict]) -> None:
    cols = (
        ("staff_space_px", "space {:.2f}"),
        ("skew_deg", "skew {:+.3f}"),
        ("bend_px_max", "bend {:.1f}px"),
        ("n_staves", "staves {}"),
        ("match_score", "match {:.3f}"),
        ("best_wrong_score", "wrong {:.3f}"),
        ("ecc", "ecc {:.3f}"),
        ("tile_resid_rms_px", "tile {:.2f}px"),
        ("line_resid_median_px", "line {:.2f}px"),
        ("rotation_deg", "rot {:+.3f}"),
    )
    for r in rows:
        parts = [f"{r['work']:>14} p{r['pdf_page']:03d} {r['width']}x{r['height']}"]
        parts += [f.format(r[k]) for k, f in cols if k in r]
        print(" ".join(parts))
    for key in (
        "staff_space_px",
        "staff_space_runs_px",
        "line_thickness_px",
        "n_staves",
        "skew_deg",
        "skew_spread_deg",
        "bend_px_max",
        "bend_space_max",
        "match_score",
        "best_wrong_score",
        "ecc",
        "tile_resid_rms_px",
        "line_resid_median_px",
        "rotation_deg",
        "scale_x",
        "scale_y",
        "render_iou",
        "legato_levels",
        "ink_missing_in_legato",
        "ink_extra_in_legato",
    ):
        for work in sorted({r["work"] for r in rows}):
            s = summary(r.get(key, float("nan")) for r in rows if r["work"] == work)
            print(key, work, json.dumps({k: round(v, 4) for k, v in s.items()}))
