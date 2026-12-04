"""Cut one crop per system, using the classical detector's system boxes (+ margin).

usage: python -I crop_systems.py <pages_dir> <baseline_dir> <out_dir>
"""
import glob, json, os, sys
from PIL import Image

MARGIN_Y, MARGIN_X = 40, 10


def main(pages, base, out):
    os.makedirs(out, exist_ok=True)
    for f in sorted(glob.glob(os.path.join(base, "*.json"))):
        page = os.path.basename(f)[:-5]
        im = Image.open(os.path.join(pages, page + ".png"))
        for k, s in enumerate(json.load(open(f))["systems"]):
            x0, y0, x1, y1 = s["box"]
            c = [max(0, int(x0) - MARGIN_X), max(0, int(y0) - MARGIN_Y), min(im.width, int(x1) + MARGIN_X), min(im.height, int(y1) + MARGIN_Y)]
            im.crop(c).save(os.path.join(out, f"{page}__s{k}.png"))
            json.dump({"page": page, "k": k, "crop": c, "sys_box": s["box"]}, open(os.path.join(out, f"{page}__s{k}.json"), "w"))


if __name__ == "__main__":
    main(*sys.argv[1:])
