# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "numpy==2.5.5",
#     "opencv-python-headless==5.1.0.95",
#     "pillow==13.0.0",
# ]
# ///
"""Measure the look of black-and-white score pages in staff spaces, without labels.

The staff lines are the anchor: `staffgeom.measure` (scripts/real_pages) finds the staves and
fits each line. Everything else comes from run lengths and connected components near them:

* staff-line thickness: the vertical ink run through each fitted line centre, per column, where
  that run is shorter than 0.6 staff spaces (no symbol on the line);
* edge raggedness: robust standard deviation of a clean line's top and bottom edge around a
  running median one staff space long;
* lines removed: ink runs through a line centre no longer than twice the page's line
  thickness are erased; stems, beams and noteheads that cross a line keep their pixels;
* filled noteheads: components of the lines-removed ink after an opening with an ellipse
  0.65 staff spaces across, 0.9-2.0 spaces wide, 0.7-1.4 high, 1.05-1.7 times as wide as
  high and at least 60% filled;
* stems and barlines: components of pixels in vertical runs of at least 2.8 staff spaces whose
  median row width is at most 0.6 spaces; a barline spans a whole staff with no notehead at its
  ends, a stem has a notehead within one staff space of an end;
* beams: pixels in vertical runs of 0.3-1.3 staff spaces (and stems, so that a beam is not cut
  at each stem), opened with a horizontal line 1.5 spaces long, in components at least 1.5
  spaces wide that touch two stems; thickness = vertical run per column, gap =
  white run between two such runs in one column; thickness counts only runs with no staff-line
  centre in them; merged = a staff-line centre within 0.75 line thicknesses of the run's top or
  bottom row, among runs inside a staff;
* specks: ink components under 0.03 square staff spaces; holes: enclosed white components
  under 0.05 square staff spaces;
* skew, fan (spread of staff angles on a page) and bend per staff from `staffgeom`.

Run as `python measure.py OUT.npy PAGE.png ...`, or `--real $SCORISTA_DATA` for the
validation scans; `--low` measures grey low-resolution pages (tone, darkness, line ink).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "real_pages"))
import staffgeom  # noqa: E402


def vertical_runs(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per pixel, the length and start row of the vertical ink run it belongs to (0 off ink)."""
    h, w = mask.shape
    col = np.zeros((w, h + 1), bool)
    col[:, :h] = mask.T
    flat = col.ravel()
    start = flat & ~np.concatenate(([False], flat[:-1]))
    run_id = np.cumsum(start) * flat
    lengths = np.bincount(run_id)
    lengths[0] = 0
    first = np.zeros(len(lengths), np.int64)
    first[run_id[start]] = np.flatnonzero(start) % (h + 1)
    length = lengths[run_id].reshape(w, h + 1)[:, :h].T
    top = first[run_id].reshape(w, h + 1)[:, :h].T
    return np.ascontiguousarray(length), np.ascontiguousarray(top)


def line_samples(staves, shape):
    """(staff index, line index, x, y) of every column along every fitted staff line."""
    h, w = shape
    out = []
    for si, st in enumerate(staves):
        for li, ln in enumerate(st["lines"]):
            xs = np.arange(max(0, int(ln["x0"])), min(w, int(ln["x1"]) + 1))
            ys = np.rint(np.polyval(ln["fit"], xs)).astype(int)
            ok = (ys >= 0) & (ys < h)
            out.append((si, li, xs[ok], ys[ok]))
    return out


def running_median(values: np.ndarray, window: int) -> np.ndarray:
    half = window // 2
    padded = np.pad(values, half, mode="edge")
    view = np.lib.stride_tricks.sliding_window_view(padded, 2 * half + 1)
    return np.median(view, axis=1)


def raggedness(edges: np.ndarray, window: int) -> np.ndarray:
    """Residuals of an edge around its running median, over contiguous stretches >= window."""
    return edges - running_median(edges.astype(float), window)


def staff_band(staves, shape, space, pad=1.0):
    h, w = shape
    band = np.zeros(shape, bool)
    for st in staves:
        top, bottom = st["lines"][0], st["lines"][4]
        x0 = max(0, int(min(top["x0"], bottom["x0"])))
        x1 = min(w, int(max(top["x1"], bottom["x1"])) + 1)
        xs = np.arange(x0, x1)
        y0 = np.clip(np.polyval(top["fit"], xs) - pad * space, 0, h - 1).astype(int)
        y1 = np.clip(np.polyval(bottom["fit"], xs) + pad * space, 0, h - 1).astype(int)
        rows = np.arange(h)[:, None]
        band[:, x0:x1] |= (rows >= y0) & (rows <= y1)
    return band


def components(mask: np.ndarray):
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    return n, labels, stats


