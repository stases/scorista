"""Small pure helpers: affine maps between page frames and straight-line statistics of staff lines.

Pixel convention throughout: pixel centres sit at integer coordinates (OpenCV), x to the right,
y down. An affine map is a 2 x 3 matrix M with [X, Y] = M @ [x, y, 1].
"""

import math

import numpy as np


def as3(m: np.ndarray) -> np.ndarray:
    return np.vstack([np.asarray(m, float).reshape(2, 3), [0.0, 0.0, 1.0]])


def compose(outer: np.ndarray, inner: np.ndarray) -> np.ndarray:
    """The map x -> outer(inner(x)), as 2 x 3."""
    return (as3(outer) @ as3(inner))[:2]


def resize_map(src_size: tuple[int, int], dst_size: tuple[int, int]) -> np.ndarray:
    """Map from pixel coordinates of a resized image (dst) back to the original (src).

    Sizes are (width, height). Matches cv2.resize: X = (u + 0.5) * W / w - 0.5."""
    sx, sy = src_size[0] / dst_size[0], src_size[1] / dst_size[1]
    return np.array([[sx, 0.0, 0.5 * sx - 0.5], [0.0, sy, 0.5 * sy - 0.5]])


def apply(m: np.ndarray, xy: np.ndarray) -> np.ndarray:
    xy = np.asarray(xy, float).reshape(-1, 2)
    return xy @ np.asarray(m, float)[:, :2].T + np.asarray(m, float)[:, 2]


def describe(m: np.ndarray) -> dict:
    """Scale along x and y, rotation in degrees and shear of the linear part."""
    a = np.asarray(m, float)[:, :2]
    sx = math.hypot(a[0, 0], a[1, 0])
    rot = math.degrees(math.atan2(a[1, 0], a[0, 0]))
    det = float(np.linalg.det(a))
    shear = (a[0, 0] * a[0, 1] + a[1, 0] * a[1, 1]) / (sx * sx)
    return {"scale_x": sx, "scale_y": det / sx, "rotation_deg": rot, "shear": shear}


def format_affine(m: np.ndarray) -> str:
    return " ".join(f"{v:.6g}" for v in np.asarray(m, float).ravel())


def parse_affine(s: str) -> np.ndarray:
    v = [float(t) for t in s.split()]
    if len(v) != 6:
        raise ValueError(f"an affine map has six numbers, got {len(v)}")
    return np.array(v).reshape(2, 3)


def line_stats(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Skew of a sampled line in degrees (positive: falls to the right, y down) and its bend:
    the largest distance in pixels between the line and its least-squares straight fit."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    k, c = np.polyfit(x, y, 1)
    return math.degrees(math.atan(k)), float(np.max(np.abs(y - (k * x + c))))


def summary(values) -> dict:
    v = np.asarray([x for x in values if x == x], float)
    if v.size == 0:
        return {"n": 0}
    q = np.percentile(v, [0, 5, 25, 50, 75, 95, 100])
    keys = ("min", "p5", "p25", "median", "p75", "p95", "max")
    return {
        "n": int(v.size),
        "mean": float(v.mean()),
        **dict(zip(keys, map(float, q), strict=True)),
    }


def pair_pages(
    scores: np.ndarray, numbers: list[int], margin: float = 0.2
) -> tuple[dict[int, tuple[int, str]], list[int]]:
    """Pair LEGATO pages (rows of scores) with PDF pages (columns, 0-based).

    A LEGATO page numbered N goes to PDF page N when that pair scores at least as high as any
    other PDF page ("number"). Otherwise it goes to its best PDF page if that leads the next best
    by at least margin ("content"). Returns {PDF index: (row, how)} and the LEGATO page numbers
    left unpaired, including every page of a conflict where two rows claim one PDF page."""
    n = scores.shape[1]
    pick: dict[int, list[tuple[int, str]]] = {}
    failed = []
    for k, number in enumerate(numbers):
        row = np.where(np.isnan(scores[k]), -np.inf, scores[k])
        if not np.isfinite(row).any():
            failed.append(number)
            continue
        best = int(np.argmax(row))
        claim = number - 1
        if 0 <= claim < n and row[claim] >= row[best]:
            pick.setdefault(claim, []).append((k, "number"))
            continue
        second = np.max(np.delete(row, best)) if n > 1 else -np.inf
        if row[best] - second >= margin:
            pick.setdefault(best, []).append((k, "content"))
        else:
            failed.append(number)
    pairs = {}
    for j, ks in pick.items():
        if len(ks) == 1:
            pairs[j] = ks[0]
        else:
            failed += [numbers[k] for k, _ in ks]
    return pairs, sorted(failed)
