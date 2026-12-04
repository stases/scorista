"""Turn per-system crop answers into page-level prediction records (same format as runs/*.json).

usage: python -I assemble_crops.py <crops_dir> <runs_crop_dir> <runs_dir>
"""
import glob, json, os, sys
from collections import defaultdict


def main(crops, rc, runs):
    acc = defaultdict(lambda: {"systems": {}, "cost": 0.0, "wall": [], "usage": []})
    for f in sorted(glob.glob(os.path.join(rc, "*__crop__*.json"))):
        model, _, rest = os.path.basename(f)[:-5].split("__", 2)
        page, k = rest.split("__s")
        meta = json.load(open(os.path.join(crops, f"{page}__s{k}.json")))
        rec = json.load(open(f))
        pred = rec.get("pred") or {}
        x0c = meta["crop"][0]
        box = meta["sys_box"]
        xs = [x + x0c for x in pred.get("barlines_x", []) if isinstance(x, (int, float))]
        a = acc[(model, page)]
        a["systems"][int(k)] = {"box": box, "n_staves": pred.get("n_staves"), "barlines_x": xs}
        a["cost"] += rec.get("cost_usd") or 0
        a["wall"].append(rec["wall_s"])
        a["usage"].append(rec.get("usage") or {})
    for (model, page), a in acc.items():
        systems = [a["systems"][k] for k in sorted(a["systems"])]
        u = {key: sum(x.get(key, 0) for x in a["usage"]) for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")}
        u["output_tokens_details"] = {"thinking_tokens": sum((x.get("output_tokens_details") or {}).get("thinking_tokens", 0) for x in a["usage"])}
        out = {"model": model, "prompt": "crop", "page": page, "pred": {"systems": systems}, "cost_usd": a["cost"],
               "wall_s": sum(a["wall"]), "wall_s_parallel": max(a["wall"]), "duration_api_ms": None, "usage": u,
               "n_calls": len(a["wall"])}
        json.dump(out, open(os.path.join(runs, f"{model}__crop__{page}__r1.json"), "w"), indent=1)


if __name__ == "__main__":
    main(*sys.argv[1:])
