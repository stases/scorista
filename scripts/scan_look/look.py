# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "numpy==2.5.5",
#     "opencv-python-headless==5.1.0.95",
#     "pillow==13.0.0",
# ]
# ///
"""Side-by-side crops for looking: a real crop, a damaged render crop with similar content at
the same scale, and the render crop again with its label boxes (the clean boxes carried by
the recipe's map, not grown). Three kinds of content (several staves with beams; slurs and
dynamics; a system start with clefs) for both engraved presets, six images.

Real crops are chosen without labels: beams from measure.py's beam mask, slurs as thin wide
arcs in the lines-removed ink, the system start from the staff lines. Render crops are chosen
from their labels.

    python look.py DERIVED_DIR OUT_DIR
"""

from __future__ import annotations

import json
import os
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure  # noqa: E402
import realguard  # noqa: E402

DATA = Path(os.environ.get("SCORISTA_DATA", "."))
RENDERS = DATA / realguard.RENDERS

CROP = (30, 14)  # staff spaces, width x height
DISPLAY = 28  # display pixels per staff space
COLOURS = {
    "notehead": (0, 160, 0),
    "stem": (0, 90, 255),
    "beam": (255, 130, 0),
    "staff": (150, 150, 150),
    "barline": (220, 0, 0),
    "slur": (170, 0, 200),
    "tie": (170, 0, 200),
    "clef": (190, 150, 0),
    "ledgerLine": (120, 120, 120),
}
OTHER = (0, 170, 190)
VARIANTS = {"full": "heavy+engraved_full", "low": "heavy+engraved_low"}


