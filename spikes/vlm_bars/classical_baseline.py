"""Classical baseline: deskew, horizontal projection -> staff lines -> staves -> systems,
then per-staff vertical ink runs -> barlines -> system-spanning measure boxes.

usage: python -I classical_baseline.py <page.png> <out.json>
Output format matches the VLM predictions: {"systems": [{"box", "n_staves", "measures": [...]}]}
"""
import json, math, sys
import numpy as np
from PIL import Image
from scipy import ndimage


def otsu(g):
    hist = np.bincount(g.ravel(), minlength=256).astype(float)
    p = hist / hist.sum()
    w = np.cumsum(p); mu = np.cumsum(p * np.arange(256)); mt = mu[-1]
    sb = (mt * w - mu) ** 2 / (w * (1 - w) + 1e-12)
    return int(np.argmax(sb))


def skew_angle(ink):
    """Angle (deg) that maximises the sharpness of the horizontal projection."""
    small = ink[::2, ::2].astype(np.uint8)
    best, best_a = -1, 0.0
    for a in np.arange(-3, 3.01, 0.1):
        r = ndimage.rotate(small, a, reshape=False, order=0)
        s = np.sum(np.diff(r.sum(1).astype(float)) ** 2)
        if s > best:
            best, best_a = s, a
    return best_a


def runs(mask):
    """Start/end indices (inclusive) of True runs in a 1D mask."""
    d = np.diff(np.concatenate([[0], mask.astype(int), [0]]))
    return list(zip(np.where(d == 1)[0], np.where(d == -1)[0] - 1))


def detect(D, ink):
    """D: darkness in [0,1] (deskewed), ink: binary mask. Returns staves with barline candidates."""
    H, W = ink.shape
    p = D.sum(1)
    prof = p + np.concatenate([p[1:], [0]])       # 2-row window: anti-aliased lines split over 2 rows
    t = 0.4 * np.percentile(prof, 99.5)
    # staff lines = local maxima of the row profile (robust to blur merging neighbouring rows)
    mx = ndimage.maximum_filter1d(prof, 5)
    lines = [(y, y, y + 1, prof[y]) for y in np.where((prof == mx) & (prof > t))[0]]
    if lines:   # drop beams / ledger rows: much weaker than a typical full-width staff line
        ref = np.median([l[3] for l in lines])
        lines = [l for l in lines if l[3] > 0.65 * ref]

    # a staff = 5 peaks at uniform spacing; intermediate weak peaks (beams) may be skipped
    ys = np.array([l[0] for l in lines]); st_ = np.array([l[3] for l in lines])
    staves, used_until = [], -1
    for i, y in enumerate(ys):
        if y <= used_until:
            continue
        best = None
        for j in range(i + 1, len(ys)):
            sp = ys[j] - y
            if sp < 6:
                continue
            if sp > 25:
                break
            idx = [i, j]
            for k in (2, 3, 4):
                d = np.abs(ys - (y + k * sp))
                m = int(np.argmin(d))
                if d[m] > 2:
                    break
                idx.append(m)
            if len(idx) == 5:
                strength = st_[idx].min()
                if best is None or strength > best[0]:
                    best = (strength, idx, sp)
        if best and best[0] > 0.5 * st_[best[1]].max():
            idx = best[1]
            staves.append((int(ys[idx[0]]), int(ys[idx[-1]]) + 1, float(np.diff(ys[idx]).mean())))
            used_until = ys[idx[-1]] + 2
    out = []
    for top, bot, sp in staves:
        band = ink[top:bot + 1]
        cols = band.sum(0)
        xs = np.where(ink[top:top + 3].any(0) & ink[bot - 2:bot + 1].any(0))[0]
        x0, x1 = int(np.percentile(xs, 0.5)), int(np.percentile(xs, 99.5))
        h = bot - top + 1
        cand = cols >= 0.9 * h
        # barline columns: full-height thin run with little ink a few px left and right (rules out stems by noteheads)
        bars = []
        for a, b in runs(cand):
            if b - a > 8:
                continue
            l = cols[max(a - 6, 0):max(a - 3, 1)].mean() if a > 3 else 0
            r = cols[b + 3:b + 6].mean() if b + 6 < W else 0
            if min(l, r) < 0.45 * h:
                bars.append((a + b) / 2)
        out.append({"top": int(top), "bot": int(bot), "x0": x0, "x1": x1, "sp": sp, "bars": bars})
    return out


