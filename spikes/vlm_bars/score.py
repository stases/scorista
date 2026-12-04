"""Score predicted measure/system boxes against ground truth.

usage: python -I score.py <pages_dir> <runs_dir> <baseline_dir> <out_json>
Predictions: VLM run records (runs/*.json with a "pred" field) and baseline outputs (base/*.json).
"""
import glob, json, os, sys
from collections import defaultdict
import numpy as np
from scipy.optimize import linear_sum_assignment

DENSE = {"S1_foster", "P1_joplin", "Q1_beethoven", "V2_dichterliebe"}  # >= 6 measures per system
LAYOUT = {"S1": "single staff", "P1": "piano", "P2": "piano", "V1": "song (3 staves)", "V2": "song (3 staves)",
          "Q1": "quartet/chorale (4)", "Q2": "quartet/chorale (4)", "C1": "quartet/chorale (4)"}


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def match(pred, gt):
    """Hungarian matching on IoU; returns list of (pi, gi, iou)."""
    if not pred or not gt:
        return []
    M = np.array([[iou(p, g) for g in gt] for p in pred])
    r, c = linear_sum_assignment(-M)
    return [(i, j, M[i, j]) for i, j in zip(r, c) if M[i, j] > 0]


def valid_box(b):
    return isinstance(b, (list, tuple)) and len(b) == 4 and all(isinstance(v, (int, float)) for v in b) and b[2] > b[0] and b[3] > b[1]


def normalise(pred):
    """Return (systems: list of {box, measures}) from either prompt format."""
    out = []
    if not isinstance(pred, dict):
        return out
    for s in pred.get("systems", []) or []:
        if not isinstance(s, dict):
            continue
        box = s.get("box")
        if not valid_box(box):
            box = None
        meas = []
        if "measures" in s:
            meas = [m for m in s["measures"] or [] if valid_box(m)]
        elif "barlines_x" in s and box:
            xs = sorted(x for x in s["barlines_x"] if isinstance(x, (int, float)))
            edges = [box[0]] + [x for x in xs if x > box[0] + 3]
            meas = [[edges[i], box[1], edges[i + 1], box[3]] for i in range(len(edges) - 1)]
        if box is None and meas:
            mb = np.array(meas); box = [mb[:, 0].min(), mb[:, 1].min(), mb[:, 2].max(), mb[:, 3].max()]
        if box:
            out.append({"box": [float(v) for v in box], "measures": [[float(v) for v in m] for m in meas]})
    return out


def score_page(gt, systems):
    gm = [m["box"] for s in gt["systems"] for m in s["measures"]]
    pm = [m for s in systems for m in s["measures"]]
    mt = match(pm, gm)
    r = {"n_gt": len(gm), "n_pred": len(pm)}
    for th in (0.5, 0.75):
        tp = sum(1 for _, _, v in mt if v >= th)
        r[f"tp{int(th*100)}"] = tp
    r["ious50"] = [v for _, _, v in mt if v >= 0.5]
    r["pairs"] = [(pm[i], gm[j]) for i, j, v in mt if v >= 0.2]
    # systems
    gs = [s["box"] for s in gt["systems"]]
    ps = [s["box"] for s in systems]
    ms = match(ps, gs)
    r["sys_n_gt"], r["sys_n_pred"] = len(gs), len(ps)
    r["sys_tp50"] = sum(1 for *_, v in ms if v >= 0.5)
    r["sys_tp75"] = sum(1 for *_, v in ms if v >= 0.75)
    r["sys_ious"] = [v for *_, v in ms]
    r["sys_count_ok"] = int(len(ps) == len(gs))
    # measure count per system: compare counts for matched systems; unmatched GT systems count as wrong
    gi2p = {j: i for i, j, v in ms if v >= 0.3}
    ok = 0
    for j, s in enumerate(gt["systems"]):
        if j in gi2p and len(systems[gi2p[j]]["measures"]) == len(s["measures"]):
            ok += 1
    r["count_ok"] = ok
    r["page_count_ok"] = int(len(pm) == len(gm))
    return r


