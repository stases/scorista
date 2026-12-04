"""Staff space, skew and bend of the staff lines of a full-resolution page.

A small measurement written for these pages, numpy only:

1. Staff space and line thickness from vertical run lengths of the ink (mode of black runs, mode
   of the distance from one black run's start to the next).
2. Line centres in vertical strips four staff spaces wide: rows where at least 60% of the strip is
   ink, in runs no thicker than about two line thicknesses, give one centre each.
3. Centres are linked from strip to strip into lines (within 0.3 staff spaces of the prediction);
   lines that cover less than 30% of the page width are dropped (beams, ledger lines, text).
4. Five consecutive lines one staff space apart form a staff.

Per staff, from the points of its five lines pooled (each line moved by its offset from the top
line): skew is the angle of a robust straight fit (positive: falls to the right, y down); bend is
the largest distance between a robust cubic fit and that straight fit. Pixel centres sit at
integer coordinates.
"""

import math

import numpy as np

COVER = 0.6


def ink_mask(gray: np.ndarray) -> np.ndarray:
    """Ink as a boolean mask; Otsu threshold for grey scans, exact for black-and-white ones."""
    h = np.bincount(gray.ravel(), minlength=256).astype(float)
    p = h / h.sum()
    w = np.cumsum(p)
    mu = np.cumsum(p * np.arange(256))
    sb = (mu[-1] * w - mu) ** 2 / (w * (1 - w) + 1e-12)
    return gray <= int(np.argmax(sb))


def run_lengths(mask: np.ndarray, step: int = 3) -> tuple[float, float]:
    """Staff space and line thickness in pixels from vertical runs of every step-th column."""
    cols = mask[:, ::step].astype(np.int8)
    z = np.zeros((1, cols.shape[1]), np.int8)
    d = np.diff(np.vstack([z, cols, z]), axis=0).T
    sc, sr = np.nonzero(d == 1)
    _, er = np.nonzero(d == -1)
    black = er - sr
    combo = (sr[1:] - sr[:-1])[sc[1:] == sc[:-1]]
    n = max(int(black.max(initial=1)), int(combo.max(initial=1))) + 2
    hb = np.bincount(black, minlength=n)
    t = int(np.argmax(hb[1:])) + 1
    hc = np.bincount(combo, minlength=n).astype(float)
    hc[: t + 3] = 0
    m = int(np.argmax(hc))

    def centroid(hist, i):
        lo, hi = max(i - 1, 1), min(i + 2, len(hist))
        return float((hist[lo:hi] * np.arange(lo, hi)).sum() / max(hist[lo:hi].sum(), 1))

    return centroid(hc, m), centroid(hb, t)


def strip_centres(mask: np.ndarray, x0: int, x1: int, thickness: float) -> list[float]:
    prof = mask[:, x0:x1].mean(1)
    on = np.concatenate([[False], prof >= COVER, [False]]).astype(np.int8)
    starts = np.nonzero(np.diff(on) == 1)[0]
    ends = np.nonzero(np.diff(on) == -1)[0]
    out = []
    for a, b in zip(starts, ends, strict=True):
        if b - a > 2 * thickness + 2:
            continue
        w = prof[a:b]
        out.append(float((w * np.arange(a, b)).sum() / w.sum()))
    return out


def track(centres: list[list[float]], xs: np.ndarray, space: float) -> list[np.ndarray]:
    """Link strip centres into lines; each line is an (n, 2) array of (x, y)."""
    lines: list[list[tuple[float, float, int]]] = []
    for k, ys in enumerate(centres):
        free = set(range(len(ys)))
        pairs = []
        for li, ln in enumerate(lines):
            if k - ln[-1][2] > 4:
                continue
            if len(ln) >= 3:
                (xa, ya, _), (xb, yb, _) = ln[-3], ln[-1]
                pred = yb + (yb - ya) / (xb - xa) * (xs[k] - xb)
            else:
                pred = ln[-1][1]
            for j in free:
                d = abs(ys[j] - pred)
                if d <= 0.3 * space:
                    pairs.append((d, li, j))
        used = set()
        for _, li, j in sorted(pairs):
            if li in used or j not in free:
                continue
            lines[li].append((float(xs[k]), ys[j], k))
            used.add(li)
            free.discard(j)
        for j in free:
            lines.append([(float(xs[k]), ys[j], k)])
    return [np.array([(x, y) for x, y, _ in ln]) for ln in lines]


