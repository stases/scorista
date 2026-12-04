"""Print markdown tables from score.py output (and the --edges output).

usage: python -I tables.py <score.json> <edges.json>
"""
import json, sys

ORDER = ["classical|baseline", "haiku-5-5|measures", "haiku-5-5|barlines", "haiku-5-5|measures_nodims",
         "haiku-5-5|measures-effortmax", "haiku-5-5|crop", "sonnet-5-5|measures", "sonnet-5-5|barlines",
         "sonnet-5-5|measures_nodims", "sonnet-5-5|measures-effortmax", "sonnet-5-5|crop"]


def f(v, d=2):
    return f"{v:.{d}f}" if isinstance(v, float) else str(v)


def main(sp, ep):
    S = json.load(open(sp)); E = json.load(open(ep))
    methods = [m for m in ORDER if m in S]
    for g in ["all", "clean", "degraded", "dense", "sparse", "layout: single staff", "layout: piano",
              "layout: song (3 staves)", "layout: quartet/chorale (4)"]:
        print(f"\n#### {g}\n")
        print("| method | GT | pred | P@.5 | R@.5 | P@.75 | R@.75 | mIoU | missed | invented | systems w/ right count |")
        print("|---|---|---|---|---|---|---|---|---|---|---|")
        for m in methods:
            r = S[m].get(g)
            if r:
                print(f"| {m} | {r['n_gt']} | {r['n_pred']} | {f(r['P@50'])} | {f(r['R@50'])} | {f(r['P@75'])} | {f(r['R@75'])} | "
                      f"{f(r['mIoU(matched@.5)'])} | {r['missed@.5']} | {r['invented@.5']} | {r['count_ok_systems']} |")
    print("\n#### systems\n")
    print("| method | sys R@.5 | sys R@.75 | sys P@.75 | sys mIoU | pages with right #systems | pages with right total #measures |")
    print("|---|---|---|---|---|---|---|")
    for m in methods:
        r = S[m]["all"]
        print(f"| {m} | {f(r['sys_R@50'])} | {f(r['sys_R@75'])} | {f(r['sys_P@75'])} | {f(r['sys_mIoU'])} | {r['pages_sys_count_ok']} | {r['pages_total_ok']} |")
    print("\n#### edges (matched measures, IoU>0.2)\n")
    print("| method | edges | |dx| median | |dx| p90 | dx<=5px | dx<=10px | |dy| median | |dy| p90 | dy<=5px |")
    print("|---|---|---|---|---|---|---|---|---|")
    for m in methods:
        if m in E:
            r = E[m]
            print(f"| {m} | {r['n_edges']} | {f(r['dx_median'],1)} | {f(r['dx_p90'],1)} | {f(r['dx<=5px'])} | {f(r['dx<=10px'])} | {f(r['dy_median'],1)} | {f(r['dy_p90'],1)} | {f(r['dy<=5px'])} |")
    print("\n#### affine drift\n")
    print("| method | ax | bx | ay | by | x signed mean | y signed mean | R@.75 before | R@.75 global affine (LOO) | R@.75 per-page oracle affine | mIoU before / LOO / oracle |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for m in methods:
        r = S[m]
        if "affine_global" in r:
            a = r["affine_global"]; e = r["edge_err_px"]
            print(f"| {m} | {f(a['ax'],3)} | {f(a['bx'],1)} | {f(a['ay'],3)} | {f(a['by'],1)} | {f(e['x_mean_signed'],1)} | {f(e['y_mean_signed'],1)} | "
                  f"{f(r['all']['R@75'])} | {f(r['after_global_affine_LOO']['R@75'])} | {f(r['after_perpage_oracle_affine']['R@75'])} | "
                  f"{f(r['all']['mIoU(matched@.5)'])} / {f(r['after_global_affine_LOO']['mIoU(matched@.5)'])} / {f(r['after_perpage_oracle_affine']['mIoU(matched@.5)'])} |")
    print("\n#### consistency (run 1 vs run 2)\n")
    print("| method | pages | identical per-system counts | mean IoU r1-r2 | boxes agreeing at IoU>=.75 |")
    print("|---|---|---|---|---|")
    for m in methods:
        c = S[m].get("consistency")
        if c:
            print(f"| {m} | {c['pages']} | {c['identical_system_counts']}/{c['pages']} | {f(c['mean_mIoU_r1_r2'])} | {f(c['mean_frac_matched@.75'])} |")
    print("\n#### cost / latency per call\n")
    print("| method | calls | parse fails | wall s median | wall s p90 | input tok | output tok | of which thinking | CLI-reported $ | list $ no cache |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for m in methods:
        c = S[m].get("cost")
        if c:
            print(f"| {m} | {c['n_calls']} | {c['parse_fail']} | {f(c['wall_s_median'],1)} | {f(c['wall_s_p90'],1)} | {c['in_tok_mean']:.0f} | {c['out_tok_mean']:.0f} | "
                  f"{c['thinking_tok_mean']:.0f} | {c['cli_cost_usd_mean']:.4f} | {c['list_cost_usd_mean_nocache']:.4f} |")


if __name__ == "__main__":
    main(*sys.argv[1:])
