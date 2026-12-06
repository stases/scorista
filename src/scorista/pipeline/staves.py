"""Fit the five staff lines inside a detected staff box.

The layout model gives a staff as a box at about 9 px per staff space, which is too coarse
for the reader (it needs the lines to a fraction of a pixel) and says nothing about bend. The
fit works on the ink of the full page:

1. The box, grown by two staff spaces on every side, is cut into vertical strips two staff
   spaces wide. In each strip the darkness profile (share of ink per row) is matched with a
   comb of five teeth: the score of a top line y and a spacing s is the darkness at the five
   lines minus the darkness half way between them, so that a solid dark area (a beam, text)
   scores low and a missing or thin line costs only its own tooth.
2. The comb positions of the strips that look like a staff are fitted by one model of all
   five lines: the top line a polynomial in x (degree up to 3, so a bent staff is followed),
   the spacing linear in x, with points that disagree by more than 0.15 staff spaces dropped
   in turn (a line that follows a beam for a while, a broken line).
3. Every line is then measured again in each strip near the model (darkness centroid within
   0.35 staff spaces), which places thick lines by their centre, and the model is refitted.
4. The staff's left and right ends are where at least three of the five lines carry ink, in
   the longest run that overlaps the box (gaps up to one staff space are bridged, and runs
   less than four staff spaces apart are one staff: a break across all lines). Columns
   inked from the top to the bottom line (a barline, a bracket) do not count as lines; a run
   that reaches one is extended over it, so a staff ends on its start and final barlines.

The result is sampled every `SAMPLE_SPACES` staff spaces as the polylines of layout.json.
"""

from __future__ import annotations

import math

import numpy as np

STRIP_SPACES = 2.0  # width of a measuring strip
SAMPLE_SPACES = 8.0  # distance between line samples written to layout.json
COMB_MIN = 2.0  # comb score (of at most 5) of a strip that shows a staff
TOLERANCE = 0.15  # staff spaces: a point further from the model is dropped
CENTROID_WINDOW = 0.35  # staff spaces either side of a line for its centroid
HITS_MIN = 3  # lines that must carry ink in a column inside the staff
GAP_MAX = 1.0  # staff spaces of a broken stretch still inside the staff
EXTENT_SPACES = 8.0  # how far beyond the box the lines' ends are looked for
JOIN_SPACES = 4.0  # a break across all five lines this long or shorter is inside the staff
STROKE_COVER = 0.8  # share of a column between top and bottom line inked by a vertical stroke


def ink_mask(gray: np.ndarray) -> np.ndarray:
    """Ink as a boolean mask: Otsu's threshold of the grey levels (exact for black and white)."""
    h = np.bincount(gray.ravel(), minlength=256).astype(float)
    p = h / h.sum()
    w = np.cumsum(p)
    mu = np.cumsum(p * np.arange(256))
    between = (mu[-1] * w - mu) ** 2 / (w * (1 - w) + 1e-12)
    return gray <= int(np.argmax(between))


class StaffFitError(ValueError):
    """No five-line staff found where one was expected."""


def comb(profile: np.ndarray, tops: np.ndarray, spaces: np.ndarray) -> np.ndarray:
    """Comb score for every (top, space) pair: darkness on the five lines minus darkness
    between them, with linear interpolation of the profile."""
    rows = np.arange(len(profile), dtype=float)
    on = sum(np.interp(tops[:, None] + k * spaces[None, :], rows, profile) for k in range(5))
    off = sum(
        np.interp(tops[:, None] + (k + 0.5) * spaces[None, :], rows, profile) for k in range(4)
    )
    return on - off


def _model_matrix(x: np.ndarray, k: np.ndarray, degree: int, xc: float, xs: float) -> np.ndarray:
    u = (x - xc) / xs
    cols = [u**d for d in range(degree + 1)] + [k, k * u]
    return np.column_stack(cols)


def _robust_lstsq(a: np.ndarray, y: np.ndarray, tol: float) -> tuple[np.ndarray, np.ndarray]:
    keep = np.ones(len(y), bool)
    for _ in range(10):
        coef = np.linalg.lstsq(a[keep], y[keep], rcond=None)[0]
        r = np.abs(y - a @ coef)
        new = r <= max(tol, 3 * 1.4826 * float(np.median(r[keep])))
        if new.sum() < a.shape[1] + 2 or (new == keep).all():
            break
        keep = new
    return np.linalg.lstsq(a[keep], y[keep], rcond=None)[0], keep