def window_counts(points, weights, page_wh, space):
    """Best top-left corner of a CROP window by total weight of the points inside, on a grid
    of one staff space (sums over windows from a 2-D cumulative sum)."""
    nx, ny = int(page_wh[0] // space) + 1, int(page_wh[1] // space) + 1
    grid, _, _ = np.histogram2d(
        points[:, 1],
        points[:, 0],
        bins=(ny, nx),
        range=((0, ny * space), (0, nx * space)),
        weights=weights,
    )
    c = np.zeros((ny + 1, nx + 1))
    c[1:, 1:] = grid.cumsum(0).cumsum(1)
    w, h = CROP
    if ny <= h or nx <= w:
        return float(weights.sum()), (0, 0)
    sums = c[h:, w:] - c[:-h, w:] - c[h:, :-w] + c[:-h, :-w]
    y, x = np.unravel_index(np.argmax(sums), sums.shape)
    return float(sums[y, x]), (x * space, y * space)


def render_pick(kind, folder: Path):
    """(page path, crop box in page px, boxes, staff space) of the best render crop."""
    best = (-1.0, None)
    for meta_path in sorted((folder.parent / "labels" / folder.name).glob("*.json")):
        meta = json.loads(meta_path.read_text())
        space = meta["staff_space_px"]
        boxes = [(b["cls"], b["id"], b["box"]) for b in meta["boxes"]]
        image = realguard.check_render(folder / f"{meta_path.stem}.png", RENDERS)
        size = Image.open(image).size
        if kind == "start":
            staves = sorted((b for b in boxes if b[0] == "staff"), key=lambda b: b[2][1])
            clefs = [b for b in boxes if b[0] == "clef"]
            if len(staves) < 3 or not clefs:
                continue
            # the second system's first staff if there is one
            x0 = min(b[2][0] for b in staves)
            tops = sorted({round(b[2][1]) for b in staves if b[2][0] <= x0 + space})
            y0 = tops[min(4, len(tops) - 1)] if meta["page"] > 1 else tops[0]
            score = 1.0 + (meta["page"] > 1)
            where = (max(0, x0 - 3 * space), max(0, y0 - 2 * space))
        else:
            want = {"beams": {"beam": 1.0}, "slurs": {"slur": 3.0, "tie": 3.0}}[kind]
            pts, wts = [], []
            for cls, _, (a, b, c, d) in boxes:
                weight = want.get(cls, 0.0)
                if kind == "slurs" and cls in ("other:dynam", "other:hairpin"):
                    weight = 1.0
                if weight:
                    pts.append(((a + c) / 2, (b + d) / 2))
                    wts.append(weight)
            if not pts:
                continue
            score, where = window_counts(np.array(pts), np.array(wts), size, space)
        if score > best[0]:
            best = (score, (image, where, boxes, space))
    return best[1]


def real_candidates(path):
    """Per kind of content, (score, top-left corner in page px, staff space) on one page."""
    gray = measure.read_page(path, DATA, True)
    res = measure.measure_page(gray, debug=True)
    if not res.get("n_staves"):
        return path, {}
    space = res["staff_space_px"]
    d = res["_debug"]
    h, w = gray.shape
    out = {}
    st = d["staves"][min(4, len(d["staves"]) - 1)]  # the second system's top staff
    x0 = min(ln["x0"] for ln in st["lines"])
    y0 = np.polyval(st["lines"][0]["fit"], x0)
    out["start"] = (1.0 if "Dvorak" in path else 0.5, (max(0, x0 - 3 * space), y0 - 2 * space))
    ys, xs = np.nonzero(d["beams"][::4, ::4])
    pts = np.column_stack((xs * 4, ys * 4)).astype(float)
    if len(pts):
        out["beams"] = window_counts(pts, np.ones(len(pts)), (w, h), space)
    _, _, stats = measure.components(gray < 128)
    thin = [
        (x + bw / 2, y + bh / 2)
        for x, y, bw, bh, area in stats[1:]
        if bw >= 3 * space and 0.4 * space <= bh <= 3 * space and area < 0.25 * bw * bh
    ]
    if thin:
        out["slurs"] = window_counts(np.array(thin), np.ones(len(thin)), (w, h), space)
    return path, {k: (score, where, space) for k, (score, where) in out.items()}


def real_picks(pages, jobs=8):
    """Per kind, (page, corner, staff space) of the real crop with the highest score."""
    with Pool(jobs) as pool:
        found = dict(pool.imap(real_candidates, pages))
    best = {}
    for path, kinds in found.items():
        for kind, (score, where, space) in kinds.items():
            if score > best.get(kind, (-1.0,))[0]:
                best[kind] = (score, (path, where, space))
    return {kind: value for kind, (_, value) in best.items()}


def crop(image: Image.Image, where, space, scale=1.0):
    x, y = where[0] * scale, where[1] * scale
    s = space * scale
    box = (round(x), round(y), round(x + CROP[0] * s), round(y + CROP[1] * s))
    size = (CROP[0] * DISPLAY, CROP[1] * DISPLAY)
    return image.crop(box).resize(size, Image.NEAREST), box


def draw_boxes(panel, boxes, box, factor):
    draw = ImageDraw.Draw(panel)
    for cls, _, (a, b, c, d) in boxes:
        if c < box[0] or a > box[2] or d < box[1] or b > box[3]:
            continue
        xy = [
            (a - box[0]) * factor,
            (b - box[1]) * factor,
            (c - box[0]) * factor,
            (d - box[1]) * factor,
        ]
        draw.rectangle(xy, outline=COLOURS.get(cls, OTHER), width=2)


def main():
    derived, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    manifest = realguard.manifest(DATA)
    pages = [str(p.full) for _, p in sorted(manifest.items())]
    scale_of = {str(p.full): p.scale for p in manifest.values()}
    low_of = {str(p.full): str(p.low) for p in manifest.values()}
    notes = {}
    picks = real_picks(pages)
    for kind in ("beams", "slurs", "start"):
        r_path, r_where, r_space = picks[kind]
        for preset, variant in VARIANTS.items():
            image_path, where, boxes, space = render_pick(kind, derived / "pages" / variant)
            render = Image.open(realguard.check_render(image_path, RENDERS)).convert("RGB")
            r_crop, box = crop(render, where, space)
            labelled = r_crop.copy()
            draw_boxes(labelled, boxes, box, DISPLAY / space)
            if preset == "full":
                real_src = r_path
                image = realguard.read_real(r_path, manifest, Image.open).convert("RGB")
                real_crop, _ = crop(image, r_where, r_space)
            else:
                # the LEGATO page of the same real page: page px = scale * LEGATO px
                real_src = low_of[r_path]
                image = realguard.read_real(real_src, manifest, Image.open).convert("RGB")
                real_crop, _ = crop(image, r_where, r_space, scale=1 / scale_of[r_path])
            gap = Image.new("RGB", (12, real_crop.height), (255, 255, 255))
            panel = Image.new("RGB", (3 * real_crop.width + 24, real_crop.height), "white")
            x = 0
            for part in (real_crop, gap, r_crop, gap, labelled):
                panel.paste(part, (x, 0))
                x += part.width
            name = f"{preset}_{kind}.png"
            panel.save(out / name)
            notes[name] = {
                "real": str(real_src),
                "real_corner_px": [float(v) for v in r_where],
                "render": str(image_path),
                "render_box_px": list(box),
            }
            print(name, notes[name], flush=True)
    (out / "pairs.json").write_text(json.dumps(notes, indent=1))


if __name__ == "__main__":
    main()