def agg(rs):
    tot = lambda k: sum(r[k] for r in rs)
    ng, npd = tot("n_gt"), tot("n_pred")
    out = {}
    for th in (50, 75):
        tp = tot(f"tp{th}")
        out[f"P@{th}"] = tp / npd if npd else 0.0
        out[f"R@{th}"] = tp / ng if ng else 0.0
    ious = [v for r in rs for v in r["ious50"]]
    out["mIoU(matched@.5)"] = float(np.mean(ious)) if ious else float("nan")
    out["missed@.5"] = ng - tot("tp50")
    out["invented@.5"] = npd - tot("tp50")
    out["n_gt"], out["n_pred"] = ng, npd
    out["sys_R@75"] = tot("sys_tp75") / tot("sys_n_gt")
    out["sys_P@75"] = tot("sys_tp75") / max(tot("sys_n_pred"), 1)
    out["sys_R@50"] = tot("sys_tp50") / tot("sys_n_gt")
    out["sys_mIoU"] = float(np.mean([v for r in rs for v in r["sys_ious"]])) if any(r["sys_ious"] for r in rs) else 0.0
    out["pages_sys_count_ok"] = f'{tot("sys_count_ok")}/{len(rs)}'
    out["count_ok_systems"] = f'{tot("count_ok")}/{tot("sys_n_gt")}'
    out["count_ok_frac"] = tot("count_ok") / tot("sys_n_gt")
    out["pages_total_ok"] = f'{tot("page_count_ok")}/{len(rs)}'
    return out


def fit_affine(pairs):
    """Separable scale+offset per axis (x' = ax*x + bx, y' = ay*y + by) by least squares."""
    P = np.array([p for p, _ in pairs]); G = np.array([g for _, g in pairs])
    px = np.concatenate([P[:, 0], P[:, 2]]); gx = np.concatenate([G[:, 0], G[:, 2]])
    py = np.concatenate([P[:, 1], P[:, 3]]); gy = np.concatenate([G[:, 1], G[:, 3]])
    ax, bx = np.polyfit(px, gx, 1); ay, by = np.polyfit(py, gy, 1)
    return ax, bx, ay, by


def apply_affine(systems, A):
    ax, bx, ay, by = A
    f = lambda b: [ax * b[0] + bx, ay * b[1] + by, ax * b[2] + bx, ay * b[3] + by]
    return [{"box": f(s["box"]), "measures": [f(m) for m in s["measures"]]} for s in systems]


