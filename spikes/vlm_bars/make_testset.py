"""Render MusicXML scores with Verovio, rasterise page 1, extract exact ground truth
(systems, staves, measures per system, measures per staff, barline x) from the SVG,
and write a clean and a degraded version of each page.

usage: python -I make_testset.py <corpus_dir> <out_dir>
"""
import io, json, math, os, random, re, sys, zipfile, zlib
import xml.etree.ElementTree as ET
import numpy as np
import verovio, resvg_py
from PIL import Image, ImageFilter

PAGE_W, PAGE_H = 2100, 2970          # Verovio units (A4, tenths of mm)
OUT_W = 1240                         # ~150 dpi for A4 width
SCALE = 40                           # Verovio zoom: typical engraving density
SVGNS = "{http://www.w3.org/2000/svg}"


def load_xml(p):
    if p.endswith(".mxl"):
        z = zipfile.ZipFile(p)
        names = [n for n in z.namelist() if not n.startswith("META-INF") and n.endswith((".xml", ".musicxml"))]
        return z.read(names[0]).decode("utf-8")
    return open(p, encoding="utf-8").read()


def cls(e):
    return (e.get("class") or "").split()


LINE_RE = re.compile(r"M\s*(-?[\d.]+)\s+(-?[\d.]+)\s*L\s*(-?[\d.]+)\s+(-?[\d.]+)")


def extract_gt(svg):
    root = ET.fromstring(svg)
    inner = next(e for e in root.iter(SVGNS + "svg") if "definition-scale" in cls(e))
    vb = [float(v) for v in inner.get("viewBox").split()]
    margin = next(e for e in inner.iter(SVGNS + "g") if "page-margin" in cls(e))
    tx, ty = [float(v) for v in re.findall(r"-?[\d.]+", margin.get("transform"))]
    k = OUT_W / vb[2]

    def px(x, y):
        return ((x + tx) * k, (y + ty) * k)

    systems = []
    for sysg in margin.iter(SVGNS + "g"):
        if "system" not in cls(sysg):
            continue
        measures = []
        for mg in sysg.iter(SVGNS + "g"):
            if "measure" not in cls(mg):
                continue
            staff_boxes = []
            for sg in mg:
                if sg.tag != SVGNS + "g" or "staff" not in cls(sg):
                    continue
                lines = []
                for p in sg.findall(SVGNS + "path"):
                    m = LINE_RE.match(p.get("d", ""))
                    if m:
                        x1, y1, x2, y2 = map(float, m.groups())
                        if abs(y1 - y2) < 1e-6:
                            lines.append((x1, x2, y1))
                if len(lines) < 5:
                    continue
                xs = [l[0] for l in lines] + [l[1] for l in lines]
                ys = [l[2] for l in lines]
                (a, b), (c, d) = px(min(xs), min(ys)), px(max(xs), max(ys))
                staff_boxes.append([a, b, c, d])
            if not staff_boxes:
                continue
            sb = np.array(staff_boxes)
            box = [sb[:, 0].min(), sb[:, 1].min(), sb[:, 2].max(), sb[:, 3].max()]
            measures.append({"id": mg.get("id"), "box": box, "staff_boxes": staff_boxes})
        if not measures:
            continue
        nst = len(measures[0]["staff_boxes"])
        staves = []
        for i in range(nst):
            bs = np.array([m["staff_boxes"][i] for m in measures if len(m["staff_boxes"]) > i])
            staves.append([bs[:, 0].min(), bs[:, 1].min(), bs[:, 2].max(), bs[:, 3].max()])
        mb = np.array([m["box"] for m in measures])
        sbox = [mb[:, 0].min(), mb[:, 1].min(), mb[:, 2].max(), mb[:, 3].max()]
        barlines = [m["box"][2] for m in measures]  # right edge of each measure
        systems.append({"box": sbox, "staves": staves, "measures": measures,
                        "barlines_x": barlines, "start_x": sbox[0]})
    return systems


