"""Render ground-truth MusicXML to clean PNGs with Verovio, and make degraded copies.

Usage:
  python -I render.py render <gt.musicxml> <out.png> [--scale 1.0]   (scale 1.0: staff space about 22 px)
  python -I render.py degrade <in.png> <out.jpg> [--seed 0]

Needs: verovio, cairosvg (with libcairo reachable, e.g. DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib),
pillow, numpy, opencv-python-headless.
"""
import argparse
import io

import numpy as np


def render(src, dst, scale):
    import cairosvg
    import verovio
    from PIL import Image

    tk = verovio.toolkit()
    tk.setOptions({
        "breaks": "none",          # the ground truth is one system: keep it on one line
        "adjustPageHeight": True,
        "adjustPageWidth": True,
        "header": "none",
        "footer": "none",
        "scale": 100,
        "pageMarginLeft": 80, "pageMarginRight": 80, "pageMarginTop": 80, "pageMarginBottom": 80,
    })
    with open(src, "rb") as f:
        data = f.read().decode("utf-8")
    if not tk.loadData(data):
        raise SystemExit(f"verovio could not load {src}")
    svg = tk.renderToSVG(1)
    # constant scale (not constant width) so every render has the same staff space
    png = cairosvg.svg2png(bytestring=svg.encode(), scale=scale, background_color="white")
    im = Image.open(io.BytesIO(png)).convert("L")
    im.save(dst)
    print(dst, im.size)


def degrade(src, dst, seed):
    """Phone-photo stand-in: uneven lighting, grey ink, about 2 degrees rotation with slight perspective,
    Gaussian blur, sensor noise, JPEG quality 35."""
    import cv2

    rng = np.random.default_rng(seed)
    im = cv2.imread(src, cv2.IMREAD_GRAYSCALE).astype(np.float32)
    h, w = im.shape
    # pad so rotation does not cut symbols
    pad = int(0.05 * max(h, w))
    im = cv2.copyMakeBorder(im, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)
    h, w = im.shape
    # slight perspective + rotation (about 2 degrees)
    ang = np.deg2rad(rng.uniform(1.5, 2.5) * rng.choice([-1, 1]))
    c, s = np.cos(ang), np.sin(ang)
    src_pts = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    jitter = rng.uniform(-0.01, 0.01, size=(4, 2)) * [w, h]
    ctr = np.array([w / 2, h / 2])
    dst_pts = np.float32([ctr + np.array([[c, -s], [s, c]]) @ (p - ctr) + j for p, j in zip(src_pts, jitter)])
    M = cv2.getPerspectiveTransform(src_pts, dst_pts)
    im = cv2.warpPerspective(im, M, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)
    # uneven lighting: paper goes from white to grey across the page
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    light = 1.0 - 0.30 * ((xx / w) * 0.7 + (yy / h) * 0.3)
    paper = 255 * light
    ink = im / 255.0
    im = ink * paper + (1 - ink) * 40  # ink is dark grey, not black
    # defocus blur (sigma 1.2 px at a staff space of about 22 px), sensor noise
    im = cv2.GaussianBlur(im, (0, 0), sigmaX=1.2)
    im = im + rng.normal(0, 8, im.shape)
    im = np.clip(im, 0, 255).astype(np.uint8)
    cv2.imwrite(dst, im, [cv2.IMWRITE_JPEG_QUALITY, 35])
    print(dst, im.shape[::-1])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render")
    r.add_argument("src")
    r.add_argument("dst")
    r.add_argument("--scale", type=float, default=1.0)
    d = sub.add_parser("degrade")
    d.add_argument("src")
    d.add_argument("dst")
    d.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    if a.cmd == "render":
        render(a.src, a.dst, a.scale)
    else:
        degrade(a.src, a.dst, a.seed)
