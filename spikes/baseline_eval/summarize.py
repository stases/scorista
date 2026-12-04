"""Aggregate evaluate.py --table output (JSON lines), optionally joined with TEDn JSON lines, into markdown tables.

Usage:
  python -I summarize.py <eval.jsonl> [<tedn.jsonl>]

tedn.jsonl lines must carry tool, condition, sample and tedn. Aggregation per (tool, condition):
  outputs      inputs that produced readable MusicXML
  P/R/F1 (pd)  micro-averaged over all ground-truth notes of the condition; an input with no output contributes
               its ground-truth notes to recall and nothing to precision
  F1 (p)       same for pitch only
  exact meas.  ground-truth measures matched exactly / all ground-truth measures (no output: 0)
  bar dur ok   predicted measures with the correct bar length / all predicted measures
  TEDn         mean normalised TEDn over inputs with output (no output: 1.0)
  time         median wall seconds per input
"""
import json
import statistics
import sys
from collections import defaultdict


def main():
    rows = [json.loads(l) for l in open(sys.argv[1]) if l.strip()]
    tedn = {}
    if len(sys.argv) > 2:
        for l in open(sys.argv[2]):
            if l.strip():
                d = json.loads(l)
                tedn[(d["tool"], d["condition"], d["sample"])] = d.get("tedn")
    groups = defaultdict(list)
    for r in rows:
        groups[(r["tool"], r["condition"])].append(r)
    order = {"render": 0, "degraded": 1, "scan": 2}
    print("| Tool | Condition | Outputs | Notes P | Notes R | Notes F1 (pitch+dur) | F1 (pitch only) "
          "| Exact measures | Bar length ok | TEDn (lower better) | Median s/system |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for (tool, cond) in sorted(groups, key=lambda k: (k[0], order.get(k[1], 9))):
        g = groups[(tool, cond)]
        ok = [r for r in g if "error" not in r]
        tp = sum(r["tp_pd"] for r in ok)
        tpp = sum(r["tp_p"] for r in ok)
        npred = sum(r["pred_notes_mapped"] for r in ok)
        ngt = sum(r["gt_notes"] for r in ok)
        # inputs without output still count their GT notes / measures
        gt_missing = sum(r.get("gt_notes_fallback", 0) for r in g if "error" in r)
        ngt_all = ngt + gt_missing
        P = tp / npred if npred else 0
        R = tp / ngt_all if ngt_all else 0
        F = 2 * P * R / (P + R) if P + R else 0
        Pp = tpp / npred if npred else 0
        Rp = tpp / ngt_all if ngt_all else 0
        Fp = 2 * Pp * Rp / (Pp + Rp) if Pp + Rp else 0
        gm = sum(r["gt_measures"] for r in ok) + sum(r.get("gt_measures_fallback", 0) for r in g if "error" in r)
        ex = sum(round(r["exact_measures"] * r["gt_measures"]) for r in ok)
        pm = sum(r["pred_measures"] for r in ok)
        dk = sum(round((r["dur_ok"] or 0) * r["pred_measures"]) for r in ok)
        tv = [tedn.get((tool, cond, r["sample"])) for r in g]
        tv = [1.0 if (v is None or "error" in r) else min(v, 1.0) for v, r in zip(tv, g)] if tedn else []
        secs = [r["seconds"] for r in g if r.get("seconds") is not None]
        print(f"| {tool} | {cond} | {len(ok)}/{len(g)} | {P:.2f} | {R:.2f} | {F:.2f} | {Fp:.2f} | "
              f"{ex}/{gm} ({ex / gm:.0%}) | {dk}/{pm} ({(dk / pm if pm else 0):.0%}) | "
              f"{(statistics.mean(tv) if tv else float('nan')):.2f} | "
              f"{(statistics.median(secs) if secs else float('nan')):.0f} |")


if __name__ == "__main__":
    main()
