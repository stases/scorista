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

from scorista.pipeline.line_tracks import robust_fit, tracked_staves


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
    staves, space, thick, n_lines = tracked_staves(gray)
    for st in staves:
        staff_shape(st, space)
    nan = float("nan")
    skews = [st["skew_deg"] for st in staves]
    bends = [st["bend_px"] for st in staves]
    sp = float(np.median([st["space"] for st in staves])) if staves else nan
    stats = {
        "n_lines": n_lines,
        "n_staves": len(staves),
        "lines_outside_staves": n_lines - 5 * len(staves),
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