def robust_fit(
    x: np.ndarray, y: np.ndarray, deg: int, tol: float, keep: np.ndarray | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """Polynomial fit that drops points further than tol (or 3 robust sigmas) from the fit."""
    keep = np.ones(len(x), bool) if keep is None else keep.copy()
    for _ in range(8):
        c = np.polyfit(x[keep], y[keep], deg)
        r = np.abs(y - np.polyval(c, x))
        new = r <= max(tol, 3 * 1.4826 * float(np.median(r[keep])))
        if new.sum() < deg + 2 or (new == keep).all():
            break
        keep = new
    return np.polyfit(x[keep], y[keep], deg), keep


def line_shape(pts: np.ndarray, space: float) -> dict:
    """Straight and cubic fit of one tracked line (the cubic is used for drawing)."""
    x, y = pts[:, 0], pts[:, 1]
    c1, keep = robust_fit(x, y, 1, 0.15 * space)
    c3 = robust_fit(x, y, 3, 0.15 * space, keep)[0] if keep.sum() >= 8 else c1
    return {"lin": c1, "fit": c3, "x0": float(x.min()), "x1": float(x.max()), "pts": pts}


def staff_shape(st: dict, space: float) -> None:
    """Skew and bend of a staff from the points of all five lines, each moved by its offset from
    the top line, so that a line that follows a beam for a while disagrees with the other four and
    its points are dropped. Adds skew_deg, bend_px, space and per-line inlier masks to st."""
    xc = float(np.median(np.concatenate([ln["pts"][:, 0] for ln in st["lines"]])))
    off = [np.polyval(ln["lin"], xc) - np.polyval(st["lines"][0]["lin"], xc) for ln in st["lines"]]
    x = np.concatenate([ln["pts"][:, 0] for ln in st["lines"]])
    y = np.concatenate([ln["pts"][:, 1] - o for ln, o in zip(st["lines"], off, strict=True)])
    c1, keep = robust_fit(x, y, 1, 0.15 * space)
    c3, keep3 = robust_fit(x, y, 3, 0.15 * space, keep)
    xx = np.linspace(x[keep3].min(), x[keep3].max(), 64)
    st["skew_deg"] = math.degrees(math.atan(c1[0]))
    st["bend_px"] = float(np.max(np.abs(np.polyval(c3, xx) - np.polyval(c1, xx))))
    st["space"] = float(off[4] / 4)
    st["inlier_frac"] = float(keep3.mean())
    i = 0
    for ln in st["lines"]:
        n = len(ln["pts"])
        ln["keep"] = keep3[i : i + n]
        i += n


def measure(gray: np.ndarray) -> tuple[dict, list[dict]]:
    """Per-page statistics and the staves found (each with five fitted lines and their points)."""
    mask = ink_mask(gray)
    h, w = mask.shape
    space, thick = run_lengths(mask)
    sw = max(8, round(4 * space))
    edges = np.arange(0, w - sw + 1, sw)
    xs = edges + (sw - 1) / 2
    centres = [strip_centres(mask, a, a + sw, thick) for a in edges]
    lines = [ln for ln in track(centres, xs, space) if len(ln) >= 3 and np.ptp(ln[:, 0]) >= 0.3 * w]
    shapes = [line_shape(ln, space) for ln in lines]
    shapes.sort(key=lambda s: np.polyval(s["lin"], w / 2))
    staves, run = [], [shapes[0]] if shapes else []
    for s in shapes[1:] + [None]:
        gap = None if s is None else np.polyval(s["lin"], w / 2) - np.polyval(run[-1]["lin"], w / 2)
        if gap is not None and 0.7 * space <= gap <= 1.3 * space:
            run.append(s)
            continue
        if len(run) >= 5:
            # a short extra line next to a staff (a beam row): keep the five best-supported lines
            k = max(range(len(run) - 4), key=lambda i: sum(len(r["pts"]) for r in run[i : i + 5]))
            staves.append({"lines": run[k : k + 5]})
        run = [s] if s is not None else []
    for st in staves:
        staff_shape(st, space)
    nan = float("nan")
    skews = [st["skew_deg"] for st in staves]
    bends = [st["bend_px"] for st in staves]
    sp = float(np.median([st["space"] for st in staves])) if staves else nan
    stats = {
        "n_lines": len(lines),
        "n_staves": len(staves),
        "lines_outside_staves": len(lines) - 5 * len(staves),
        "staff_space_px": sp,
        "staff_space_runs_px": space,
        "line_thickness_px": thick,
        "skew_deg": float(np.median(skews)) if skews else nan,
        "skew_spread_deg": float(np.ptp(skews)) if skews else nan,
        "bend_px_median": float(np.median(bends)) if bends else nan,
        "bend_px_max": float(np.max(bends)) if bends else nan,
        "bend_space_max": float(np.max(bends) / sp) if bends else nan,
        "inlier_frac_min": float(min(st["inlier_frac"] for st in staves)) if staves else nan,
    }
    return stats, staves


def line_offsets(
    small: np.ndarray, staves: list[dict], to_small: np.ndarray, small_space: float
) -> np.ndarray:
    """Vertical offset, in small-page pixels, between each full-page line centre carried into the
    small page and the centre of the staff line seen there (darkness centroid in a window of
    +-0.45 staff spaces, over a strip 4 staff spaces wide). An independent check of a page map."""
    dark = 255.0 - small.astype(float)
    hs, ws = small.shape
    half = max(2, round(0.45 * small_space))
    hw = max(2, round(2 * small_space))
    out = []
    a = np.asarray(to_small, float)
    for st in staves:
        for ln in st["lines"]:
            for X, Y in ln["pts"][ln["keep"]]:
                x, y = a[:, :2] @ (X, Y) + a[:, 2]
                xi, yi = round(x), round(y)
                if xi - hw < 0 or xi + hw >= ws or yi - half < 0 or yi + half >= hs:
                    continue
                prof = dark[yi - half : yi + half + 1, xi - hw : xi + hw + 1].mean(1)
                prof = prof - prof.min()
                if prof.sum() <= 0:
                    continue
                out.append(
                    float((prof * np.arange(yi - half, yi + half + 1)).sum() / prof.sum() - y)
                )
    return np.asarray(out)