def main(pages, runs, base, outp):
    gts = {os.path.basename(f)[:-5]: json.load(open(f)) for f in glob.glob(os.path.join(pages, "*.json"))}
    preds = defaultdict(dict)   # method -> page -> list of (tag, systems, rec)
    for f in sorted(glob.glob(os.path.join(runs, "*__*__*__*.json"))):
        rec = json.load(open(f))
        model, prompt, page, tag = os.path.basename(f)[:-5].split("__")
        preds[f"{model}|{prompt}"].setdefault(page, []).append((tag, normalise(rec.get("pred")), rec))
    for f in glob.glob(os.path.join(base, "*.json")):
        preds["classical|baseline"][os.path.basename(f)[:-5]] = [("r1", normalise(json.load(open(f))), None)]

    results = {}
    for method, pages_ in sorted(preds.items()):
        per = {}
        for page, runs_ in pages_.items():
            for tag, systems, rec in runs_:
                per[(page, tag)] = (score_page(gts[page], systems), systems, rec)
        R = {}
        groups = {
            "all": lambda p: True,
            "clean": lambda p: p.endswith("_clean"), "degraded": lambda p: p.endswith("_degraded"),
            "dense": lambda p: p.rsplit("_", 1)[0] in DENSE, "sparse": lambda p: p.rsplit("_", 1)[0] not in DENSE,
        }
        for lay in sorted(set(LAYOUT.values())):
            groups["layout: " + lay] = (lambda L: (lambda p: LAYOUT[p[:2]] == L))(lay)
        for g, fn in groups.items():
            rs = [v[0] for (p, t), v in per.items() if fn(p)]
            if rs:
                R[g] = agg(rs)
        # per-page table (first run)
        R["per_page"] = {f"{p}|{t}": {k: v for k, v in agg([s]).items()} for (p, t), (s, _, _) in per.items()}
        # affine drift: global fit across all pages for this method (leave-one-page-out), and per-page oracle
        pairs_by_page = defaultdict(list)
        for (p, t), (s, _, _) in per.items():
            pairs_by_page[p] += s["pairs"]
        allpairs = [x for v in pairs_by_page.values() for x in v]
        if len(allpairs) >= 4:
            R["affine_global"] = dict(zip(["ax", "bx", "ay", "by"], map(float, fit_affine(allpairs))))
            loo, oracle = [], []
            for (p, t), (s, systems, _) in per.items():
                others = [x for q, v in pairs_by_page.items() if q != p for x in v]
                if len(others) >= 4:
                    loo.append(score_page(gts[p], apply_affine(systems, fit_affine(others))))
                if len(s["pairs"]) >= 3:
                    oracle.append(score_page(gts[p], apply_affine(systems, fit_affine(s["pairs"]))))
                else:
                    oracle.append(s)
            R["after_global_affine_LOO"] = agg(loo) if loo else None
            R["after_perpage_oracle_affine"] = agg(oracle)
            # residuals in px of matched edges (x only), before correction
            P = np.array([a for a, _ in allpairs]); G = np.array([b for _, b in allpairs])
            R["edge_err_px"] = {"x_mean_signed": float(np.mean(np.r_[P[:, 0] - G[:, 0], P[:, 2] - G[:, 2]])),
                                "x_median_abs": float(np.median(np.abs(np.r_[P[:, 0] - G[:, 0], P[:, 2] - G[:, 2]]))),
                                "y_mean_signed": float(np.mean(np.r_[P[:, 1] - G[:, 1], P[:, 3] - G[:, 3]])),
                                "y_median_abs": float(np.median(np.abs(np.r_[P[:, 1] - G[:, 1], P[:, 3] - G[:, 3]])))}
        # consistency r1 vs r2
        cons = []
        for page, runs_ in pages_.items():
            d = {t: s for t, s, _ in runs_}
            if "r1" in d and "r2" in d:
                a = [m for s in d["r1"] for m in s["measures"]]; b = [m for s in d["r2"] for m in s["measures"]]
                mt = match(a, b)
                ca = [len(s["measures"]) for s in d["r1"]]; cb = [len(s["measures"]) for s in d["r2"]]
                cons.append({"page": page, "same_counts": ca == cb, "n1": len(a), "n2": len(b),
                             "mIoU_r1_r2": float(np.mean([v for *_, v in mt])) if mt else 0.0,
                             "frac_matched@.75": sum(v >= .75 for *_, v in mt) / max(len(a), len(b), 1)})
        if cons:
            R["consistency"] = {"pages": len(cons), "identical_system_counts": sum(c["same_counts"] for c in cons),
                                "mean_mIoU_r1_r2": float(np.mean([c["mIoU_r1_r2"] for c in cons])),
                                "mean_frac_matched@.75": float(np.mean([c["frac_matched@.75"] for c in cons]))}
        # latency / cost
        recs = [rec for (p, t), (_, _, rec) in per.items() if rec]
        if recs:
            def toks(rec):
                u = rec["usage"] or {}
                return (u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0),
                        u.get("output_tokens", 0), (u.get("output_tokens_details") or {}).get("thinking_tokens", 0))
            T = np.array([toks(r) for r in recs], float)
            price = {"haiku-5-5": (0.10, 0.50), "sonnet-5-5": (2.0, 10.0)}[method.split("|")[0]]
            R["cost"] = {"n_calls": len(recs), "parse_fail": sum(r["pred"] is None for r in recs),
                         "wall_s_median": float(np.median([r["wall_s"] for r in recs])),
                         "wall_s_p90": float(np.percentile([r["wall_s"] for r in recs], 90)),
                         "api_s_median": float(np.median([(r["duration_api_ms"] or 0) / 1000 for r in recs])),
                         "in_tok_mean": float(T[:, 0].mean()), "out_tok_mean": float(T[:, 1].mean()),
                         "thinking_tok_mean": float(T[:, 2].mean()),
                         "cli_cost_usd_mean": float(np.mean([r["cost_usd"] or 0 for r in recs])),
                         "list_cost_usd_mean_nocache": float(np.mean(T[:, 0] * price[0] / 1e6 + T[:, 1] * price[1] / 1e6))}
        results[method] = R
    json.dump(results, open(outp, "w"), indent=1, default=float)
    # compact console table
    keys = ["P@50", "R@50", "P@75", "R@75", "mIoU(matched@.5)", "missed@.5", "invented@.5", "count_ok_systems", "sys_R@75"]
    for method, R in results.items():
        for g in ["all", "clean", "degraded", "dense", "sparse"]:
            if g in R:
                print(f"{method:32s} {g:9s} " + " ".join(f"{k}={R[g][k]:.2f}" if isinstance(R[g][k], float) else f"{k}={R[g][k]}" for k in keys))