def all_boxes(systems):
    """Yield every box list in the GT structure so transforms can be applied uniformly."""
    for s in systems:
        yield s, "box"
        for i in range(len(s["staves"])):
            yield s["staves"], i
        for m in s["measures"]:
            yield m, "box"
            for i in range(len(m["staff_boxes"])):
                yield m["staff_boxes"], i


def degrade(img, systems, seed):
    rng = random.Random(seed)
    W, H = img.size
    ang = rng.choice([-1, 1]) * rng.uniform(1.0, 2.0)
    paper = np.array([226, 221, 208], float) + rng.uniform(-8, 8)
    a = np.asarray(img.convert("L"), float) / 255.0
    # ink stays dark, white becomes greyish paper; low-frequency illumination gradient
    yy, xx = np.mgrid[0:H, 0:W]
    grad = 1.0 - 0.10 * (xx / W) - 0.06 * (yy / H)
    rgb = (a[..., None] * paper[None, None, :] + (1 - a[..., None]) * 25.0) * grad[..., None]
    im = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))
    fill = tuple(int(v * 0.95) for v in paper)
    im = im.rotate(ang, resample=Image.BICUBIC, expand=False, fillcolor=fill)
    im = im.filter(ImageFilter.GaussianBlur(rng.uniform(0.7, 1.1)))
    arr = np.asarray(im, float) + np.random.default_rng(seed).normal(0, 9, (H, W, 1))
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=35)
    im = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    # PIL rotates counter-clockwise by ang degrees about the centre (y axis down)
    th = math.radians(ang)
    cx, cy = W / 2, H / 2

    def rot(x, y):
        dx, dy = x - cx, y - cy
        return (cx + dx * math.cos(th) + dy * math.sin(th), cy - dx * math.sin(th) + dy * math.cos(th))

    import copy
    s2 = copy.deepcopy(systems)
    for obj, key in all_boxes(s2):
        x0, y0, x1, y1 = obj[key]
        pts = [rot(x0, y0), rot(x1, y0), rot(x0, y1), rot(x1, y1)]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        obj[key] = [min(xs), min(ys), max(xs), max(ys)]
    for s in s2:
        s["barlines_x"] = [m["box"][2] for m in s["measures"]]  # approximate after rotation
        s["start_x"] = s["box"][0]
    return im, s2, ang


def main(corpus, out):
    os.makedirs(out, exist_ok=True)
    tk = verovio.toolkit()
    tk.setOptions({"pageWidth": PAGE_W, "pageHeight": PAGE_H, "scale": SCALE, "breaks": "auto",
                   "adjustPageHeight": False, "footer": "none"})
    for f in sorted(os.listdir(corpus)):
        name = f.split(".")[0]
        tk.loadData(load_xml(os.path.join(corpus, f)))
        svg = tk.renderToSVG(1)
        png = bytes(resvg_py.svg_to_bytes(svg_string=svg, width=OUT_W, background="#ffffff"))
        img = Image.open(io.BytesIO(png)).convert("RGB")
        systems = extract_gt(svg)
        meta = {"page": name, "size": img.size, "systems": systems}
        img.save(os.path.join(out, f"{name}_clean.png"))
        json.dump(meta, open(os.path.join(out, f"{name}_clean.json"), "w"))
        dimg, dsys, ang = degrade(img, systems, seed=zlib.crc32(name.encode()) % 10000)
        dimg.save(os.path.join(out, f"{name}_degraded.png"))
        json.dump({"page": name, "size": dimg.size, "systems": dsys, "rotation_deg": ang},
                  open(os.path.join(out, f"{name}_degraded.json"), "w"))
        nm = sum(len(s["measures"]) for s in systems)
        print(f"{name}: {img.size} systems={len(systems)} staves/sys={len(systems[0]['staves'])} measures={nm} rot={ang:.2f}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