def measure_page(gray: np.ndarray, debug: bool = False) -> dict:
    """Samples of every quantity, in staff spaces unless named otherwise."""
    mask = gray < 128
    stats, staves = staffgeom.measure(gray)
    if not staves:
        return {"n_staves": 0}
    S = stats["staff_space_px"]
    h, w = mask.shape
    length, top = vertical_runs(mask)
    out: dict = {
        "staff_space_px": S,
        "n_staves": len(staves),
        "skew_deg": stats["skew_deg"],
        "fan_deg": stats["skew_spread_deg"],
        "bend": np.array([st["bend_px"] / S for st in staves]),
    }

    # Staff-line thickness and edges.
    thick, rag = [], []
    lines = line_samples(staves, mask.shape)
    for _, _, xs, ys in lines:
        run = length[ys, xs]
        ok = (run > 0) & (run < 0.6 * S)
        thick.append(run[ok])
    thick = np.concatenate(thick) if thick else np.zeros(0)
    T = float(np.median(thick)) if len(thick) else 0.0
    out["line"] = thick / S
    window = max(5, int(round(S)))
    for _, _, xs, ys in lines:
        run = length[ys, xs]
        clean = (run >= 0.5 * T) & (run <= 1.5 * T) & (run > 0)
        # contiguous clean stretches at least one staff space long
        edges = np.flatnonzero(np.diff(np.concatenate(([0], clean.astype(np.int8), [0]))))
        for a, b in zip(edges[::2], edges[1::2], strict=True):
            if b - a < 2 * window:
                continue
            t = top[ys[a:b], xs[a:b]].astype(float)
            bot = t + run[a:b]
            rag.append(raggedness(t, window))
            rag.append(raggedness(bot, window))
    rag = np.concatenate(rag) if rag else np.zeros(0)
    out["ragged_px"] = rag
    out["ragged"] = rag / S

    # Erase thin runs through the line centres.
    erase = np.zeros(mask.shape, bool)
    for _, _, xs, ys in lines:
        run = length[ys, xs]
        sel = (run > 0) & (run <= 2 * T + 1)
        for x, y0, n in zip(xs[sel], top[ys[sel], xs[sel]], run[sel], strict=True):
            erase[y0 : y0 + n, x] = True
    clean = mask & ~erase

    # Filled noteheads.
    k = max(3, int(round(0.65 * S)) | 1)
    ellipse = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    opened = cv2.morphologyEx(clean.astype(np.uint8), cv2.MORPH_OPEN, ellipse)
    n, _, st = components(opened)
    heads = []
    for x, y, bw, bh, area in st[1:]:
        ratio = bw / bh
        if (
            0.9 * S <= bw <= 2.0 * S
            and 0.7 * S <= bh <= 1.4 * S
            and 1.05 <= ratio <= 1.7
            and (area >= 0.6 * bw * bh)
        ):
            heads.append((x, y, bw, bh))
    heads = np.array(heads, float).reshape(-1, 4)
    out["head_w"] = heads[:, 2] / S
    out["head_h"] = heads[:, 3] / S

    # Stems and barlines.
    clen, ctop = vertical_runs(clean)
    vertical = clen >= 2.8 * S
    n, lab, st = components(vertical)
    vlab = lab
    stems, bars = [], []
    centres = np.column_stack((heads[:, 0] + heads[:, 2] / 2, heads[:, 1] + heads[:, 3] / 2))
    staff_y = [
        (np.polyval(s["lines"][0]["fit"], w / 2), np.polyval(s["lines"][4]["fit"], w / 2))
        for s in staves
    ]
    for i in range(1, n):
        x, y, bw, bh, area = st[i]
        if bw > 0.8 * S:
            continue
        rows = lab[y : y + bh, x : x + bw] == i
        widths = rows.sum(axis=1)
        width = float(np.median(widths[widths > 0]))
        if width > 0.6 * S:
            continue
        cx = x + bw / 2
        near = (np.abs(centres[:, 0] - cx) < 1.2 * S) & (
            (np.abs(centres[:, 1] - y) < 1.0 * S) | (np.abs(centres[:, 1] - (y + bh)) < 1.0 * S)
        )
        spans = any(y <= a + 0.3 * S and y + bh >= b - 0.3 * S for a, b in staff_y)
        if near.any():
            stems.append(width)
        elif spans:
            bars.append(width)
    out["stem"] = np.array(stems) / S
    out["barline"] = np.array(bars) / S

    # Beams.
    # Stems are added before the horizontal opening so that a beam is not cut at each stem.
    beamish = ((clen >= 0.3 * S) & (clen <= 1.3 * S)) | vertical
    line_k = max(3, int(round(1.5 * S)) | 1)  # odd: an even kernel shifts the opening
    beams = cv2.morphologyEx(
        beamish.astype(np.uint8), cv2.MORPH_OPEN, np.ones((1, line_k), np.uint8)
    ).astype(bool)
    # A beam is at least 2 spaces long and touches at least two long vertical strokes (stems);
    # slurs, hairpins and text are dropped by this.
    n, lab, st = components(beams)
    near = cv2.dilate(lab.astype(np.float32), np.ones((5, 5), np.uint8)).astype(np.int64)
    touch = np.unique(np.column_stack((near[vertical], vlab[vertical])), axis=0)
    touch = touch[touch[:, 0] > 0]
    stems_per = np.bincount(touch[:, 0], minlength=n)
    keep = np.zeros(n, bool)
    keep[1:] = (st[1:, 2] >= 1.5 * S) & (stems_per[1:] >= 2)
    beams &= keep[lab]
    # Each sampled column of a beam component gives the whole run of the lines-removed ink
    # there (the opening trims slanted beams, so its own runs are too thin).
    starts = beams & ~np.vstack((np.zeros((1, w), bool), beams[:-1]))
    ys, xs = np.nonzero(starts)
    sel = xs % 2 == 0
    ys, xs = ctop[ys[sel], xs[sel]], xs[sel]
    pairs = np.unique(np.column_stack((xs, ys)), axis=0)
    xs, ys = pairs[:, 0], pairs[:, 1]
    beam_run = clen[ys, xs] <= 1.3 * S  # not a stem column
    xs, ys = xs[beam_run], ys[beam_run]
    blen = clen[ys, xs]
    ends = ys + blen
    # Relation to the staff lines: a line centre deeper than 0.75 line thicknesses inside the
    # run is crossed (hidden in the beam, as in any engraving); one within that distance of the
    # run's top or bottom row has merged with the beam's edge (overlapping it or across a
    # closed gap).
    line_rows = np.full((len(staves) * 5, w), -1, int)
    for j, (_, _, lx, ly) in enumerate(lines):
        line_rows[j, lx] = ly
    rows = line_rows[:, xs]
    present = rows >= 0
    inside = present & (rows >= ys) & (rows < ends)
    near_edge = present & (rows >= ys - 0.75 * T) & (rows < ends + 0.75 * T)
    near_edge &= (rows - ys < 0.75 * T) | (ends - 1 - rows < 0.75 * T)
    in_staff = present.reshape(len(staves), 5, -1).all(axis=1)
    in_staff &= (ys[None] >= rows[0::5] - 0.5 * S) & (ends[None] <= rows[4::5] + 0.5 * S)
    in_staff = in_staff.any(axis=0)
    out["beam"] = blen[~inside.any(axis=0)] / S  # runs with no staff line in them
    out["beam_fused"] = near_edge.any(axis=0)[in_staff].astype(float)
    # gap: white between the end of one beam run and the start of the next in the column
    order = np.lexsort((ys, xs))
    xs_o, ys_o, ends_o = xs[order], ys[order], ends[order]
    same = xs_o[1:] == xs_o[:-1]
    gap = ys_o[1:] - ends_o[:-1]
    out["beam_gap"] = gap[same & (gap > 0) & (gap < 0.6 * S)] / S

    # Ink share, specks, holes.
    band = staff_band(staves, mask.shape, S)
    out["black_page"] = float(mask.mean())
    out["black_staff"] = float(mask[band].mean())
    n, lab, st = components(mask)
    area = st[1:, 4] / S**2
    out["speck_area"] = area[area < 0.03]
    out["specks_per_1000"] = 1000 * float((area < 0.03).sum()) / (h * w / S**2)
    n, lab, st = components(~mask)
    border = (st[1:, 0] == 0) | (st[1:, 1] == 0) | (st[1:, 0] + st[1:, 2] == w)
    border |= st[1:, 1] + st[1:, 3] == h
    area = st[1:, 4][~border] / S**2
    out["hole_area"] = area[area < 0.05]
    out["holes_per_1000_ink"] = 1000 * float((area < 0.05).sum()) / max(mask.sum() / S**2, 1)
    if debug:
        out["_debug"] = {"heads": heads, "beams": beams, "vertical": vertical, "staves": staves}
    return out


