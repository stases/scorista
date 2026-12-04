"""Match a small LEGATO page to a full-resolution page by content and fit the affine map.

1. Coarse score, used for every pair of pages of a work: both pages reduced to 256 px wide, the
   central 84% of the LEGATO page searched in the padded full page over shifts and five scales
   (normalised cross-correlation of the blurred ink, OpenCV TM_CCOEFF_NORMED). It tolerates a
   different crop, margins and small scale changes.
2. Fine map, for the claimed pair: enhanced correlation coefficient (ECC) image alignment with a
   full affine model, at half and then full LEGATO resolution, started from the coarse result.
3. Residual: after the map, local shifts of 128 px tiles by phase correlation.
"""

import cv2
import numpy as np
from pagegeom import compose, resize_map

COARSE_W = 256
SCALES = (0.94, 0.97, 1.0, 1.03, 1.06)
TILE = 128


def ink(gray: np.ndarray, sigma: float = 1.0) -> np.ndarray:
    a = (255.0 - gray.astype(np.float32)) / 255.0
    return cv2.GaussianBlur(a, (0, 0), sigma) if sigma else a


def resize_w(gray: np.ndarray, width: int) -> np.ndarray:
    h, w = gray.shape
    return cv2.resize(gray, (width, max(1, round(h * width / w))), interpolation=cv2.INTER_AREA)


def coarse(gray: np.ndarray) -> np.ndarray:
    return ink(resize_w(gray, COARSE_W))


def coarse_score(small4: np.ndarray, full4: np.ndarray) -> tuple[float, tuple]:
    """Best normalised cross-correlation of the small page's centre in the full page, and the
    (scale, x, y of the template's corner in the unscaled full page, template corner) found."""
    h, w = small4.shape
    my, mx = round(0.08 * h), round(0.08 * w)
    t = small4[my : h - my, mx : w - mx]
    if t.std() < 1e-3:
        return float("nan"), None
    pad = round(0.12 * w)
    best, arg = -1.0, None
    for s in SCALES:
        fs = cv2.resize(full4, None, fx=s, fy=s, interpolation=cv2.INTER_LINEAR)
        fp = cv2.copyMakeBorder(fs, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        if fp.shape[0] < t.shape[0] or fp.shape[1] < t.shape[1]:
            continue
        r = cv2.matchTemplate(fp, t, cv2.TM_CCOEFF_NORMED)
        _, v, _, loc = cv2.minMaxLoc(r)
        if v > best:
            best, arg = float(v), (s, loc[0] - pad, loc[1] - pad, mx, my)
    return best, arg


def initial_warp(arg: tuple, small_w: int, mid_w: int) -> np.ndarray:
    """Warp from small-page pixels to pixels of the full page reduced to width mid_w, from the
    coarse result (half-pixel terms ignored; ECC refines them)."""
    s, lx, ly, mx, my = arg
    k_small, k_mid = small_w / COARSE_W, mid_w / COARSE_W
    return np.array(
        [
            [k_mid / (k_small * s), 0, k_mid * (lx - mx) / s],
            [0, k_mid / (k_small * s), k_mid * (ly - my) / s],
        ],
        np.float32,
    )


def _ecc(t: np.ndarray, i: np.ndarray, w0: np.ndarray) -> tuple[float, np.ndarray]:
    crit = (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 200, 1e-7)
    cc, w = cv2.findTransformECC(t, i, w0.astype(np.float32), cv2.MOTION_AFFINE, crit, None, 5)
    return float(cc), w.astype(float)


def refine(small: np.ndarray, mid: np.ndarray, w0: np.ndarray) -> tuple[float, np.ndarray]:
    """ECC affine warp from small-page pixels to mid-page pixels (mid: full page reduced to about
    the small page's scale), first at half resolution. Returns (correlation, 2 x 3 warp)."""
    t, i = ink(small), ink(mid)
    th, ih = ink(resize_w(small, small.shape[1] // 2)), ink(resize_w(mid, mid.shape[1] // 2))
    up_t = resize_map(small.shape[::-1], th.shape[::-1])  # half-small -> small
    up_i = resize_map(mid.shape[::-1], ih.shape[::-1])  # half-mid -> mid
    down_i = np.linalg.inv(np.vstack([up_i, [0, 0, 1]]))[:2]
    w_half = compose(down_i, compose(w0, up_t))
    _, w_half = _ecc(th, ih, w_half)
    w1 = compose(up_i, compose(w_half, np.linalg.inv(np.vstack([up_t, [0, 0, 1]]))[:2]))
    return _ecc(t, i, w1)


def warp_to_small(mid: np.ndarray, w: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    """The mid page resampled into the small page's frame (white outside the mid page)."""
    return cv2.warpAffine(
        mid,
        np.asarray(w, np.float32),
        (shape[1], shape[0]),
        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=255,
    )


def tile_shifts(small: np.ndarray, warped: np.ndarray) -> np.ndarray:
    """Remaining shift (dx, dy) of each tile with enough ink, in small-page pixels."""
    a, b = ink(small), ink(warped)
    win = cv2.createHanningWindow((TILE, TILE), cv2.CV_32F)
    out = []
    h, w = a.shape
    for y in range(0, h - TILE + 1, TILE):
        for x in range(0, w - TILE + 1, TILE):
            ta, tb = a[y : y + TILE, x : x + TILE], b[y : y + TILE, x : x + TILE]
            if ta.std() < 0.05 or tb.std() < 0.05:
                continue
            (dx, dy), resp = cv2.phaseCorrelate(ta, tb, win)
            if resp >= 0.2:
                out.append((dx, dy))
    return np.asarray(out, float).reshape(-1, 2)


def _norm(a: np.ndarray) -> np.ndarray:
    """Ink from paper level (median) to full ink (99.5th percentile), so that grey paper or a
    different contrast does not count as ink."""
    lo, hi = np.percentile(a, [50, 99.5])
    return np.clip((a - lo) / max(hi - lo, 1e-3), 0, 1)


def pixel_comparison(small: np.ndarray, warped: np.ndarray) -> dict:
    """How the LEGATO pixels relate to the full page carried into the same frame."""
    levels = np.bincount(small.ravel(), minlength=256)
    a, b = _norm(ink(small, 0)), _norm(ink(warped, 0))
    return {
        "legato_levels": int((levels > 0).sum()),
        "legato_frac_0_255": float((levels[0] + levels[255]) / small.size),
        "pixel_corr": float(np.corrcoef(a.ravel(), b.ravel())[0, 1]),
        # ink of the full page that the LEGATO page lacks, and the other way round
        "ink_missing_in_legato": float(np.clip(b - a, 0, None).sum() / max(b.sum(), 1e-6)),
        "ink_extra_in_legato": float(np.clip(a - b, 0, None).sum() / max(a.sum(), 1e-6)),
    }