if __name__ == "__main__" and len(sys.argv) == 5:
    main(*sys.argv[1:])


def x_breakdown(pages, runs, base):
    """Separate horizontal (barline) accuracy from vertical extent: for Hungarian-matched measures
    (IoU>0.2), report |dx| of left/right edges and |dy| of top/bottom edges, in pixels."""
    gts = {os.path.basename(f)[:-5]: json.load(open(f)) for f in glob.glob(os.path.join(pages, "*.json"))}
    srcs = defaultdict(list)
    for f in sorted(glob.glob(os.path.join(runs, "*__*__*__*.json"))):
        model, prompt, page, tag = os.path.basename(f)[:-5].split("__")
        srcs[f"{model}|{prompt}"].append((page, normalise(json.load(open(f)).get("pred"))))
    for f in glob.glob(os.path.join(base, "*.json")):
        srcs["classical|baseline"].append((os.path.basename(f)[:-5], normalise(json.load(open(f)))))
    out = {}
    for m, lst in sorted(srcs.items()):
        dx, dy, dsy = [], [], []
        for page, systems in lst:
            gm = [g["box"] for s in gts[page]["systems"] for g in s["measures"]]
            pm = [p for s in systems for p in s["measures"]]
            for i, j, v in match(pm, gm):
                if v > 0.2:
                    dx += [abs(pm[i][0] - gm[j][0]), abs(pm[i][2] - gm[j][2])]
                    dy += [abs(pm[i][1] - gm[j][1]), abs(pm[i][3] - gm[j][3])]
        dx, dy = np.array(dx), np.array(dy)
        out[m] = {"n_edges": len(dx), "dx_median": float(np.median(dx)), "dx_p90": float(np.percentile(dx, 90)),
                  "dx<=5px": float((dx <= 5).mean()), "dx<=10px": float((dx <= 10).mean()),
                  "dy_median": float(np.median(dy)), "dy_p90": float(np.percentile(dy, 90)), "dy<=5px": float((dy <= 5).mean())}
    return out


if __name__ == "__main__" and len(sys.argv) > 5 and sys.argv[5] == "--edges":
    print(json.dumps(x_breakdown(*sys.argv[1:4]), indent=1))
