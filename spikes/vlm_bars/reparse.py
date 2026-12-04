"""Re-parse stored replies with the current parse_json (records written before the parser fix)."""
import glob, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from query_vlm import parse_json

n = 0
for d in sys.argv[1:]:
    for f in glob.glob(os.path.join(d, "*.json")):
        r = json.load(open(f))
        if "text" not in r:
            continue
        p = parse_json(r["text"])
        if p != r.get("pred"):
            n += 1
            print("changed:", os.path.basename(f), "| old ok:", r.get("pred") is not None)
            r["pred"] = p
            json.dump(r, open(f, "w"), indent=1)
print("changed", n)
