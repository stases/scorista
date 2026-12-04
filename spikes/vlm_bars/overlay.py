"""Draw ground truth and (optionally) predicted measure boxes over a page.

usage: python -I overlay.py <page.png> <gt.json> <out.png> [pred.json] [label]
GT measures: thin red outlines.  Predicted measures: translucent fills alternating magenta/cyan,
so neighbouring predicted boxes and their offsets against the red GT are easy to see.
"""
import json, os, sys
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from score import normalise  # noqa: E402


def main(png, gtp, out, predp=None, label=None):
    im = Image.open(png).convert("RGBA")
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    gt = json.load(open(gtp))
    if predp:
        pred = json.load(open(predp))
        pred = pred.get("pred", pred) or {}
        for s in normalise(pred):
            for i, b in enumerate(s["measures"]):
                col = (255, 0, 255, 70) if i % 2 == 0 else (0, 200, 255, 70)
                d.rectangle(b, fill=col, outline=col[:3] + (255,), width=2)
    for s in gt["systems"]:
        for m in s["measures"]:
            d.rectangle(m["box"], outline=(230, 0, 0, 255), width=2)
    if label:
        font = ImageFont.load_default(size=22)
        w = d.textlength(label, font=font)
        d.rectangle([0, 0, w + 16, 34], fill=(255, 255, 255, 235))
        d.text((8, 6), label, fill=(0, 0, 0, 255), font=font)
    Image.alpha_composite(im, lay).convert("RGB").save(out)


if __name__ == "__main__":
    main(*sys.argv[1:])
