"""The comparison table of scripts/scan_look: real scans against render variants.

Reads <derived>/real_full.npy, real_low.npy and render_<variant>.npy (written by measure.py)
and prints Markdown. Pooled samples are given as median [10th-90th percentile]; per-page
numbers as median [min-max] over pages.

    python table.py DERIVED_DIR
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import realguard  # noqa: E402

MANIFEST = realguard.manifest(Path(os.environ["SCORISTA_DATA"]))

FULL = [
    ("real_full", "real Haydn", "Haydn"),
    ("real_full", "real Dvořák", "Dvorak"),
    ("real_full", "real"),
    ("render_clean", "clean"),
    ("render_heavy", "renderer only"),
    ("render_scan_full", "old scan_full"),
    ("render_engraved_full", "damage only"),
    ("render_heavy_engraved_full", "new: both"),
]
LOW = [
    ("real_low", "real (LEGATO)"),
    ("render_clean_downscale", "clean"),
    ("render_heavy_downscale", "renderer only"),
    ("render_scan_low", "old scan_low"),
    ("render_engraved_low", "damage only"),
    ("render_heavy_engraved_low", "new: both"),
]
POOLED = [  # key, label, scale
    ("line", "staff-line thickness (sp)", 1),
    ("stem", "stem thickness (sp)", 1),
    ("barline", "barline thickness (sp)", 1),
    ("beam", "beam thickness (sp)", 1),
    ("beam_gap", "gap between beams (sp)", 1),
    ("head_w", "filled notehead width (sp)", 1),
    ("head_h", "filled notehead height (sp)", 1),
    ("bend", "bend per staff (sp)", 1),
    ("curve", "slur and tie thickness, middle (sp)", 1),
    ("curve_end", "slur and tie thickness, ends (sp)", 1),
    ("curve_ratio", "slur middle over staff-line thickness", 1),
    ("line_variation", "staff-line thickness variation along a line (%)", 100),
    ("speck_area", "speck area (sp^2 x 1000)", 1000),
    ("hole_area", "hole area (sp^2 x 1000)", 1000),
]
PER_PAGE = [
    ("staff_space_px", "staff space (px)", 1),
    ("black_staff", "black share in staff bands (%)", 100),
    ("black_page", "black share of page (%)", 100),
    ("ragged_px", "edge raggedness, rms (px)", 1),
    ("ragged", "edge raggedness, rms (sp x 100)", 100),
    ("beam_fused", "beam runs merged with a staff line at an edge (%)", 100),
    ("specks_per_1000", "specks per 1000 sp^2 of page", 1),
    ("holes_per_1000_ink", "holes per 1000 sp^2 of ink", 1),
    ("counters_per_head", "small counters (flat holes etc.) per filled notehead", 1),
    ("line_breaks_per_100", "staff-line breaks per 100 sp of line", 1),
    ("skew_deg", "skew per page (deg)", 1),
    ("fan_deg", "spread of staff angles per page (deg)", 1),
]
LOW_PER_PAGE = [
    ("staff_space_px", "staff space (px)", 1),
    ("pure_white", "pure white pixels (%)", 100),
    ("pure_black", "pure black pixels (%)", 100),
    ("grey_of_nonwhite", "grey among non-white pixels (%)", 100),
    ("dark_staff", "mean darkness in staff bands (%)", 100),
]
LOW_POOLED = [("line_ink", "staff-line ink width (sp)", 1)]


def page_value(r, key):
    v = r.get(key)
    if v is None:
        return np.nan
    if key in ("ragged_px", "ragged"):
        # residuals beyond 0.15 staff spaces are symbols touching the line, not its edge
        limit = 0.15 * (r["staff_space_px"] if key == "ragged_px" else 1)
        v = np.asarray(v)
        v = v[np.abs(v) <= limit]
        return float(np.sqrt(np.mean(v**2))) if len(v) else np.nan
    if key == "beam_fused":
        return float(np.mean(v)) if len(v) else np.nan
    return float(v)


def fmt(x, digits=2):
    return "-" if not np.isfinite(x) else f"{x:.{digits}f}"


def pooled(results, key, scale):
    v = [np.asarray(r[key]) for r in results if key in r and np.size(r[key])]
    if not v:
        return "-"
    v = np.concatenate(v) * scale
    p = np.percentile(v, [10, 50, 90])
    return f"{fmt(p[1])} [{fmt(p[0])}-{fmt(p[2])}]"


def per_page(results, key, scale):
    v = np.array([page_value(r, key) for r in results]) * scale
    v = v[np.isfinite(v)]
    if not len(v):
        return "-"
    return f"{fmt(np.median(v))} [{fmt(v.min())}-{fmt(v.max())}]"


BASE = {  # damaged variant -> the undamaged render it was made from
    "render_scan_full": "render_clean",
    "render_engraved_full": "render_clean",
    "render_heavy_engraved_full": "render_heavy",
}


def survival(derived, stem):
    """Counters on the damaged pages over counters on the same pages before damage."""
    if stem not in BASE or not (derived / f"{BASE[stem]}.npy").exists():
        return "-"
    damaged = np.load(derived / f"{stem}.npy", allow_pickle=True).item()
    base = {
        Path(p).name: r
        for p, r in np.load(derived / f"{BASE[stem]}.npy", allow_pickle=True).item().items()
    }
    pairs = [
        (r["counters"], base[Path(p).name]["counters"])
        for p, r in damaged.items()
        if "counters" in r and "counters" in base.get(Path(p).name, {})
    ]
    total = sum(b for _, b in pairs)
    return f"{100 * sum(a for a, _ in pairs) / total:.0f}% of {total}" if total else "-"


def table(derived, columns, rows_pooled, rows_page, title):
    loaded = []
    for stem, label, *part in columns:
        path = derived / f"{stem}.npy"
        if path.exists():
            data = np.load(path, allow_pickle=True).item()
            if stem.startswith("real"):  # a stale cache naming other pages is refused
                realguard.check_cache(data.keys(), MANIFEST)
            res = [r for p, r in data.items() if r.get("n_staves") and all(s in p for s in part)]
            loaded.append((stem, label, res))
    print(f"\n### {title}\n")
    print("| quantity | " + " | ".join(f"{lab} ({len(r)} p.)" for _, lab, r in loaded) + " |")
    print("|---" * (len(loaded) + 1) + "|")
    for key, label, scale in rows_page:
        print(f"| {label} | " + " | ".join(per_page(r, key, scale) for *_, r in loaded) + " |")
    for key, label, scale in rows_pooled:
        print(f"| {label} | " + " | ".join(pooled(r, key, scale) for *_, r in loaded) + " |")
    if rows_page is PER_PAGE:
        cells = " | ".join(survival(derived, stem) for stem, *_ in loaded)
        print(f"| small counters kept after damage (same pages) | {cells} |")


def main():
    derived = Path(sys.argv[1])
    table(derived, FULL, POOLED, PER_PAGE, "Bilevel pages at 29-34 px per staff space")
    table(derived, LOW, LOW_POOLED, LOW_PER_PAGE, "Grey pages at about 7 px per staff space")


if __name__ == "__main__":
    main()