def measure_low(gray: np.ndarray) -> dict:
    """Grey low-resolution page: tone histogram, darkness per staff band, line ink width."""
    stats, staves = staffgeom.measure(gray)
    out = {
        "pure_white": float((gray >= 250).mean()),
        "pure_black": float((gray <= 5).mean()),
        "dark": float((255 - gray.astype(float)).mean() / 255),
        "n_staves": len(staves),
    }
    if not staves:
        return out
    S = stats["staff_space_px"]
    out["staff_space_px"] = S
    nonwhite = gray < 250
    out["grey_of_nonwhite"] = float(((gray > 5) & nonwhite).sum() / max(nonwhite.sum(), 1))
    band = staff_band(staves, gray.shape, S)
    dark = (255 - gray.astype(float)) / 255
    out["dark_staff"] = float(dark[band].mean())
    # Line ink width: darkness summed across a window of +-0.4 spaces around each line centre,
    # in columns where that window holds no other ink (darkness at its ends below 0.1).
    half = max(2, int(round(0.4 * S)))
    widths = []
    for _, _, xs, ys in line_samples(staves, gray.shape):
        ok = (ys - half >= 0) & (ys + half < gray.shape[0])
        xs, ys = xs[ok], ys[ok]
        win = np.stack([dark[ys + d, xs] for d in range(-half, half + 1)])
        clean = (win[0] < 0.1) & (win[-1] < 0.1)
        widths.append(win[:, clean].sum(axis=0))
    widths = np.concatenate(widths) if widths else np.zeros(0)
    out["line_ink"] = widths / S
    return out