class _Model:
    """y of line k (0 = top) at x: top(x) + k * space(x); straight beyond the fitted x."""

    def __init__(self, x, k, y, degree, tol):
        self.xc = float(np.mean(x))
        self.xs = max(float(np.ptp(x)) / 2, 1.0)
        self.lo, self.hi = float(np.min(x)), float(np.max(x))
        self.degree = degree
        a = _model_matrix(x, k, degree, self.xc, self.xs)
        self.coef, self.keep = _robust_lstsq(a, y, tol)

    def _poly(self, x, k):
        return _model_matrix(x, k, self.degree, self.xc, self.xs) @ self.coef

    def y(self, x, k):
        xa = np.atleast_1d(np.asarray(x, float))
        ka = np.broadcast_to(np.asarray(k, float), xa.shape)
        xc = np.clip(xa, self.lo, self.hi)
        out = self._poly(xc, ka)
        beyond = xa != xc
        if beyond.any():  # continue along the end's tangent
            d = (self._poly(xc + 0.5, ka) - self._poly(xc - 0.5, ka))[beyond]
            out[beyond] += d * (xa - xc)[beyond]
        return out if np.ndim(x) else float(out[0])

    def space(self, x):
        return self.y(x, 1) - self.y(x, 0)


def fit_staff(
    ink: np.ndarray, box, space: float, x_range: tuple[float, float] | None = None
) -> list[list[list[float]]]:
    """The five lines of the staff in `box` (x0, y0, x1, y1 of its lines, roughly) as
    polylines [[x, y], ...] sampled at the same x, top line first. `space` is a guess of the
    staff space (the box height / 4 is used when it is plausible). The lines run where their
    ink does, or over `x_range` when it is given. Raises StaffFitError."""
    h, w = ink.shape
    x0, y0, x1, y1 = (float(v) for v in box)
    guess = (y1 - y0) / 4 if 0.6 * space <= (y1 - y0) / 4 <= 1.6 * space else space
    if not math.isfinite(guess) or guess <= 0 or x1 <= x0 or y1 < y0:
        raise StaffFitError(f"invalid staff window {box}")
    gx0, gx1 = max(0, math.floor(x0 - 2 * guess)), min(w, math.ceil(x1 + 2 * guess))
    gy0, gy1 = max(0, math.floor(y0 - 2 * guess)), min(h, math.ceil(y1 + 2 * guess))
    if gx1 - gx0 < 4 * guess or gy1 - gy0 < 5 * guess:
        raise StaffFitError(f"staff box {box} is too small")
    region = ink[gy0:gy1, gx0:gx1].astype(np.float32)
    sw = max(6, round(STRIP_SPACES * guess))
    starts = list(range(0, region.shape[1] - sw + 1, sw)) or [0]
    centres = np.array([gx0 + a + sw / 2 for a in starts])
    profiles = [region[:, a : a + sw].mean(1) for a in starts]

    # 1. comb per strip
    spaces = guess * np.linspace(0.8, 1.2, 33)
    # the top line within one staff space of the box's top edge
    oy = gy0 + 0.5  # page y of the centre of the region's first row
    tops = np.arange(max(0.0, y0 - oy - guess), y0 - oy + guess, 0.5)
    if not len(tops):
        raise StaffFitError(f"empty staff-line search window in box {box}")
    pts_x, pts_k, pts_y = [], [], []
    for xc, prof in zip(centres, profiles, strict=True):
        score = comb(prof, tops, spaces)
        i, j = np.unravel_index(int(np.argmax(score)), score.shape)
        if score[i, j] < COMB_MIN:
            continue
        for k in range(5):
            pts_x.append(xc)
            pts_k.append(k)
            pts_y.append(oy + tops[i] + k * spaces[j])
    if len(pts_x) < 10:
        raise StaffFitError(f"no five-line staff in box {[round(v, 1) for v in box]}")
    x, k, y = np.array(pts_x), np.array(pts_k, float), np.array(pts_y)
    strips = len(set(pts_x))
    degree = min(3, max(0, strips // 4))
    model = _Model(x, k, y, degree, TOLERANCE * guess)

    # 3. centroid of every line near the model, strip by strip
    rows = np.arange(region.shape[0], dtype=float)
    pts_x, pts_k, pts_y = [], [], []
    for xc, prof in zip(centres, profiles, strict=True):
        s = float(model.space(xc))
        half = CENTROID_WINDOW * s
        for kk in range(5):
            yy = float(model.y(xc, kk)) - oy
            sel = (rows >= yy - half) & (rows <= yy + half)
            if not sel.any():
                continue
            wgt = prof[sel] - prof[sel].min()
            if wgt.sum() <= 0 or prof[sel].max() < 0.3:
                continue
            pts_x.append(xc)
            pts_k.append(kk)
            pts_y.append(oy + float((wgt * rows[sel]).sum() / wgt.sum()))
    if len(pts_x) >= 10:
        x, k, y = np.array(pts_x), np.array(pts_k, float), np.array(pts_y)
        degree = min(3, max(0, len(set(pts_x)) // 4))
        model = _Model(x, k, y, degree, TOLERANCE * guess)
    if not np.all(model.space(centres) > 0.5 * guess):
        raise StaffFitError(f"lines of the staff in box {box} cross or collapse")

    if x_range is not None:
        return _sampled(model, *x_range, guess, h)

    # 4. extent: columns where at least three lines carry ink
    cols = np.arange(
        max(0, math.floor(x0 - EXTENT_SPACES * guess)),
        min(w, math.ceil(x1 + EXTENT_SPACES * guess)),
    )
    hits = np.zeros(len(cols), int)
    thick = max(1, round(0.12 * guess))
    for kk in range(5):
        ys = np.floor(model.y(cols + 0.5, kk)).astype(int)
        ok = np.zeros(len(cols), bool)
        for d in range(-thick, thick + 1):
            yy = np.clip(ys + d, 0, h - 1)
            ok |= ink[yy, cols]
        hits += ok
    # a vertical stroke (barline, bracket) inks every row: it is no evidence of lines, but a
    # staff that reaches it ends on it
    upper, lower = model.y(cols + 0.5, 0), model.y(cols + 0.5, 4)
    t = np.clip(np.floor(upper).astype(int), 0, h)
    b = np.clip(np.floor(lower).astype(int) + 1, 0, h)
    # A polynomial can leave the page in the search margin. Such columns
    # supply no evidence; the rest of the staff can still have a sound fit.
    visible = (upper >= 0) & (lower <= h) & (lower > upper)
    r0, r1 = int(min(t.min(), b.min())), int(max(t.max(), b.max()))
    band = ink[r0:r1, cols[0] : cols[-1] + 1]
    cs = np.vstack([np.zeros((1, len(cols)), np.int32), np.cumsum(band, axis=0, dtype=np.int32)])
    t, b = t - r0, b - r0
    span = np.maximum(b - t, 1)
    i = np.arange(len(cols))
    stroke = (cs[b, i] - cs[t, i]) / span >= STROKE_COVER
    inside = (hits >= HITS_MIN) & ~stroke & visible
    runs, start, gap = [], None, 0
    for i, v in enumerate(inside):
        if v:
            start = i if start is None else start
            gap = 0
        elif start is not None:
            gap += 1
            if gap > GAP_MAX * guess:
                runs.append((start, i - gap))
                start, gap = None, 0
    if start is not None:
        runs.append((start, len(inside) - 1 - gap))
    # stretches of one staff split by a break across all its lines are one staff
    joined: list[list[int]] = []
    for a, b in runs:
        if joined and a - joined[-1][1] <= JOIN_SPACES * guess:
            joined[-1][1] = b
        else:
            joined.append([a, b])
    runs = [(a, b) for a, b in joined if cols[b] >= x0 and cols[a] <= x1]
    if not runs:
        raise StaffFitError(f"staff lines in box {box} carry no ink")
    a, b = max(runs, key=lambda r: r[1] - r[0])
    while a > 0 and stroke[a - 1]:
        a -= 1
    while b < len(cols) - 1 and stroke[b + 1]:
        b += 1
    sx0, sx1 = float(cols[a]), float(cols[b] + 1)
    if sx1 - sx0 < 4 * guess:
        raise StaffFitError(f"staff in box {box} is shorter than four staff spaces")
    return _sampled(model, sx0, sx1, guess, h)


def _sampled(
    model: _Model, sx0: float, sx1: float, guess: float, height: int
) -> list[list[list[float]]]:
    n = max(2, math.ceil((sx1 - sx0) / (SAMPLE_SPACES * guess)) + 1)
    xs = np.round(np.linspace(sx0, sx1, n), 2)
    lines = [
        [[float(xx), round(float(yy), 2)] for xx, yy in zip(xs, model.y(xs, kk), strict=True)]
        for kk in range(5)
    ]
    ys = np.asarray(lines)[:, :, 1]
    if ys.min() < 0 or ys.max() > height:
        raise StaffFitError("staff lines leave the page near the ends of the fit")
    if np.any(np.diff(ys, axis=0) <= 0):
        raise StaffFitError("staff lines cross near the ends of the fit")
    return lines


def staff_space_of(lines) -> float:
    """Mean distance between neighbouring lines over the samples (layout.json's rule)."""
    return sum((lines[4][i][1] - lines[0][i][1]) / 4 for i in range(len(lines[0]))) / len(lines[0])