def group_systems(ink, staves):
    """Consecutive staves belong to one system if a vertical line at their left end joins them."""
    systems = []
    for st in staves:
        if systems:
            prev = systems[-1][-1]
            x0 = min(prev["x0"], st["x0"])
            lefts = range(x0 - 6, x0 + 7)
            joined = False
            for xl in lefts:
                xi = int(round(xl))
                gap = ink[prev["bot"]:st["top"], max(xi - 1, 0):xi + 2]
                if gap.size and gap.any(1).mean() > 0.9:
                    joined = True
            if joined:
                systems[-1].append(st)
                continue
        systems.append([st])
    return systems


def merge(xs, tol):
    xs = sorted(xs)
    out = []
    for x in xs:
        if out and x - out[-1][-1] <= tol:
            out[-1].append(x)
        else:
            out.append([x])
    return [max(g) for g in out]  # right-most line of a double/repeat barline


def main(png, outp):
    im = np.asarray(Image.open(png).convert("L")).astype(float)
    bg = ndimage.uniform_filter(ndimage.maximum_filter(im, size=25), 25)   # local paper tone
    D = np.clip(1 - im / np.maximum(bg, 1), 0, 1)                           # darkness relative to paper
    D = np.clip((D - np.median(D)) / (1 - np.median(D)), 0, 1)              # paper -> 0
    ang = skew_angle(D > 0.4)
    H, W = D.shape
    D = ndimage.rotate(D, ang, reshape=False, order=1)
    ink = D > 0.4
    faint = D > 0.2
    mid = D > 0.3
    staves = detect(D, mid)
    res = {"systems": [], "skew_deg": float(ang)}
    th = math.radians(-ang)  # map back to the original image frame
    cx, cy = W / 2, H / 2

    def back(box):
        x0, y0, x1, y1 = box
        pts = []
        for x, y in [(x0, y0), (x1, y0), (x0, y1), (x1, y1)]:
            dx, dy = x - cx, y - cy
            pts.append((cx + dx * math.cos(th) + dy * math.sin(th), cy - dx * math.sin(th) + dy * math.cos(th)))
        return [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]

    for sys_ in group_systems(faint, staves):
        x0 = min(s["x0"] for s in sys_); x1 = max(s["x1"] for s in sys_)
        y0, y1 = sys_[0]["top"], sys_[-1]["bot"]
        sp = np.mean([s["sp"] for s in sys_])
        # a barline must be found in every staff of the system (within 3 px)
        cand = merge(sys_[0]["bars"], 1.6 * sp)
        for s in sys_[1:]:
            cand = [x for x in cand if any(abs(x - b) <= 3 for b in s["bars"])]
        cand = [x for x in cand if x > x0 + sp]  # drop the system-start line
        # a barline stops at the outer staff lines; stems of notes above/below the staff do not
        def clear(x):
            xi = int(round(x))
            above = ink[max(y0 - 6, 0):y0 - 2, xi - 1:xi + 2].any()
            below = ink[y1 + 3:y1 + 7, xi - 1:xi + 2].any()
            return not (above or below)
        def through_gap(x):   # piano-style barlines run through the gap between staves; stems do not
            xi = int(round(x))
            return any(mid[a["bot"]:b["top"], xi - 1:xi + 2].any(1).mean() > 0.95 for a, b in zip(sys_[:-1], sys_[1:]))
        cand = [x for x in cand if clear(x) or through_gap(x) or x1 - x < sp]
        if len(sys_) == 1:   # single staff: no cross-staff check, so demand an unbroken full-height line
            s0 = sys_[0]
            def full(x):
                xi = int(round(x))
                return mid[s0["top"]:s0["bot"] + 1, xi - 1:xi + 2].any(1).mean() > 0.97
            cand = [x for x in cand if full(x) or x1 - x < sp]
        if not cand or x1 - cand[-1] > 1.5 * sp:
            cand.append(x1)
        edges = [x0] + cand
        meas = [back([edges[i], y0, edges[i + 1], y1]) for i in range(len(edges) - 1) if edges[i + 1] - edges[i] > sp]
        res["systems"].append({"box": back([x0, y0, x1, y1]), "n_staves": len(sys_), "measures": meas})
    json.dump(res, open(outp, "w"))
    print(png.split("/")[-1], "skew", round(ang, 2), "systems", len(res["systems"]),
          "measures", sum(len(s["measures"]) for s in res["systems"]))


if __name__ == "__main__":
    main(*sys.argv[1:])
