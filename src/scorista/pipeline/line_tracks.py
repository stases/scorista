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

from bisect import bisect_left, bisect_right

import numpy as np

from .staves import ink_mask

COVER = 0.6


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
            # Strip centres arrive in row order. Only neighbours of the predicted
            # row can match, even on a dense orchestral score.
            lo = bisect_left(ys, pred - 0.3 * space)
            hi = bisect_right(ys, pred + 0.3 * space)
            for j in range(lo, hi):
                pairs.append((abs(ys[j] - pred), li, j))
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


def tracked_staves(gray: np.ndarray):
    """Find groups of five long parallel tracks, and their pixel spacing and thickness."""
    mask = ink_mask(gray)
    w = mask.shape[1]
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
    return staves, space, thick, len(lines)