def debug_image(gray: np.ndarray, path: str) -> None:
    """The page's top-left system with what was found: lines (magenta), noteheads (green),
    stems and barlines (blue: all long vertical strokes), beams (orange)."""
    res = measure_page(gray, debug=True)
    d = res["_debug"]
    rgb = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    rgb[d["vertical"]] = (rgb[d["vertical"]] * 0.3 + np.array([255, 80, 0]) * 0.7).astype(np.uint8)
    rgb[d["beams"]] = (rgb[d["beams"]] * 0.3 + np.array([0, 140, 255]) * 0.7).astype(np.uint8)
    for x, y, bw, bh in d["heads"].astype(int):
        cv2.rectangle(rgb, (x, y), (x + bw, y + bh), (0, 170, 0), 2)
    for st in d["staves"]:
        for ln in st["lines"]:
            xs = np.arange(int(ln["x0"]), int(ln["x1"]), 4)
            ys = np.polyval(ln["fit"], xs)
            pts = np.column_stack((xs, ys)).astype(np.int32)
            cv2.polylines(rgb, [pts], False, (255, 0, 255), 1)
    S = res["staff_space_px"]
    top = int(np.polyval(d["staves"][0]["lines"][0]["fit"], 0))
    y0 = max(0, top - int(3 * S))
    crop = rgb[y0 : y0 + int(40 * S), : int(50 * S)]
    cv2.imwrite(path, crop)


ALLOWED = {"IMSLP28078", "IMSLP407265"}  # the two validation works; nothing else is read


def real_inputs(data: Path) -> tuple[list[str], list[str]]:
    """Full pages and their LEGATO pages of the validation works, from real_pages' pages.tsv;
    each LEGATO page is checked against legato_quartets/works.tsv."""
    rows = list(csv.DictReader((data / "real_pages/validation/pages.tsv").open(), delimiter="\t"))
    assert {r["imslp_file"] for r in rows} <= ALLOWED
    works = {
        r["filename"]: r["imslp_file_id"]
        for r in csv.DictReader((data / "legato_quartets/works.tsv").open(), delimiter="\t")
    }
    wanted = {r["legato_file"] for r in rows}
    legato = {}
    with (data / "legato_quartets/pages.jsonl").open() as f:
        for line in f:
            entry = json.loads(line)
            name = entry["filename"]
            if name in wanted and works.get(name) in ALLOWED:
                legato[name] = str(data / "legato_quartets" / entry["image_imslp"])
    full = [str(data / r["image"]) for r in rows]
    low = [legato[r["legato_file"]] for r in rows if r["legato_file"] in legato]
    return full, low


def _job(args):
    path, low = args
    gray = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    return path, (measure_low if low else measure_page)(gray)


def run(paths: list[str], low: bool, jobs: int) -> dict:
    with Pool(jobs) as pool:
        out = dict(pool.imap(_job, [(p, low) for p in paths]))
    for p, r in out.items():
        print(Path(p).name, r.get("n_staves"), flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path, help="output .npy (dict path -> samples)")
    ap.add_argument("pages", nargs="*")
    ap.add_argument("--real", type=Path, help="SCORISTA_DATA: measure the validation scans")
    ap.add_argument("--low", action="store_true", help="grey low-resolution pages")
    ap.add_argument("--debug", type=Path, help="folder for overlays of the first two pages")
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()
    if args.real:
        full, low = real_inputs(args.real)
        pages = low if args.low else full
    else:
        pages = args.pages
    if args.debug and not args.low:
        args.debug.mkdir(parents=True, exist_ok=True)
        for p in pages[:: max(1, len(pages) // 2)][:3]:
            gray = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
            debug_image(gray, str(args.debug / f"{Path(p).parent.name}_{Path(p).stem}_found.png"))
    np.save(args.out, run(pages, args.low, args.jobs), allow_pickle=True)


if __name__ == "__main__":
    main()
